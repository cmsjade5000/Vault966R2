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
