import logging

import httpx
import pytest
from sqlalchemy import text
from fastapi.testclient import TestClient

from api.db import get_db
from api.models.movie import Genre, Mood, Movie
from api.models.person import Person, Role, RoleType
from api.services import movies_detail


def _db_session(client: TestClient):
    override = client.app.dependency_overrides[get_db]
    generator = override()
    db = next(generator)
    try:
        yield db
    finally:
        try:
            next(generator)
        except StopIteration:
            pass


@pytest.fixture()
def detail_movie_setup(client: TestClient):
    for db in _db_session(client):
        genre_sf = Genre(name="Cyberpunk")
        mood_dreamy = Mood(name="Dreamy")
        db.add_all([genre_sf, mood_dreamy])
        db.flush()

        movie = Movie(
            title="Test Detail Movie",
            year=2019,
            runtime=118,
            plot="A deep dive into dream heists.",
            imdb_id="tt9999999",
            tmdb_id=999999,
            imdb_rating=8.7,
            imdb_votes=123456,
            rt_score=91,
            where_to_watch="Netflix; Prime Video",
            languages="English, Japanese",
            countries="USA",
            collection="Dream Saga",
        )
        movie.genres.append(genre_sf)
        movie.moods.append(mood_dreamy)
        db.add(movie)
        db.flush()

        person = Person(name="Case Worker", imdb_id="nm0000001", tmdb_id=1)
        db.add(person)
        db.flush()

        role = Role(
            movie_id=movie.id,
            person_id=person.id,
            role_type=RoleType.ACTOR,
            character_name="Dreamer",
            billing_order=1,
        )
        db.add(role)

        similar_movie = Movie(
            title="Dream Runner",
            year=2020,
            runtime=110,
            imdb_id="tt8888888",
            tmdb_id=888888,
            plot="Similar vibes",
        )
        similar_movie.genres.append(genre_sf)
        similar_movie.moods.append(mood_dreamy)
        db.add(similar_movie)

        db.commit()
        yield movie.id


