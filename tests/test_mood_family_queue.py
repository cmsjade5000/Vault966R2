import re

import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from api.db import get_db
from api.models.mood_review import MoodReviewDecision
from api.models.movie import Genre, Mood, Movie
from api.models.profile import Profile
from api.routers.ui import grid
from api.routers.ui import mood_review as route
from api.services import mood_review as service


@pytest.fixture
def setup(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Movie.metadata.create_all(engine)
    db = Session(engine)
    app = FastAPI()
    app.mount("/static", StaticFiles(directory="static"), name="static")
    app.include_router(route.router)
    app.include_router(grid.router)
    authorized = [True]

    db.add(Profile(id=1, name="Admin fixture", role=grid.ROLE_ADMIN))
    db.add(Profile(id=2, name="Reviewer fixture", role="reviewer"))
    db.commit()

    @app.middleware("http")
    async def simulate_profile(request, call_next):
        if authorized[0]:
            request.state.session_profile_id = 1
        else:
            request.state.session_profile_id = 2
        return await call_next(request)

    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(route, "get_profiles", lambda *_: [])
    monkeypatch.setattr(grid, "get_profiles", lambda *_: [])
    monkeypatch.setattr(grid, "get_active_profile_id", lambda *_: 1)
    monkeypatch.setattr(grid, "get_active_profile_role", lambda *_: grid.ROLE_ADMIN)
    monkeypatch.setattr(grid, "ensure_profile_cookie", lambda *_: None)
    monkeypatch.setattr(service, "trusted_movie_query", lambda d: d.query(Movie))
    monkeypatch.setattr(service, "get_untrusted_movie_ids", lambda *_: set())
    with TestClient(app) as client:
        yield db, client, authorized
    db.close()
    engine.dispose()


def test_counts_unique_pending_and_honors_skip_evidence(setup):
    db, client, _ = setup
    family = Genre(name="Family")
    overlap = Movie(title="Overlap", certificate="R", genres=[family])
    skipped = Movie(title="Skipped")
    db.add_all([overlap, skipped])
    db.commit()
    db.add(
        MoodReviewDecision(
            movie_id=skipped.id,
            lane="untagged",
            action="skip",
            identity=service._identity(skipped),
            evidence=service._evidence(skipped),
            before=[],
            after=[],
        )
    )
    db.commit()
    assert service.inventory(db, "untagged", 1)["remaining"] == 1
    assert service.inventory(db, "family", 1)["remaining"] == 1
    assert service.pending_count(db) == 1
    page = client.get("/ui/movies/health")
    assert page.status_code == 200, page.text
    assert re.search(r"Mood Review</span><strong>1</strong>", page.text)
    skipped.plot = "New evidence"
    db.commit()
    assert service.pending_count(db) == 2


def test_read_only_family_lane_and_owner_gate(setup):
    db, client, authorized = setup
    family = Mood(name="Family")
    rows = [
        Movie(title="Zed conflict", certificate="R", moods=[family]),
        Movie(title="Ada unknown", moods=[family]),
        Movie(title="Reviewed", certificate="PG", genres=[Genre(name="Family")]),
    ]
    db.add_all(rows)
    db.commit()
    page = client.get(route.PATH, params={"lane": "family"})
    assert page.status_code == 200, page.text
    assert "private, no-store" == page.headers["cache-control"]
    assert "2 to review" in page.text and page.text.index("Zed conflict") < page.text.index(
        "Ada unknown"
    )
    assert f"/ui/movies/{rows[0].id}" in page.text
    assert "/health/moods/decision" not in page.text
    assert "does not change tags or mark it reviewed" in page.text
    crafted = client.post(
        route.PATH + "/decision",
        data={"movie_id": rows[0].id, "lane": "family", "action": "keep", "proof": "a" * 64},
        headers={"Origin": "http://testserver"},
    )
    assert crafted.status_code == 422
    assert not db.query(MoodReviewDecision).count()
    authorized[0] = False
    assert client.get(route.PATH, params={"lane": "family"}).status_code == 403


def test_welcome_shows_zero(setup):
    _, client, _ = setup
    page = client.get("/ui/movies/health")
    assert page.status_code == 200, page.text
    assert re.search(r"Mood Review</span><strong>0</strong>", page.text)


@pytest.mark.parametrize("lane", ["cozy", "untagged"])
def test_keep_action_refreshes_health_count_without_cache(setup, lane):
    db, client, _ = setup
    movie = Movie(title="Pending", moods=[Mood(name="Cozy")] if lane == "cozy" else [])
    db.add(movie)
    db.commit()
    assert service.pending_count(db) == 1
    row = service.inventory(db, lane, 1)["card"]
    assert row
    post = client.post(
        route.PATH + "/decision",
        data={"movie_id": movie.id, "lane": lane, "action": "keep", "proof": row["proof"]},
        headers={"Origin": "http://testserver"},
        follow_redirects=False,
    )
    assert post.status_code == 303, post.text
    assert service.inventory(db, lane, 1)["remaining"] == 0
    assert re.search(r"Mood Review</span><strong>0</strong>", client.get("/ui/movies/health").text)


def test_apply_undo_and_stale_evidence(setup):
    db, client, _ = setup
    movie = Movie(title="Dark fixture", moods=[Mood(name="Cozy"), Mood(name="Scary")])
    db.add(movie)
    db.commit()
    headers = {"Origin": "http://testserver"}

    def post(action, proof):
        return client.post(
            route.PATH + "/decision",
            data=dict(movie_id=movie.id, lane="cozy", action=action, proof=proof),
            headers=headers,
            follow_redirects=False,
        )

    proof = service.inventory(db, "cozy", 1)["card"]["proof"]
    movie.plot = "A changed synopsis"
    db.commit()
    assert post("apply", proof).status_code == 409
    proof = service.inventory(db, "cozy", 1)["card"]["proof"]
    assert post("apply", proof).status_code == 303
    assert [m.name for m in movie.moods] == ["Scary"]
    proof = service.inventory(db, "cozy", 1)["history"][0]["proof"]
    assert post("undo", proof).status_code == 303
    assert sorted(m.name for m in movie.moods) == ["Cozy", "Scary"]
