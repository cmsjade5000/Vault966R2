"""Reject malformed public movie writes without changing historic read contracts."""

import pytest
from api.models.movie import Movie


@pytest.mark.parametrize(
    "invalid",
    [
        {"title": " "},
        {"title": "x" * 301},
        {"year": 1700},
        {"runtime": -1},
        {"runtime": 10081},
        {"imdb_id": "bad"},
        {"tmdb_id": 0},
        {"tmdb_id": 2147483648},
        {"imdb_rating": 10.1},
        {"imdb_votes": -1},
        {"rt_score": 101},
        {"certificate": "x" * 31},
        {"poster_url": "x" * 501},
        {"plot": "x" * 20001},
        {"keywords": ["x"] * 301},
        {"genres": ["x" * 101]},
        {"countries": "x" * 2001},
    ],
)
def test_create_movie_rejects_invalid_write_before_persistence(
    client, db_session, admin_headers, invalid
):
    before = db_session.query(Movie).count()
    response = client.post(
        "/movies/", json={"title": "Synthetic Movie", **invalid}, headers=admin_headers
    )
    assert response.status_code == 422
    assert response.json()["error_code"] == "validation_error"
    assert db_session.query(Movie).count() == before


@pytest.mark.parametrize(
    "invalid",
    [
        {"title": "x" * 301},
        {"imdb_id": "bad"},
        {"imdb_votes": 2147483648},
        {"runtime": 10081},
        {"tmdb_payload_sha": "x" * 129},
        {"keywords": ["x"] * 301},
        {"where_to_watch": ["x" * 181]},
        {"backdrop_url": "x" * 501},
    ],
)
def test_patch_movie_size_and_format_validation(client, db_session, admin_headers, invalid):
    movie = db_session.get(Movie, 1)
    before = (
        movie.title,
        movie.imdb_id,
        movie.imdb_votes,
        movie.tmdb_payload_sha,
        movie.keywords,
        movie.where_to_watch,
        movie.backdrop_url,
    )
    response = client.patch("/movies/1", json=invalid, headers=admin_headers)
    assert response.status_code == 422
    db_session.expire_all()
    movie = db_session.get(Movie, 1)
    assert (
        movie.title,
        movie.imdb_id,
        movie.imdb_votes,
        movie.tmdb_payload_sha,
        movie.keywords,
        movie.where_to_watch,
        movie.backdrop_url,
    ) == before


@pytest.mark.parametrize(
    "metadata", [{"runtime": -1}, {"imdb_id": "bad"}, {"keywords": ["x"] * 301}]
)
def test_manual_add_validates_submitted_metadata(client, db_session, admin_headers, metadata):
    before = db_session.query(Movie).count()
    response = client.post(
        "/ui/movies/manual-add",
        json={"title": "Synthetic Manual Movie", "metadata": metadata},
        headers=admin_headers,
    )
    assert response.status_code == 422
    assert db_session.query(Movie).count() == before


def test_existing_legacy_value_still_readable_and_unrelated_edit_allowed(
    client, db_session, admin_headers
):
    movie = db_session.get(Movie, 1)
    movie.title = "x" * 301
    movie.imdb_id = "legacy-invalid-id"
    db_session.commit()
    response = client.get("/movies/")
    assert response.status_code == 200
    assert any(
        m["imdb_id"] == "legacy-invalid-id" and len(m["title"]) == 301 for m in response.json()
    )
    response = client.patch("/movies/1", json={"runtime": 95}, headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["imdb_id"] == "legacy-invalid-id"
    assert len(response.json()["title"]) == 301
    assert response.json()["runtime"] == 95


def test_valid_imdb_id_normalization_and_blank_clear(client, admin_headers):
    response = client.post(
        "/movies/",
        json={"title": "Synthetic Canonical ID", "imdb_id": " TT9999999 "},
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert response.json()["imdb_id"] == "tt9999999"
    response = client.patch(
        f"/movies/{response.json()['id']}", json={"imdb_id": ""}, headers=admin_headers
    )
    assert response.status_code == 200
    assert response.json()["imdb_id"] is None


def test_create_movie_does_not_drop_a_literal_unknown_title(client, admin_headers):
    response = client.post("/movies/", json={"title": " Unknown "}, headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["title"] == "Unknown"


def test_manual_add_provider_invalid_result_is_not_persisted(
    client, db_session, admin_headers, monkeypatch
):
    monkeypatch.setattr("api.routers.ui.manual_add.lookup_movie", lambda *_args: {"runtime": -1})
    before = db_session.query(Movie).count()
    response = client.post(
        "/ui/movies/manual-add", json={"title": "Synthetic Provider Result"}, headers=admin_headers
    )
    assert response.status_code == 422
    assert "Provider metadata is invalid" in response.json()["message"]
    assert db_session.query(Movie).count() == before
