import json
import re
from html import unescape

import pytest
from sqlalchemy import select

from api.models.movie import Movie, Genre, MovieIngestProvenance
from api.models.movie_flag import MovieFlag
from api.models.movie_review import MovieReviewCheck
from api.models.profile import MoviePreference

ROOT = "/ui/movies/health/gore"
ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def film(db_session):
    db = db_session
    horror = Genre(name="Horror")
    movie = Movie(
        title="Zinc <Sea>",
        year=2011,
        vault_id="TEST-FILM",
        runtime=95,
        imdb_id="tt0784651",
        tmdb_id=321765,
        genres=[horror],
        scare_level="high",
        owned_4k=True,
        ingest_provenance=[MovieIngestProvenance(provider="tmdb", provider_id="321765")],
    )
    db.add_all(
        [
            movie,
            Movie(title="A Horror Title", year=2020, tmdb_id=918274),
            Movie(
                title="Already known", year=2021, tmdb_id=918275, gore_level="none", genres=[horror]
            ),
            Movie(
                title="Held",
                year=2002,
                tmdb_id=918276,
                genres=[horror],
                flag=MovieFlag(reason="Movie mismatch"),
            ),
        ]
    )
    db.commit()
    from api.services.profiles import get_profiles

    get_profiles(db)
    db.add_all(
        [
            MoviePreference(profile_id=2, movie_id=movie.id, liked=True, watchlist=True),
        ]
    )
    db.commit()
    return movie.id


def index(client):
    r = client.get(ROOT)
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    return json.loads(unescape(re.search(r'data-deck="([^"]+)"', r.text)[1]))


def read(client, mid):
    r = client.get(f"{ROOT}/{mid}")
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    return r.json()


def choose(client, card, level, **extra):
    return client.post(
        f"{ROOT}/{card['id']}",
        headers=ORIGIN,
        json={"level": level, "revision": card["revision"], **extra},
    )


def test_health_entry_queue_and_holds(client, db_session, film):
    assert f'href="{ROOT}"' in client.get("/ui/movies/health").text
    deck = index(client)
    assert deck["pending"][0] == film
    assert db_session.query(Movie).filter_by(title="A Horror Title").one().id in deck["pending"]
    assert any(x["level"] == "none" for x in deck["history"])
    held = db_session.query(Movie).filter_by(title="Held").one()
    assert held.id not in deck["pending"]
    assert client.get(f"{ROOT}/{held.id}").status_code == 409
    assert client.get(f"{ROOT}/9051234").status_code == 404
    card = read(client, film)
    assert card["level"] is None
    assert card["poster"] is None and "plot" not in card
    assert not db_session.query(MovieReviewCheck).filter_by(issue_type="gore_review").count()


@pytest.mark.parametrize("value", ["none", "low", "moderate", "high"])
def test_one_film_preserves_everything_else(client, db_session, film, value):
    db = db_session

    def snapshot():
        db.expire_all()
        m = db.get(Movie, film)
        return (
            [getattr(m, col.name) for col in m.__table__.columns if col.name != "gore_level"],
            sorted(g.name for g in m.genres),
            [p.provider_id for p in m.ingest_provenance],
            [(p.liked, p.watchlist) for p in db.query(MoviePreference).filter_by(movie_id=film)],
        )

    original = snapshot()
    before = index(client)["pending"]
    card = read(client, film)
    assert choose(client, card, value).json() == {"id": film, "level": value}
    assert snapshot() == original
    deck = index(client)
    assert deck["pending"] == before[1:] and deck["history"][0]["level"] == value
    assert deck["history"][0]["id"] == film
    assert choose(client, card, "low").status_code == 409
    current = read(client, film)
    assert current["level"] == value
    assert choose(client, current, "unknown").status_code == 200
    assert film in index(client)["pending"] and read(client, film)["level"] is None
    assert choose(client, card, "high").status_code == 409
    changes = db.scalars(
        select(MovieReviewCheck).filter_by(issue_type="gore_review").order_by(MovieReviewCheck.id)
    ).all()
    assert [r.decision for r in changes] == ["unknown>" + value, value + ">unknown"]
    assert all(r.checked_by_profile_id == 1 for r in changes)


@pytest.mark.parametrize(
    "change", ["flag", "identity", "genre", "poster", "title", "scares", "gore"]
)
def test_stale_card(client, db_session, film, change):
    db = db_session
    card = read(client, film)
    m = db.get(Movie, film)
    if change == "flag":
        m.flag = MovieFlag(reason="Other")
    if change == "identity":
        m.tmdb_id = 646263
    if change == "genre":
        m.genres = []
    if change == "poster":
        m.poster_url = "https://image.tmdb.org/t/p/w342/test.jpg"
    if change == "title":
        m.title = "Changed"
    if change == "scares":
        m.scare_level = "none"
    if change == "gore":
        m.gore_level = "moderate"
    db.commit()
    assert choose(client, card, "none").status_code == 409
    db.expire_all()
    assert db.get(Movie, film).gore_level == ("moderate" if change == "gore" else None)
    assert db.query(MovieReviewCheck).filter_by(issue_type="gore_review").count() == 0


def test_strict_choices_and_permissions(client, film):
    card = read(client, film)
    path = f"{ROOT}/{film}"
    data = dict(level="none", revision=card["revision"])
    for headers in ({}, {"Origin": "https://foreign.invalid"}):
        assert client.post(path, json=data, headers=headers).status_code == 403
    for change in (
        {"level": "violent"},
        {"level": None},
        {"level": False},
        {"scare_level": "none"},
        {"revision": ""},
    ):
        assert client.post(path, json={**data, **change}, headers=ORIGIN).status_code == 422
    assert choose(client, card, "none", revision="b" * 64).status_code == 409
    other = index(client)["pending"][1]
    assert client.post(f"{ROOT}/{other}", json=data, headers=ORIGIN).status_code == 409
    assert read(client, film)["level"] is None
    client.cookies.set("vault_profile_id", "2")
    for p in (ROOT, path):
        assert client.get(p).status_code == 403
    assert client.post(path, json=data, headers=ORIGIN).status_code == 403


def test_audit_failure_rolls_back_label(client, db_session, film):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    def fail(mapper, connection, target):
        if target.issue_type == "gore_review":
            raise OperationalError("synthetic write failure", {}, Exception("offline"))

    card = read(client, film)
    event.listen(MovieReviewCheck, "before_insert", fail)
    try:
        assert choose(client, card, "moderate").status_code == 409
    finally:
        event.remove(MovieReviewCheck, "before_insert", fail)
    assert read(client, film)["level"] is None
    assert db_session.query(MovieReviewCheck).filter_by(issue_type="gore_review").count() == 0
    assert choose(client, card, "none").status_code == 200


def test_signed_in_admin_only_inventory(client, film, login_profile):
    from api.config import settings

    login_profile(2)
    assert client.get(ROOT, follow_redirects=False).status_code == 403
    assert client.get(f"{ROOT}/{film}", follow_redirects=False).status_code == 403
    client.cookies.clear()
    assert not settings.disable_auth
    assert client.get(ROOT, follow_redirects=False).status_code in (302, 303, 401, 403)
    assert client.get(f"{ROOT}/{film}", follow_redirects=False).status_code in (302, 303, 401, 403)
    login_profile(1)
    assert film in index(client)["pending"]