def test_movie_detail_api(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    resp = client.get(f"/movies/{movie_id}/detail")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["title"] == "Test Detail Movie"
    assert payload["imdb_rating"] == 8.7
    assert payload["roles"][0]["person"]["name"] == "Case Worker"
    assert payload["where_to_watch"] == ["Netflix", "Prime Video"]
    assert payload["similar"]
    assert payload["similar"][0]["runtime"] == 110
    assert payload["flagged"] is False
    assert payload["flag_reason"] is None
    assert payload["flag_notes"] is None
    assert payload["top_billed"][0]["name"] == "Case Worker"
    assert payload["top_billed"][0]["character"] == "Dreamer"
    assert payload["collection_lineup"] == []


def test_movie_detail_api_includes_collection_lineup(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    for db in _db_session(client):
        genre = db.query(Genre).filter(Genre.name == "Cyberpunk").one()
        sequel = Movie(
            title="Dream Saga: Afterimage",
            year=2021,
            runtime=122,
            imdb_id="tt7777777",
            tmdb_id=777777,
            poster_url="https://example.test/afterimage.jpg",
            collection="Dream Saga",
        )
        prequel = Movie(
            title="Dream Saga: Origin",
            year=2017,
            runtime=109,
            imdb_id="tt6666666",
            tmdb_id=666666,
            collection="Dream Saga",
        )
        sequel.genres.append(genre)
        prequel.genres.append(genre)
        db.add_all([sequel, prequel])
        db.commit()

    resp = client.get(f"/movies/{movie_id}/detail")

    assert resp.status_code == 200
    payload = resp.json()
    lineup_titles = [movie["title"] for movie in payload["collection_lineup"]]
    assert lineup_titles == ["Dream Saga: Origin", "Dream Saga: Afterimage"]
    assert "Test Detail Movie" not in lineup_titles


def test_movie_detail_api_infers_collection_lineup_from_title(client: TestClient):
    for db in _db_session(client):
        root = Movie(
            title="Dream Saga",
            year=2016,
            imdb_id="tt5555555",
            tmdb_id=555555,
        )
        sequel = Movie(
            title="Dream Saga II",
            year=2018,
            imdb_id="tt5555556",
            tmdb_id=555556,
            collection="Dream Saga Collection",
        )
        third = Movie(
            title="Dream Saga III",
            year=2020,
            imdb_id="tt5555557",
            tmdb_id=555557,
            collection="Dream Saga Collection",
        )
        db.add_all([root, sequel, third])
        db.commit()
        movie_id = root.id

    resp = client.get(f"/movies/{movie_id}/detail")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["collection"] is None
    assert payload["collection_lineup_label"] == "Dream Saga Collection"
    assert [movie["title"] for movie in payload["collection_lineup"]] == [
        "Dream Saga II",
        "Dream Saga III",
    ]


def test_movie_detail_get_does_not_fetch_provider_similar(
    client: TestClient, detail_movie_setup, monkeypatch
):
    movie_id = detail_movie_setup

    def fail_provider(*args, **kwargs):
        raise AssertionError("GET detail must not call TMDb recommendations")

    monkeypatch.setattr(movies_detail, "_tmdb_related_ids", fail_provider)

    resp = client.get(f"/movies/{movie_id}/detail")

    assert resp.status_code == 200
    assert resp.json()["similar"]


def test_tmdb_related_failure_log_redacts_provider_key(monkeypatch, caplog) -> None:
    sentinel = "SENTINEL_TMDB_LOG_SECRET"

    def unauthorized_response(url, *, params, timeout):
        request = httpx.Request("GET", url, params=params)
        return httpx.Response(401, request=request)

    monkeypatch.setattr(movies_detail.httpx, "get", unauthorized_response)
    caplog.set_level(logging.WARNING, logger=movies_detail.__name__)

    result = movies_detail._tmdb_related_ids(sentinel, 9_999_991, "recommendations")

    assert result == ()
    message = caplog.messages[-1]
    assert sentinel not in message
    assert "[REDACTED]" in message
    assert "401 Unauthorized" in message
    assert "recommendations" in message


def test_movie_detail_template(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    resp = client.get(f"/ui/movies/{movie_id}")
    assert resp.status_code == 200
    html = resp.text
    assert "Case Worker" in html
    assert "Top billed" in html
    assert "1 hour, 58 minutes" in html
    assert 'data-runtime="118"' in html
    assert "2 hours" not in html
    assert "Dream Runner" in html
    assert "110 min" in html
    assert "hero-decision" in html
    assert "IMDb 8.7" in html
    assert "RT 91%" in html
    assert ".poster--empty[hidden]" in open("static/css/movie_detail.css", encoding="utf-8").read()
    assert "data-copy-vault" in html
    assert 'data-vault-busy-message="Returning to the Library…"' in html
    assert "js/back_link.js?v=" in html
    assert "js/poster_fallback.js?v=" in html
    assert "css/movies.css?v=" in html
    assert "css/movie_detail.css?v=" in html
    assert "css/movie_components.css?v=" in html
    assert "js/movie_detail.js?v=" in html
    assert "js/movie_preferences.js?v=" in html
    assert "js/movie_detail_edit.js?v=" in html
    assert "js/movies_page.js" not in html
    assert "data-poster-focus" in html
    assert "data-poster-focus-backdrop" in html
    assert 'aria-label="Enlarge Test Detail Movie poster"' in html
    assert 'class="library-grid"' in html
    assert 'class="library-card"' in html
    assert 'class="library-card__actions"' in html
    assert 'class="preference-icon' in html
    assert 'class="preference-button' not in html
    assert "detail-rec-card" not in html
    assert "Pair with this" not in html
    assert "detail-recs--universe" not in html
    assert "More Like This" in html
    assert "Similar energy from the vault" not in html
    assert "(123,456 votes)" in html
    assert "data-flag-dialog" in html
    assert "data-flag-form" in html
    assert "Flag for review" in html
    assert "adminToken" not in html
    assert "data-trailer-action" in html
    assert "Play Trailer" in html
    poster_shell = html.split('<div class="poster-shell">', 1)[1].split(
        '<div class="hero-meta">',
        1,
    )[0]
    actions = html.split('<div class="detail-hero-actions">', 1)[1].split(
        '<div class="sections">', 1
    )[0]
    assert actions.index('data-preference-type="like"') < actions.index(
        'data-preference-type="watchlist"'
    )
    assert actions.index('data-preference-type="watchlist"') < actions.index("data-trailer-action")
    assert "data-trailer-action" not in poster_shell
    assert "data-trailer-action" in actions
    trailer_action = html.split('class="trailer-action"', 1)[1].split(">", 1)[0]
    assert "hidden" in trailer_action
    assert "https://www.youtube-nocookie.com/embed/" not in html


@pytest.mark.parametrize(
    ("return_to", "expected_href", "expected_label", "expected_message"),
    [
        (
            "/ui/discover",
            "/ui/discover",
            "← Back to Discover",
            "Returning to Discover…",
        ),
        (
            "/ui/match?answers=cozy,low&reroll=2",
            "/ui/match?answers=cozy,low&amp;reroll=2",
            "← Back to Picker",
            "Returning to the Picker…",
        ),
        (
            "/ui/movies?q=Blade+Runner&view=list&page=2#results",
            "/ui/movies?q=Blade+Runner&amp;view=list&amp;page=2#results",
            "← Back to Library",
            "Returning to the Library…",
        ),
        (
            "/ui/watchlist",
            "/ui/watchlist",
            "← Back to Watchlist",
            "Returning to the Watchlist…",
        ),
    ],
)
def test_movie_detail_preserves_allowed_return_context(
    client: TestClient,
    detail_movie_setup,
    return_to: str,
    expected_href: str,
    expected_label: str,
    expected_message: str,
) -> None:
    response = client.get(
        f"/ui/movies/{detail_movie_setup}",
        params={"return_to": return_to},
    )

    assert response.status_code == 200
    assert f'href="{expected_href}"' in response.text
    assert f'data-vault-busy-message="{expected_message}"' in response.text
    assert 'data-back-context="explicit"' in response.text
    assert expected_label in response.text


@pytest.mark.parametrize(
    "return_to",
    [
        "https://evil.test/ui/movies",
        "//evil.test/ui/movies",
        "/login",
        "/ui/movies/42",
        "/ui/movies?" + ("q" * 2040),
    ],
)
def test_movie_detail_rejects_untrusted_return_context(
    client: TestClient,
    detail_movie_setup,
    return_to: str,
) -> None:
    response = client.get(
        f"/ui/movies/{detail_movie_setup}",
        params={"return_to": return_to},
    )

    assert response.status_code == 200
    assert 'href="/ui/movies"' in response.text
    assert 'data-back-context="default"' in response.text
    assert "← Back to results" in response.text


def test_movie_detail_poster_has_a_safe_failure_fallback(
    client: TestClient,
    detail_movie_setup,
) -> None:
    for db in _db_session(client):
        movie = db.get(Movie, detail_movie_setup)
        assert movie is not None
        movie.poster_url = "https://example.test/poster.jpg"
        db.commit()

    response = client.get(f"/ui/movies/{detail_movie_setup}")

    assert response.status_code == 200
    poster_shell = response.text.split('<div class="poster-shell">', 1)[1].split(
        '<div class="hero-meta">',
        1,
    )[0]
    assert "data-poster-frame" in poster_shell
    assert "data-poster-image" in poster_shell
    assert "data-poster-fallback hidden" in poster_shell


def test_movie_detail_template_shows_collection_lineup(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    for db in _db_session(client):
        genre = db.query(Genre).filter(Genre.name == "Cyberpunk").one()
        related = Movie(
            title="Dream Saga: Afterimage",
            year=2021,
            runtime=122,
            imdb_id="tt7777777",
            tmdb_id=777777,
            poster_url="https://example.test/afterimage.jpg",
            collection="Dream Saga",
        )
        related.genres.append(genre)
        db.add(related)
        db.commit()

    resp = client.get(f"/ui/movies/{movie_id}")

    assert resp.status_code == 200
    html = resp.text
    assert "detail-recs--universe" in html
    assert "Dream Saga" in html
    assert "Dream Saga: Afterimage" in html
    assert 'data-event-context="collection_lineup"' in html


def test_movie_detail_template_shows_inferred_collection_lineup(client: TestClient):
    for db in _db_session(client):
        root = Movie(
            title="Dream Saga",
            year=2016,
            imdb_id="tt5555555",
            tmdb_id=555555,
        )
        related = Movie(
            title="Dream Saga II",
            year=2018,
            imdb_id="tt5555556",
            tmdb_id=555556,
            collection="Dream Saga Collection",
        )
        db.add_all([root, related])
        db.commit()
        movie_id = root.id

    resp = client.get(f"/ui/movies/{movie_id}")

    assert resp.status_code == 200
    html = resp.text
    assert "detail-recs--universe" in html
    assert "Dream Saga Collection" in html
    assert "Dream Saga II" in html


def test_movie_detail_template_shows_cached_trailer_pill(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    for db in _db_session(client):
        movie = db.query(Movie).filter(Movie.id == movie_id).one()
        movie.trailer_site = "youtube"
        movie.trailer_key = "cached_123"
        movie.trailer_name = "Official Trailer"
        movie.trailer_url = "https://www.youtube.com/watch?v=cached_123"
        db.add(movie)
        db.commit()

    resp = client.get(f"/ui/movies/{movie_id}")

    assert resp.status_code == 200
    html = resp.text
    assert "Play Trailer" in html
    assert 'class="trailer-action"' in html
    assert "data-trailer-action" in html
    actions = html.split('<div class="detail-hero-actions">', 1)[1].split(
        '<div class="sections">', 1
    )[0]
    assert actions.index('data-preference-type="like"') < actions.index(
        'data-preference-type="watchlist"'
    )
    assert actions.index('data-preference-type="watchlist"') < actions.index("data-trailer-action")
    assert "Play Trailer" in actions
    assert "TMDb" not in actions
    assert 'href="https://www.themoviedb.org/movie/999999"' in html
    trailer_action = html.split('class="trailer-action"', 1)[1].split(">", 1)[0]
    assert "hidden" not in trailer_action
    assert 'data-trailer-embed-url="https://www.youtube-nocookie.com/embed/cached_123"' in html


def test_movie_detail_renders_spotlight_context_when_requested(
    client: TestClient, detail_movie_setup
):
    movie_id = detail_movie_setup

    response = client.get(f"/ui/movies/{movie_id}?spotlight=1")

    assert response.status_code == 200
    assert "spotlight-banner" in response.text


def test_movie_detail_accepts_json_languages_and_countries(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    for db in _db_session(client):
        movie = db.query(Movie).filter(Movie.id == movie_id).one()
        movie.languages = ["English", "en"]
        movie.countries = ["United States of America", "US"]
        db.add(movie)
        db.commit()

    resp = client.get(f"/movies/{movie_id}/detail")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["languages"] == ["English", "en"]
    assert payload["countries"] == ["United States of America", "US"]
    assert payload["languages_iso"] == ["en"]
    assert payload["countries_iso"] == ["US"]
    assert "English" in payload["languages_display"]
    assert "United States" in payload["countries_display"]


def test_movie_detail_flag_status(
    client: TestClient, detail_movie_setup, admin_headers: dict[str, str]
):
    movie_id = detail_movie_setup
    client.post(
        f"/movies/{movie_id}/flag",
        json={"reason": "Poster/backdrop issue"},
        headers=admin_headers,
    )
    resp = client.get(f"/movies/{movie_id}/detail")
    assert resp.status_code == 200
    assert resp.json()["flagged"] is True
    assert resp.json()["flag_reason"] == "Poster/backdrop issue"


def test_movie_detail_handles_dict_languages_and_countries(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    for db in _db_session(client):
        movie = db.query(Movie).filter(Movie.id == movie_id).one()
        movie.languages = {"en": "English", "fr": "French"}
        movie.countries = {"US": "United States"}
        db.add(movie)
        db.commit()

    resp = client.get(f"/movies/{movie_id}/detail")
    assert resp.status_code == 200
    payload = resp.json()
    assert "en" in payload["languages"]
    assert "US" in payload["countries"]


def test_movie_detail_skips_roles_missing_people(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    for db in _db_session(client):
        orphan_role = Role(
            movie_id=movie_id,
            person_id=999999,
            role_type=RoleType.ACTOR,
            character_name="Ghost",
            billing_order=2,
        )
        db.add(orphan_role)
        db.commit()

    resp = client.get(f"/movies/{movie_id}/detail")
    assert resp.status_code == 200
    payload = resp.json()
    assert all(role["person_id"] != 999999 for role in payload["roles"])


def test_movie_detail_handles_invalid_role_type(client: TestClient, detail_movie_setup):
    movie_id = detail_movie_setup
    for db in _db_session(client):
        person = Person(name="Edge Case", imdb_id="nm2222222", tmdb_id=2222)
        db.add(person)
        db.flush()
        db.execute(
            text("""
                INSERT INTO roles (movie_id, person_id, role_type, character_name, billing_order)
                VALUES (:movie_id, :person_id, :role_type, :character_name, :billing_order)
                """),
            {
                "movie_id": movie_id,
                "person_id": person.id,
                "role_type": "PRODUCER",
                "character_name": "Unknown",
                "billing_order": 2,
            },
        )
        db.commit()

    resp = client.get(f"/movies/{movie_id}/detail")
    assert resp.status_code == 200


def test_recommendation_shelf_is_limited_to_four_tiles(client, detail_movie_setup):
    for db in _db_session(client):
        genre = db.query(Genre).filter(Genre.name == "Cyberpunk").one()
        for index in range(7):
            db.add(
                Movie(
                    title=f"Synthetic Similar Film {index}",
                    year=2010 + index,
                    runtime=118,
                    imdb_id=f"tt{7700000 + index}",
                    tmdb_id=770000 + index,
                    genres=[genre],
                )
            )
        db.commit()

    page = client.get(f"/ui/movies/{detail_movie_setup}")
    assert page.status_code == 200
    shelf = page.text.split('detail-recs--more">', 1)[1].split("</section>", 1)[0]
    assert shelf.count('role="listitem"') == 4
    assert "Cyberpunk" in shelf
    assert "IMDb " not in shelf
