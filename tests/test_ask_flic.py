import pytest

from api.config import settings
from api.models.movie import Genre, Movie
from api.models.profile import AppSetup

ASK = "/ui/discover/ask"
ORIGIN = {"Origin": "http://testserver"}


def post(client, query, op="search", headers=None):
    return client.post(
        ASK,
        content=query,
        headers={
            **ORIGIN,
            "Content-Type": "text/plain",
            "X-Flic-Action": op,
            **(headers or {}),
        },
        follow_redirects=False,
    )


def test_ask_flic_owner_gate_and_strict_retry(client, db_session, login_profile, monkeypatch):
    login_profile(1)
    setup = db_session.get(AppSetup, 1)
    if setup is None:
        setup = AppSetup(id=1, completed=True)
        db_session.add(setup)
    setup.owner_profile_id = 1
    movie = db_session.get(Movie, 1)
    movie.title = "Fictional Night Train"
    movie.runtime = 99
    movie.certificate = "PG"
    movie.keywords = ["heist", "remote", "blizzard"]
    movie.genres = [Genre(name="Thriller"), Genre(name="Horror")]
    db_session.commit()

    assert post(client, "heist").status_code == 404
    assert "ask_flic.js" not in client.get("/ui/discover").text
    monkeypatch.setattr(settings, "ask_flic_enabled", True)
    assert "ask_flic.js" in client.get("/ui/discover").text
    assert "ask_flic.js" not in client.get("/ui/discover?classic=1").text
    assert client.get("/ui/discover/flic.webp").status_code == 200

    query = "A heist under 100 minutes without a grim ending"
    assert post(client, query).json()["offer"] == "without-ending"
    result = post(client, query, "without-ending").json()
    assert [item["id"] for item in result["items"]] == [1]
    assert "99 min" in result["items"][0]["reason"]
    assert query not in str(result)
    assert post(client, result["handle"], "restore").status_code == 200
    assert not post(
        client, "a heist under 90 minutes without a grim ending", "without-ending"
    ).json()["items"]
    mixed = post(client, "a heist without a grim ending or graphic gore").json()
    assert not mixed.get("offer") and not mixed["items"]
    assert not post(client, "a verified low gore heist").json()["items"]
    assert not post(client, "an eerie movie in a remote setting with a whiteout").json()["items"]
    assert post(client, "heist", headers={"Origin": "https://example.invalid"}).status_code == 403

    login_profile(2)
    assert post(client, "heist").status_code == 404
    assert "ask_flic.js" not in client.get("/ui/discover").text
    assert client.get("/ui/discover/flic.webp").status_code == 404


def test_gore_review_changes_strict_discover_eligibility(
    client, db_session, login_profile, monkeypatch
):
    login_profile(1)
    setup = db_session.get(AppSetup, 1)
    if setup is None:
        setup = AppSetup(id=1, completed=True)
        db_session.add(setup)
    setup.owner_profile_id = 1
    movie = db_session.get(Movie, 1)
    movie.title = "The Fictional Signal"
    movie.keywords = ["psychological"]
    movie.genres = [Genre(name="Horror")]
    db_session.commit()
    monkeypatch.setattr(settings, "ask_flic_enabled", True)

    query = "psychological horror with verified low gore"
    assert post(client, query).json()["items"] == []
    label_url = f"/ui/movies/health/gore/{movie.id}"
    card = client.get(label_url).json()
    saved = client.post(
        label_url, json={"level": "low", "revision": card["revision"]}, headers=ORIGIN
    )
    assert saved.status_code == 200
    result = post(client, query).json()
    assert [item["id"] for item in result["items"]] == [movie.id]
    card = client.get(label_url).json()
    saved = client.post(
        label_url, json={"level": "unknown", "revision": card["revision"]}, headers=ORIGIN
    )
    assert saved.status_code == 200
    assert post(client, result["handle"], "restore").status_code == 409
    assert post(client, query).json()["items"] == []


@pytest.fixture
def enabled(db_session, login_profile, monkeypatch):
    login_profile(1)
    setup = db_session.get(AppSetup, 1)
    if setup is None:
        setup = AppSetup(id=1, completed=True)
        db_session.add(setup)
    setup.owner_profile_id = 1
    movie = db_session.get(Movie, 1)
    movie.title = "Fictional Midnight Show"
    movie.year = 1999
    movie.runtime = 110
    movie.certificate = "PG-13"
    movie.genres = [Genre(name="Comedy")]
    db_session.commit()
    monkeypatch.setattr(settings, "ask_flic_enabled", True)
    return movie


def test_alien_topic_needs_extraterrestrial_evidence(client, enabled, db_session):
    enabled.genres = [Genre(name="Science Fiction"), Genre(name="Thriller")]
    enabled.keywords = []
    enabled.plot = "An illegal alien evades detection."
    db_session.commit()
    assert post(client, "alien thriller").json()["kind"] == "empty"
    enabled.plot = "The team encounters hostile aliens from another planet."
    db_session.commit()
    for query in ("alien sci-fi", "alien thriller"):
        result = post(client, query + " under 2 hrs").json()
        assert "Extraterrestrial theme" in result["items"][0]["reason"]
        assert post(client, query + " without jump scares").json()["kind"] == "unsupported"


@pytest.mark.parametrize(
    "query,keyword,genre,reason",
    [
        ("haunted house horror", "haunted house", "Horror", "Haunted house"),
        ("ghost movie", "ghost", "Horror", "Ghosts"),
        ("supernatural thriller", "paranormal activity", "Thriller", "Supernatural theme"),
        ("zombie horror", "zombie apocalypse", "Horror", "Zombies"),
        ("vampire horror", "vampire", "Horror", "Vampires"),
        ("slasher", "slasher", "Horror", "Slasher"),
        ("serial killer thriller", "serial killer", "Thriller", "Serial killer"),
        ("time travel sci fi", "time travel", "Science Fiction", "Time travel"),
        ("dystopian sci-fi", "dystopia", "Science Fiction", "Dystopian setting"),
        ("robot sci-fi", "android", "Science Fiction", "Robots"),
        ("monster movie", "giant monster", "Fantasy", "Monsters"),
        ("spoof comedy", "parody", "Comedy", "Spoof or parody"),
    ],
)
def test_common_themes(client, enabled, db_session, query, keyword, genre, reason):
    enabled.keywords = [keyword]
    enabled.plot = "An ordinary day."
    from sqlalchemy import select

    item = db_session.scalar(select(Genre).where(Genre.name == genre))
    enabled.genres = [item or Genre(name=genre)]
    db_session.commit()
    assert reason in post(client, query + " under 2hrs").json()["items"][0]["reason"]
    assert post(client, query + " under 30min").json()["kind"] == "empty"
    assert post(client, query + " without jump scares").json()["kind"] == "unsupported"
    enabled.keywords = []
    db_session.commit()
    assert post(client, query).json()["kind"] == "empty"


def test_decades_preserve_other_limits(client, enabled, db_session):
    for query in ("comedy from the ’90s", "1990s comedy", "comedy from the nineties"):
        result = post(client, query).json()
        assert result["kind"] == "results"
        assert "1999" in result["items"][0]["reason"]
    assert post(client, "comedy from the 2000s").json()["kind"] == "empty"
    assert post(client, "comedy from the 90s rated R").json()["kind"] == "empty"
    assert post(client, "comedy not from the 1990s").json()["kind"] == "unsupported"
    enabled.year = None
    db_session.commit()
    assert post(client, "1990s comedy").json()["kind"] == "empty"


def test_comparison_requires_shared_theme_not_just_genre(client, enabled, db_session):
    enabled.title = "Fictional Contact"
    enabled.keywords = ["first contact", "alien"]
    genre = Genre(name="Science Fiction")
    enabled.genres = [genre]
    verified = Movie(
        title="A Visitor", year=2017, tmdb_id=991001, keywords=["alien"], genres=[genre]
    )
    other = Movie(title="A Journey", year=2017, tmdb_id=991002, keywords=["space"], genres=[genre])
    db_session.add_all([verified, other])
    db_session.commit()
    items = post(client, "movies like Fictional Contact").json()["items"]
    assert [item["title"] for item in items] == ["A Visitor"]
    assert "Extraterrestrial theme" in items[0]["reason"]
    assert (
        post(client, "movies like Fictional Contact without jump scares").json()["kind"]
        == "unsupported"
    )
    assert (
        post(client, "movies like Fictional Contact plus nonsense").json()["kind"] == "unsupported"
    )


def test_literal_theme_evidence_ignores_common_false_matches():
    from api.services.ask_flic import theme_evidence

    assert not theme_evidence(
        "She visits a ghost town and the ghosts of her past return. "
        "He sees vampire bats and uses an Android phone. No time travel here.",
        [],
    )
    assert {"haunted_house", "supernatural", "time_travel"} <= theme_evidence(
        "A haunted house holds a time machine.", []
    )
