import re

import pytest
from html import unescape
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from api.models.flic_preset import FlicPreset
from api.models.movie import Genre, Mood, Movie
from api.models.movie_flag import MovieFlag
from api.models.movie_review import MovieReviewCheck
from api.models.person import Person, Role, RoleType
from api.routers.ui import grid as grid_router
from api.services import movies_curated
from api.services.semantic_search import SemanticSearchError, SemanticSearchUnavailable
from api.services.movie_review import (
    apply_all_title_year_corrections,
    detect_review_issues,
    get_review_queue,
)
from api.services.profiles import get_profiles
from api.services.ui.grid import FILTER_COOKIE_NAME, FILTER_COOKIE_PATH, dump_filter_cookie


def test_movies_grid_persists_filters_via_cookie(client: TestClient) -> None:
    first = client.get(
        "/ui/movies",
        params={
            "genres": "Science Fiction",
            "order_by": "runtime_asc",
        },
    )
    assert first.status_code == 200
    assert client.cookies.get(FILTER_COOKIE_NAME) is not None

    second = client.get("/ui/movies")
    assert second.status_code == 200
    html = second.text
    assert 'id="genres-input" value="Science Fiction"' in html
    assert 'data-clear-filter="genre" data-filter-value="Science Fiction"' in html
    assert 'option value="runtime_asc" selected' in html
    assert "Blade Runner" in html
    assert "Toy Story" not in html


def test_movies_grid_explicit_clear_removes_cookie_backed_preset(
    client: TestClient,
) -> None:
    selected = client.get("/ui/movies", params={"preset": "hidden-gems"})
    assert selected.status_code == 200

    restored = client.get("/ui/movies")
    assert 'id="preset-input" value="hidden-gems"' in restored.text
    assert 'data-clear-filter="preset"' in restored.text

    cleared = client.get("/ui/movies", params={"_filters": "1", "page": "1"})
    assert cleared.status_code == 200
    assert 'id="preset-input" value=""' in cleared.text
    assert 'data-clear-filter="preset"' not in cleared.text

    restored_after_clear = client.get("/ui/movies")
    assert 'id="preset-input" value=""' in restored_after_clear.text
    assert 'data-clear-filter="preset"' not in restored_after_clear.text


def test_movies_grid_preset_chip_applies_and_persists_via_cookie(
    client: TestClient,
) -> None:
    selected = client.get("/ui/movies", params={"preset": "under-100", "view": "list"})
    assert selected.status_code == 200
    html = selected.text
    assert 'data-preset-key="under-100"' in html
    assert 'class="chip chip-preset is-active"' in html
    assert 'id="preset-input" value="under-100"' in html
    assert 'data-clear-filter="preset"' in html
    assert "Toy Story" in html
    assert "Blade Runner" not in html

    restored = client.get("/ui/movies")
    assert restored.status_code == 200
    assert 'id="preset-input" value="under-100"' in restored.text
    assert 'data-preset-key="under-100"' in restored.text
    assert "Toy Story" in restored.text
    assert "Blade Runner" not in restored.text


def test_movies_grid_surfaces_saved_fliclist_chips(
    client: TestClient,
    db_session,
) -> None:
    db_session.add(
        FlicPreset(
            name="Thoughtful Dramas",
            filters={
                "genres": ["Drama"],
                "moods": ["Atmospheric"],
                "runtime_max": 125,
            },
        )
    )
    db_session.commit()

    page = client.get("/ui/movies")

    assert page.status_code == 200
    html = page.text
    assert 'id="fliclists"' in html
    assert 'class="chip chip-preset"' in html
    assert 'data-preset-name="Thoughtful Dramas"' in html
    assert '"genres": ["Drama"]' in html
    assert '"moods": ["Atmospheric"]' in html
    assert '"runtime_max": 125' in html


def test_movies_grid_ignores_invalid_cookie_backed_filters(client: TestClient) -> None:
    client.cookies.set(
        FILTER_COOKIE_NAME,
        dump_filter_cookie(
            {
                "year_min": "not-a-year",
                "order_by": "sideways",
                "preset": "hidden-gems",
                "page": 4,
            }
        ),
        domain="testserver",
        path=FILTER_COOKIE_PATH,
    )

    response = client.get("/ui/movies")

    assert response.status_code == 200
    html = response.text
    assert 'id="preset-input" value=""' in html
    assert 'id="year-min-input" value=""' in html
    assert 'option value="title_asc" selected' in html
    assert "Blade Runner" in html


def test_movies_grid_rejects_invalid_explicit_filters(client: TestClient) -> None:
    response = client.get("/ui/movies", params={"order_by": "sideways"})

    assert response.status_code == 400


def test_movies_grid_view_switch_preserves_cookie_backed_filters(client: TestClient) -> None:
    selected = client.get(
        "/ui/movies",
        params={"genres": "Science Fiction", "order_by": "runtime_asc"},
    )
    assert selected.status_code == 200

    switched = client.get("/ui/movies", params={"view": "list"})
    assert switched.status_code == 200
    html = switched.text
    assert 'id="genres-input" value="Science Fiction"' in html
    assert 'option value="runtime_asc" selected' in html
    assert 'input type="hidden" name="view" value="list"' in html
    assert "Blade Runner" in html
    assert "Toy Story" not in html


def test_movies_list_view_renders_modern_list_rows(client: TestClient) -> None:
    response = client.get("/ui/movies", params={"view": "list"})

    assert response.status_code == 200
    html = response.text
    assert "data-results-table" in html
    assert 'id="results-table-table"' in html
    assert "data-results-grid" not in html
    assert 'class="library-list-movie"' in html
    assert 'class="library-list-id"' not in html
    assert 'data-label="Vault ID"' not in html
    assert 'class="library-list-meta"' in html
    assert "data-preference-button" in html
    assert "data-table-sort" in html


def test_library_detail_links_preserve_query_and_poster_fallback(
    client: TestClient,
    db_session,
) -> None:
    movie = db_session.get(Movie, 1)
    assert movie is not None
    movie.poster_url = "https://example.test/poster.jpg"
    db_session.commit()

    response = client.get(
        "/ui/movies",
        params={"q": "Blade Runner", "view": "list", "page": 1},
    )

    assert response.status_code == 200
    html = response.text
    detail_href = re.search(r'href="(/ui/movies/1\?return_to=[^"]+)"', html)
    assert detail_href is not None
    return_to = parse_qs(urlsplit(unescape(detail_href.group(1))).query)["return_to"][0]
    return_url = urlsplit(return_to)
    assert return_url.path == "/ui/movies"
    assert parse_qs(return_url.query) == {
        "page": ["1"],
        "q": ["Blade Runner"],
        "view": ["list"],
    }
    assert "data-poster-frame" in html
    assert "data-poster-image" in html
    assert "data-poster-fallback hidden" in html


def test_movies_library_renders_quiet_inline_status_slot(client: TestClient) -> None:
    response = client.get("/ui/movies")

    assert response.status_code == 200
    html = response.text
    assert '<div class="library-results-status" data-library-results-status hidden></div>' in html
    assert "data-library-results-status aria-live" not in html


def test_movies_list_view_title_sort_sets_aria_sort(client: TestClient) -> None:
    ascending = client.get(
        "/ui/movies",
        params={"view": "list", "order_by": "title_asc"},
    )
    descending = client.get(
        "/ui/movies",
        params={"view": "list", "order_by": "title_desc"},
    )

    assert ascending.status_code == 200
    assert '<th scope="col" aria-sort="ascending">' in ascending.text
    assert '<th scope="col" aria-sort="descending">' in descending.text


def test_movies_list_view_vault_id_sort_does_not_render_vault_id_column(
    client: TestClient,
) -> None:
    response = client.get(
        "/ui/movies",
        params={"view": "list", "order_by": "id_asc"},
    )

    assert response.status_code == 200
    assert 'data-label="Vault ID"' not in response.text
    assert 'class="library-list-id"' not in response.text
    assert "Vault ID ↑" in response.text


def test_movies_sort_dropdown_includes_random_option(client: TestClient) -> None:
    response = client.get("/ui/movies", params={"view": "list", "order_by": "random"})

    assert response.status_code == 200
    assert '<option value="random" selected>Random</option>' in response.text


def test_movies_grid_filters_by_mood(client: TestClient) -> None:
    response = client.get("/ui/movies", params={"moods": "Moody"})
    assert response.status_code == 200
    html = response.text
    assert '<h3 id="filter-moods-heading">Moods</h3>' in html
    assert 'data-filter-group="moods"' in html
    assert (
        'data-filter-value="Atmospheric" data-dialog-toggle aria-pressed="false"'
        ">Atmospheric</button>"
    ) in html
    assert (
        'data-filter-value="High-energy" data-dialog-toggle aria-pressed="false"'
        ">High-energy</button>"
    ) in html
    assert 'id="moods-input" value="Atmospheric"' in html
    assert 'data-clear-filter="mood" data-filter-value="Atmospheric"' in html
    assert "Blade Runner" in html
    assert "The Matrix" not in html


def test_library_card_can_be_flagged_for_review(client: TestClient, db_session) -> None:
    movie = db_session.query(Movie).filter(Movie.title == "Blade Runner").one()

    page = client.get("/ui/movies")
    assert "data-review-flag-button" in page.text
    flag_button_match = re.search(
        r"<button\b[^>]*data-review-flag-button[^>]*>",
        page.text,
        re.DOTALL,
    )
    assert flag_button_match is not None
    flag_button = flag_button_match.group(0)
    assert 'aria-hidden="true"' not in flag_button
    assert 'tabindex="-1"' not in flag_button
    assert 'title="Flag for review"' in flag_button
    assert "js/card_review_flag.js?v=" in page.text

    response = client.post(f"/ui/movies/{movie.id}/review-flag")
    assert response.status_code == 200
    assert response.json() == {"movie_id": movie.id, "flagged": True}

    db_session.expire_all()
    flag = db_session.get(MovieFlag, movie.id)
    assert flag is not None
    assert flag.reason == "Human review"
    assert flag.notes == "Flagged for review"

    repeated = client.post(f"/ui/movies/{movie.id}/review-flag")
    assert repeated.status_code == 200
    assert db_session.query(MovieFlag).filter(MovieFlag.movie_id == movie.id).count() == 1


def test_library_review_flag_rejects_unknown_movie(client: TestClient) -> None:
    response = client.post("/ui/movies/999999/review-flag")
    assert response.status_code == 404


def test_movie_detail_flag_can_be_managed_without_admin_token(
    client: TestClient, db_session
) -> None:
    movie = db_session.query(Movie).filter(Movie.title == "Blade Runner").one()

    create = client.put(
        f"/ui/movies/{movie.id}/flag",
        json={
            "reason": "Wrong runtime/year",
            "notes": "Runtime appears to be from another release.",
        },
    )
    assert create.status_code == 200
    assert create.json()["reason"] == "Wrong runtime/year"
    assert create.json()["notes"] == "Runtime appears to be from another release."

    page = client.get(f"/ui/movies/{movie.id}")
    assert page.status_code == 200
    assert "Needs review" in page.text
    assert "Wrong runtime/year" in page.text
    assert "Runtime appears to be from another release." in page.text
    assert "Manage flag" in page.text

    resolve = client.delete(f"/ui/movies/{movie.id}/flag")
    assert resolve.status_code == 204
    db_session.expire_all()
    assert db_session.get(MovieFlag, movie.id) is None


def test_movie_detail_flag_rejects_unexpected_input(client: TestClient) -> None:
    response = client.put(
        "/ui/movies/1/flag",
        json={
            "reason": "Metadata cleanup",
            "notes": "Check title",
            "admin_token": "not accepted",
        },
    )
    assert response.status_code == 422


def test_reviewer_can_report_movie_but_cannot_manage_flags(
    client: TestClient,
    db_session,
    login_profile,
) -> None:
    login_profile(2)

    detail = client.get("/ui/movies/1")
    assert detail.status_code == 200
    assert "Report issue" in detail.text
    assert "Manage flag" not in detail.text
    assert "data-edit-button" not in detail.text

    report = client.post(
        "/movies/1/flag/report",
        json={"reason": "Wrong runtime/year", "notes": "Runtime looks off."},
        headers={"Origin": "http://testserver"},
    )
    assert report.status_code == 200
    body = report.json()
    assert body["movie_id"] == 1
    assert body["reported_by_profile_id"] == 2

    db_session.expire_all()
    flag = db_session.get(MovieFlag, 1)
    assert flag is not None
    assert flag.reason == "Wrong runtime/year"
    assert flag.notes == "Runtime looks off."
    assert flag.reported_by_profile_id == 2

    overwrite = client.put(
        "/ui/movies/1/flag",
        json={"reason": "Other", "notes": "Reviewer should not manage."},
        headers={"Origin": "http://testserver"},
    )
    assert overwrite.status_code == 403

    resolve = client.delete(
        "/ui/movies/1/flag",
        headers={"Origin": "http://testserver"},
    )
    assert resolve.status_code == 403

    db_session.expire_all()
    flag = db_session.get(MovieFlag, 1)
    assert flag is not None
    assert flag.reason == "Wrong runtime/year"


def test_reviewer_report_does_not_overwrite_existing_admin_flag(
    client: TestClient,
    db_session,
    login_profile,
) -> None:
    db_session.add(
        MovieFlag(
            movie_id=1,
            reason="Movie mismatch",
            notes="Admin context stays.",
        )
    )
    db_session.commit()

    login_profile(2)

    response = client.post(
        "/movies/1/flag/report",
        json={"reason": "Other", "notes": "Reviewer context."},
        headers={"Origin": "http://testserver"},
    )

    assert response.status_code == 200
    assert response.json()["reported_by_profile_id"] == 2

    db_session.expire_all()
    flag = db_session.get(MovieFlag, 1)
    assert flag is not None
    assert flag.reason == "Movie mismatch"
    assert flag.notes == "Admin context stays."
    assert flag.reported_by_profile_id == 2


def test_reviewer_report_requires_same_origin(
    client: TestClient,
    login_profile,
) -> None:
    login_profile(2)

    payload = {"reason": "Wrong runtime/year", "notes": "Runtime looks off."}
    missing_origin = client.post("/movies/1/flag/report", json=payload)
    cross_origin = client.post(
        "/movies/1/flag/report",
        json=payload,
        headers={"Origin": "http://evil.test"},
    )
    same_origin = client.post(
        "/movies/1/flag/report",
        json=payload,
        headers={"Origin": "http://testserver"},
    )

    assert missing_origin.status_code == 403
    assert cross_origin.status_code == 403
    assert same_origin.status_code == 200


def test_admin_can_manage_movie_detail_flags_with_session(
    client: TestClient,
    db_session,
    login_profile,
) -> None:
    login_profile(1)

    detail = client.get("/ui/movies/1")
    assert detail.status_code == 200
    assert 'data-flag-mode="manage"' in detail.text
    assert "data-edit-button" in detail.text

    create = client.put(
        "/ui/movies/1/flag",
        json={"reason": "Metadata cleanup", "notes": "Admin note."},
        headers={"Origin": "http://testserver"},
    )
    assert create.status_code == 200
    assert create.json()["reason"] == "Metadata cleanup"

    resolve = client.delete(
        "/ui/movies/1/flag",
        headers={"Origin": "http://testserver"},
    )
    assert resolve.status_code == 204

    db_session.expire_all()
    assert db_session.get(MovieFlag, 1) is None


def test_reviewer_cannot_open_admin_health_or_review_routes(
    client: TestClient,
    login_profile,
) -> None:
    login_profile(2)

    library = client.get("/ui/movies")
    assert library.status_code == 200
    assert "Vault Health" not in library.text

    for path in (
        "/ui/movies/health",
        "/ui/movies/health/missing",
        "/ui/flags",
        "/ui/review",
        "/ui/source-sync",
        "/ui/first-import",
    ):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 403


def test_admin_compatibility_routes_redirect_to_health_workbench(client: TestClient) -> None:
    expected_locations = {
        "/ui/flags": "/ui/movies/health?view=flags#review-workbench",
        "/ui/review": "/ui/movies/health#review-workbench",
        "/ui/source-sync": "/ui/movies/health#source-synchronization",
    }

    for path, location in expected_locations.items():
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 302
        assert response.headers["location"] == location


def test_empty_library_shows_admin_first_import_cta(
    client: TestClient,
    db_session,
) -> None:
    for movie in db_session.query(Movie).all():
        db_session.delete(movie)
    db_session.commit()

    page = client.get("/ui/movies")

    assert page.status_code == 200
    assert "Your library is empty" in page.text
    assert 'href="/ui/first-import"' in page.text
    assert "Nothing matched these filters." not in page.text
    assert 'href="/ui/movies">Clear all</a>' not in page.text


def test_empty_library_hides_first_import_cta_for_reviewer(
    client: TestClient,
    db_session,
    login_profile,
) -> None:
    login_profile(2)
    for movie in db_session.query(Movie).all():
        db_session.delete(movie)
    db_session.commit()

    page = client.get("/ui/movies")

    assert page.status_code == 200
    assert "Your library is empty" in page.text
    assert 'href="/ui/first-import"' not in page.text


def test_filtered_empty_library_state_still_offers_clear_all(client: TestClient) -> None:
    page = client.get("/ui/movies", params={"q": "not-in-the-vault"})

    assert page.status_code == 200
    assert "Nothing matched these filters." in page.text
    assert 'href="/ui/movies?_filters=1">Clear all</a>' in page.text
    assert 'href="/ui/first-import"' not in page.text
    cleared = client.get("/ui/movies?_filters=1")
    assert "Nothing matched these filters." not in cleared.text
    assert 'data-clear-filter="q"' not in cleared.text


def test_first_import_page_reuses_source_sync_upload_flow(client: TestClient) -> None:
    page = client.get("/ui/first-import")

    assert page.status_code == 200
    assert "<h1>First import</h1>" in page.text
    assert (
        'method="post" action="/ui/first-import/upload" enctype="multipart/form-data"' in page.text
    )
    assert 'name="source_file"' in page.text
    assert (
        'accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"'
        in page.text
    )
    assert "Preview import" in page.text


def test_movies_grid_paginates_in_complete_36_card_pages(client: TestClient, db_session) -> None:
    for index in range(10):
        db_session.add(
            Movie(
                title=f"Pagination Movie {index:02d}",
                year=2020,
                runtime=100,
                imdb_id=f"ttpagination{index:02d}",
                tmdb_id=9000 + index,
            )
        )
    db_session.commit()

    first_page = client.get("/ui/movies", params={"page": 1, "view": "grid"})
    second_page = client.get("/ui/movies", params={"page": 2, "view": "grid"})

    assert first_page.status_code == 200
    assert second_page.status_code == 200
    assert first_page.text.count("data-movie-card") == 36
    assert second_page.text.count("data-movie-card") == 7
    assert "Page 1 of 2" in first_page.text
    assert "Page 2 of 2" in second_page.text
    assert "page=0" not in first_page.text
    assert 'data-disabled="true"' in first_page.text
    assert 'data-goto-page="1"' in first_page.text
    assert 'data-goto-page="1"' in second_page.text
    assert 'data-disabled="true"' in second_page.text


def test_library_search_is_prominent_and_searches_identity_fields(
    client: TestClient, db_session
) -> None:
    movie = db_session.query(Movie).filter(Movie.title == "Blade Runner").one()
    movie.vault_id = "V0001"
    director = Person(name="Ridley Scott")
    db_session.add(director)
    db_session.flush()
    db_session.add(
        Role(
            movie_id=movie.id,
            person_id=director.id,
            role_type=RoleType.DIRECTOR,
        )
    )
    db_session.commit()

    page = client.get("/ui/movies")

    assert page.text.count("<main ") == 1
    assert '<main id="main" class="app-main">' in page.text
    assert '<main class="library-shell page-shell"' not in page.text
    assert '<div class="library-shell page-shell" id="results" data-results-shell>' in page.text
    assert '<section class="library-search-panel" aria-label="Search your Vault">' in page.text
    assert 'id="library-search-title"' not in page.text
    assert "Find a movie by title" not in page.text
    assert 'placeholder="Title, actor, year, plot phrase, or Vault ID"' in page.text
    search_label = page.text.index('<label class="sr-only" for="search-q">')
    search_label_end = page.text.index("</label>", search_label)
    search_input = page.text.index('id="search-q"')
    search_button = page.text.index('id="search-button"')
    assert search_label < search_label_end < search_input < search_button
    assert 'enterkeyhint="search"' in page.text
    assert 'aria-label="Open filters"' in page.text
    assert 'aria-label="Random trusted movie"' in page.text
    assert "data-vault-busy" in page.text
    assert "Vault is thinking" in page.text
    assert 'aria-label="Grid view"' in page.text
    assert 'aria-label="List view"' in page.text
    assert "data-filters-summary" in page.text
    assert 'aria-label="Pending filter selections"' in page.text
    assert "data-filters-reset" in page.text
    assert 'aria-labelledby="filters-dialog-title"' in page.text
    assert 'aria-describedby="filters-dialog-description"' in page.text
    assert '<h2 id="filters-dialog-title">Filters</h2>' in page.text
    assert '<p id="filters-dialog-description">Narrow the collection.</p>' in page.text
    assert 'aria-labelledby="edit-dialog-title"' in page.text
    assert 'aria-describedby="edit-dialog-description"' in page.text
    assert '<h2 id="edit-dialog-title">Edit Movie</h2>' in page.text
    assert '<p id="edit-dialog-description">Update this movie\'s metadata.</p>' in page.text
    assert page.text.count('data-dialog-toggle aria-pressed="false"') >= 4
    assert 'data-year-range="" data-dialog-toggle aria-pressed="false"' in page.text
    assert (
        'data-runtime-max="custom" aria-label="Custom runtime" data-dialog-toggle aria-pressed="false"'
        in page.text
    )
    assert 'id="year-custom" hidden' in page.text
    assert 'id="runtime-custom" hidden' in page.text
    assert 'id="fliclists"' in page.text
    assert 'class="chip chip-preset"' in page.text
    assert 'data-preset-key="hidden-gems"' in page.text
    assert "css/movies.css?v=" in page.text
    assert "css/movie_components.css?v=" in page.text
    assert "js/library_page.js?v=" in page.text
    assert "css/base.css?v=" in page.text
    assert '<span class="brand-mark">Vault 966</span>' in page.text
    assert 'class="brand"\n            href="/ui/movies"' in page.text
    assert 'data-nav-toggle\n            aria-expanded="false"' in page.text
    assert 'aria-controls="primary-nav"' in page.text
    assert 'aria-label="Open primary navigation"' in page.text
    assert '<nav\n            class="primary-nav"' in page.text
    assert 'aria-label="Primary navigation"' in page.text
    assert 'role="menubar"' not in page.text
    assert 'role="menuitem"' not in page.text
    assert "Movie dispatch" not in page.text
    assert "js/base.js?v=" in page.text

    by_vault_id = client.get("/ui/movies", params={"q": "V0001"})
    by_year = client.get("/ui/movies", params={"q": "1982"})
    by_person = client.get("/ui/movies", params={"q": "Ridley Scott"})

    assert "Blade Runner" in by_vault_id.text
    assert "Blade Runner" in by_year.text
    assert "Blade Runner" in by_person.text


def test_library_filter_groups_and_custom_fields_have_distinct_accessible_names(
    client: TestClient,
) -> None:
    page = client.get("/ui/movies")
    assert page.status_code == 200
    for group, name in (
        ("genres", "Genres"),
        ("moods", "Moods"),
        ("decade", "Decade"),
        ("runtime", "Runtime"),
        ("audience", "Audience"),
    ):
        heading = f"filter-{group}-heading"
        assert f'<h3 id="{heading}">{name}</h3>' in page.text
        assert page.text.count(f'role="group" aria-labelledby="{heading}"') == 1
    for field, label in (
        ("year-custom-min", "From year"),
        ("year-custom-max", "To year"),
        ("runtime-custom-input", "Max minutes (runtime)"),
    ):
        assert f'id="{field}" aria-label="{label}" type="number"' in page.text
    assert 'data-year-range="custom" aria-label="Custom year range"' in page.text
    assert 'data-runtime-max="custom" aria-label="Custom runtime"' in page.text


def test_top_movies_page_has_one_main_landmark(client: TestClient) -> None:
    page = client.get("/ui/movies/top")

    assert page.status_code == 200
    assert page.text.count("<main ") == 1
    assert '<main id="main" class="app-main">' in page.text
    assert '<div class="top-leaderboard" aria-live="polite">' in page.text
    assert '<main class="top-leaderboard"' not in page.text


def test_health_page_uses_vault_health_title_and_prioritizes_metrics(
    client: TestClient,
) -> None:
    response = client.get("/ui/movies/health")

    assert response.status_code == 200
    assert "<h1>Vault Health</h1>" in response.text
    assert 'class="library-heading"' in response.text
    assert "items need" in response.text
    assert "Back to movies" not in response.text
    assert response.text.count('data-vault-busy-message="Checking Vault Health…"') == 2
    assert "Vault dashboard" in response.text
    assert "What changed, what needs decisions, and what is incomplete." in response.text
    assert "Open decisions" in response.text
    assert "New additions" in response.text
    assert "Outdated fields" in response.text
    assert "Advanced maintenance" in response.text
    assert 'href="#metadata-maintenance">Advanced maintenance</a>' in response.text
    assert "Run full metadata maintenance" not in response.text
    assert "This does not accept source rows" in response.text
    assert "Preview counts are read-only" in response.text
    assert "Checking API access" in response.text
    assert "data-maintenance-providers" in response.text
    assert 'href="#metadata-maintenance"' in response.text
    assert 'id="metadata-maintenance"' in response.text
    assert "data-maintenance-history" in response.text
    assert 'data-maintenance-latest="genres"' in response.text
    assert 'data-maintenance-latest="posters"' in response.text
    assert "data-update-cancel" in response.text
    assert "Cancel queued maintenance" in response.text
    assert "Normalize genres" in response.text
    assert "Find missing posters" in response.text
    assert "Review workbench" in response.text
    assert 'href="/ui/movies/health/missing"' in response.text
    assert "View missing details" in response.text
    assert "Source imports" in response.text
    assert "Add one movie" in response.text
    assert "Add to Vault" in response.text
    assert "data-source-manual-add" in response.text
    assert "js/source_sync_manual_add.js?v=" in response.text
    assert 'href="#metadata-gaps"' not in response.text
    assert 'href="/ui/review"' not in response.text
    assert ">Review</a" not in response.text
    assert "Flic Recommendation" not in response.text


def test_health_page_get_does_not_fetch_recommendation_provider(
    client: TestClient, monkeypatch
) -> None:
    def fail_provider(*args, **kwargs):
        raise AssertionError("GET health must not call the LLM recommendation provider")

    monkeypatch.setattr(movies_curated, "_fetch_recommendation_text", fail_provider)

    response = client.get("/ui/movies/health")

    assert response.status_code == 200
    assert "Vault Health" in response.text


def test_flags_page_lists_flagged_movies(client: TestClient, admin_headers: dict[str, str]) -> None:
    resp = client.post("/movies/1/flag", json={"reason": "Metadata cleanup"}, headers=admin_headers)
    assert resp.status_code == 200

    page = client.get("/ui/movies/health?view=flags")
    assert page.status_code == 200
    html = page.text
    assert "Flags" in html
    assert "Metadata cleanup" in html
    assert "Repair by title match" in html
    assert "data-flag-match-search" in html
    assert 'value="Blade Runner"' in html


def test_flags_queue_shows_reporter_timing_and_reason_filter(
    client: TestClient,
    db_session,
) -> None:
    profiles = get_profiles(db_session)
    reviewer = next(profile for profile in profiles if profile.name == "User B")
    db_session.add(
        MovieFlag(
            movie_id=1,
            reason="Wrong runtime/year",
            notes="Runtime looks off.",
            reported_by_profile_id=reviewer.id,
        )
    )
    db_session.add(MovieFlag(movie_id=2, reason="Poster/backdrop issue"))
    db_session.commit()

    page = client.get(
        "/ui/movies/health",
        params={"view": "flags", "flag_reason": "Wrong runtime/year"},
    )

    assert page.status_code == 200
    html = page.text
    assert "Wrong runtime/year" in html
    assert "Runtime looks off." in html
    assert "Reported by" in html
    assert "User B" in html
    assert "Opened" in html
    assert "Last updated" in html
    assert "Resolve / Dismiss" in html
    assert 'option value="Wrong runtime/year" selected' in html
    assert "Poster/backdrop issue" in html
    assert "The Matrix" not in html


def test_flags_queue_resolve_action_removes_flag_and_preserves_filter(
    client: TestClient,
    db_session,
) -> None:
    movie = db_session.get(Movie, 1)
    movie.vault_id = "V0001"
    db_session.add(
        MovieFlag(
            movie_id=movie.id,
            reason="Wrong runtime/year",
            notes="Runtime looks off.",
        )
    )
    db_session.commit()

    response = client.post(
        f"/ui/movies/health/review/flags/{movie.id}/resolve",
        params={"flag_reason": "Wrong runtime/year"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "view=flags" in response.headers["location"]
    assert "flag_reason=Wrong%20runtime%2Fyear" in response.headers["location"]
    assert "V0001%20removed%20from%20Flags" in response.headers["location"]
    db_session.expire_all()
    assert db_session.get(MovieFlag, movie.id) is None


def test_reviewer_cannot_resolve_flags_from_review_queue(
    client: TestClient,
    db_session,
    login_profile,
) -> None:
    db_session.add(MovieFlag(movie_id=1, reason="Wrong runtime/year"))
    db_session.commit()
    login_profile(2)

    response = client.post(
        "/ui/movies/health/review/flags/1/resolve",
        headers={"Origin": "http://testserver"},
    )

    assert response.status_code == 403
    db_session.expire_all()
    assert db_session.get(MovieFlag, 1) is not None


def test_review_route_redirects_to_vault_health_workbench(client: TestClient) -> None:
    resp = client.get("/ui/movies/review", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/ui/movies/health?view=vault#review-workbench"


def test_review_queue_shows_detected_issue_and_vault_id(client: TestClient, db_session) -> None:
    movie = db_session.get(Movie, 1)
    movie.title = "Blade Runner (1981)"
    movie.vault_id = "V0001"
    db_session.commit()

    response = client.get("/ui/movies/health")

    assert response.status_code == 200
    assert "Review workbench" in response.text
    assert "Title and year disagree" in response.text
    assert "V0001" in response.text


def test_title_year_authority_updates_year_and_preserves_other_flag_issues(
    db_session,
) -> None:
    first = db_session.get(Movie, 1)
    first.title = "Blade Runner (1981)"
    first.year = 1982
    first.flag = MovieFlag(
        reason="Human review",
        notes="Title and year disagree",
    )
    second = db_session.get(Movie, 2)
    second.title = "The Matrix (2001)"
    second.year = 1999
    second.flag = MovieFlag(
        reason="Human review",
        notes="Title and year disagree; No source IDs",
    )
    db_session.add(
        MovieReviewCheck(
            movie_id=first.id,
            issue_type="title_year_conflict",
            issue_fingerprint=detect_review_issues(first)[0].fingerprint,
            decision="needs_fix",
        )
    )
    db_session.commit()

    result = apply_all_title_year_corrections(db_session, profile_id=1)

    db_session.expire_all()
    assert result.movie_count == 2
    assert result.cleared_flag_count == 1
    assert db_session.get(Movie, 1).year == 1981
    assert db_session.get(Movie, 1).flag is None
    assert db_session.get(Movie, 2).year == 2001
    assert db_session.get(Movie, 2).flag.notes == "No source IDs"
    assert (
        db_session.query(MovieReviewCheck)
        .filter(MovieReviewCheck.movie_id == first.id)
        .one()
        .decision
        == "title_year_applied"
    )


def test_review_checked_removes_movie_from_queue(client: TestClient, db_session) -> None:
    movie = db_session.get(Movie, 1)
    movie.year = None
    movie.vault_id = "V0001"
    db_session.commit()

    response = client.post("/ui/movies/health/review/1/checked", follow_redirects=True)

    assert response.status_code == 200
    assert "V0001 marked as checked." in response.text
    assert "Year is missing" not in response.text


def test_vault_review_actions_preserve_vault_category(client: TestClient, db_session) -> None:
    movie = db_session.get(Movie, 1)
    movie.year = None
    movie.vault_id = "V0001"
    db_session.commit()

    response = client.post(
        "/ui/movies/health/review/1/checked?view=vault",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "view=vault" in response.headers["location"]


def test_review_needs_fix_creates_flag_with_vault_id(client: TestClient, db_session) -> None:
    movie = db_session.get(Movie, 1)
    movie.year = None
    movie.vault_id = "V0001"
    db_session.commit()

    response = client.post(
        "/ui/movies/health/review/1/needs-fix",
        follow_redirects=True,
    )
    flags = client.get("/ui/movies/health?view=flags")

    assert response.status_code == 200
    assert "V0001 added to Flags." in response.text
    assert "V0001" in flags.text
    assert "Human review" in flags.text


def test_bulk_review_needs_fix_moves_all_open_checks_to_flags(
    client: TestClient, db_session
) -> None:
    movies = db_session.query(Movie).order_by(Movie.id).limit(2).all()
    for index, movie in enumerate(movies, start=1):
        movie.year = None
        movie.vault_id = f"V{index:04d}"
    db_session.commit()

    response = client.post(
        "/ui/movies/health/review/vault/needs-fix-all",
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "Moved%202%20Vault%20checks%20to%20Flags" in response.headers["location"]
    assert get_review_queue(db_session)[0] == []
    flags = db_session.query(MovieFlag).order_by(MovieFlag.movie_id).all()
    assert [flag.movie_id for flag in flags] == [movie.id for movie in movies]
    assert all(flag.reason == "Human review" for flag in flags)
    assert all(flag.notes == "Year is missing" for flag in flags)


def test_movie_detail_shows_review_bar(client: TestClient) -> None:
    resp = client.get("/ui/movies/1", params={"review": "1"})
    assert resp.status_code == 200
    html = resp.text
    assert "Review mode" in html
    assert 'href="/ui/movies/2?review=1"' in html


def test_missing_details_page_renders(client: TestClient) -> None:
    resp = client.get("/ui/movies/health/missing")
    assert resp.status_code == 200
    html = resp.text
    assert "Missing runtime" in html
    assert "Missing synopsis" in html
    assert "Missing artwork" in html
    assert 'href="/ui/movies/health"' in html
    assert html.count('aria-current="page"') >= 1


def _smart_checkbox(html):
    return re.search(r'<input id="smart-search"[^>]+>', html)


def test_library_smart_search_unavailable_is_keyword_only(client, monkeypatch):
    monkeypatch.setattr(grid_router, "semantic_search_enabled", lambda db: False)
    monkeypatch.setattr(
        grid_router,
        "semantic_search_movies",
        lambda *args, **kwargs: pytest.fail("provider called"),
    )
    ordinary = client.get("/ui/movies", params={"q": "Matrix"})
    assert ordinary.status_code == 200
    assert "The Matrix" in ordinary.text
    assert _smart_checkbox(ordinary.text) is None
    assert "data-search-mode-status" not in ordinary.text

    explicit = client.get("/ui/movies", params={"q": "Matrix", "semantic": "1"})
    assert explicit.status_code == 200
    assert "The Matrix" in explicit.text
    assert _smart_checkbox(explicit.text) is None
    assert "Smart search is unavailable. Showing keyword results." in explicit.text
    # An unsupported mode is not propagated through view-switch or detail links.
    assert "semantic=1" not in explicit.text

    empty = client.get("/ui/movies", params={"q": "fictional no match", "semantic": "1"})
    assert empty.status_code == 200
    assert "Showing keyword results." in empty.text
    assert "Nothing matched these filters." in empty.text


def test_library_smart_opt_in_does_not_restore_from_cookie_or_prefetch(client, monkeypatch):
    calls = []
    monkeypatch.setattr(grid_router, "semantic_search_enabled", lambda db: True)

    def fake_search(db, **kwargs):
        calls.append(kwargs["query"])
        movie = db.query(Movie).filter(Movie.title == "The Matrix").one()
        return [(movie, 0.1)], 1

    monkeypatch.setattr(grid_router, "semantic_search_movies", fake_search)
    # Even an old cookie carrying semantic=1 does not authorize new provider work.
    client.cookies.set(
        FILTER_COOKIE_NAME,
        dump_filter_cookie({"q": "Matrix", "semantic": 1}),
        domain="testserver",
        path=FILTER_COOKIE_PATH,
    )
    initial = client.get("/ui/movies")
    assert _smart_checkbox(initial.text) is not None
    assert "checked" not in _smart_checkbox(initial.text).group()
    assert "Submitted search text goes to the configured embedding provider" in initial.text
    assert "The Matrix" in initial.text
    assert calls == []

    no_query = client.get("/ui/movies", params={"semantic": "1"})
    assert "checked" in _smart_checkbox(no_query.text).group()
    assert calls == []
    for header, value in (
        ("Purpose", "prefetch"),
        ("Sec-Purpose", "prefetch;prerender"),
        ("X-Moz", "prefetch"),
    ):
        prefetch = client.get("/ui/movies?q=Matrix&semantic=1", headers={header: value})
        assert prefetch.status_code == 204
        assert prefetch.headers["Cache-Control"] == "no-store"
        assert calls == []

    cross_site = client.get(
        "/ui/movies?q=Matrix&semantic=1", headers={"Sec-Fetch-Site": "cross-site"}
    )
    assert cross_site.status_code == 200
    assert (
        "Smart search needs confirmation from this page. Showing keyword results."
        in cross_site.text
    )
    assert "checked" not in _smart_checkbox(cross_site.text).group()
    assert "semantic=1" not in cross_site.text
    assert calls == []

    selected = client.get("/ui/movies?q=Matrix&semantic=1")
    assert selected.status_code == 200
    assert "checked" in _smart_checkbox(selected.text).group()
    assert "Smart matches ranked by relevance." in selected.text
    assert selected.headers["Cache-Control"] == "private, no-store"
    assert calls == ["Matrix"]

    returned = client.get("/ui/movies")
    assert "checked" not in _smart_checkbox(returned.text).group()
    assert "The Matrix" in returned.text
    assert "data-search-mode-status" not in returned.text
    assert calls == ["Matrix"]


@pytest.mark.parametrize(
    "failure",
    [SemanticSearchError("synthetic failure"), SemanticSearchUnavailable("offline"), None],
)
def test_library_smart_search_falls_back_with_accurate_mode_and_count(client, monkeypatch, failure):
    monkeypatch.setattr(grid_router, "semantic_search_enabled", lambda db: True)

    def no_smart_rows(*args, **kwargs):
        if failure is not None:
            raise failure
        return [], 0

    monkeypatch.setattr(grid_router, "semantic_search_movies", no_smart_rows)
    result = client.get(
        "/ui/movies",
        params={"q": "Movie", "semantic": "1", "page": "99", "order_by": "flic"},
    )
    assert result.status_code == 200
    assert "checked" in _smart_checkbox(result.text).group()
    assert "Showing keyword results." in result.text
    assert "synthetic failure" not in result.text
    assert "Smart matches ranked by relevance." not in result.text
    assert "<strong>30</strong> movies" in result.text
    assert result.text.count("data-movie-card") == 30
    assert 'id="order-by" name="order_by"' in result.text
    assert 'id="keyword-order"' not in result.text

    zero = client.get("/ui/movies?q=fictional+no+match&semantic=1&page=99")
    assert zero.status_code == 200
    assert "<strong>0</strong> movies" in zero.text
    assert "Nothing matched these filters." in zero.text
    assert "Showing keyword results." in zero.text


def test_library_smart_empty_filter_pool_does_not_call_provider(client, monkeypatch):
    monkeypatch.setattr(grid_router, "semantic_search_enabled", lambda db: True)
    monkeypatch.setattr(
        grid_router,
        "semantic_search_movies",
        lambda *args, **kwargs: pytest.fail("provider called"),
    )
    result = client.get("/ui/movies?q=Matrix&semantic=1&genres=Nonexistent")
    assert result.status_code == 200
    assert "No Smart matches within these filters. Showing keyword results." in result.text
    assert "Nothing matched these filters." in result.text


def test_library_smart_ranks_zero_keyword_matches_and_preserves_filters_and_pages(
    client, db_session, monkeypatch
):
    genre = Genre(name="Synthetic genre")
    other_genre = Genre(name="Other genre")
    mood = Mood(name="Gritty")
    other_mood = Mood(name="Reflective")
    actor = Person(name="Synthetic actor")
    director = Person(name="Synthetic director")
    wrong_person = Person(name="Other person")
    db_session.add_all([genre, other_genre, mood, other_mood, actor, director, wrong_person])
    db_session.flush()

    def add_movie(index, *, overrides=None, selected_actor=actor, selected_director=director):
        values = {
            "title": f"Synthetic film {index:03d}",
            "year": 2007,
            "runtime": 90,
            "owned_4k": True,
            "imdb_rating": 8.0,
            "rt_score": 90,
            "collection": "Synthetic collection",
            "genres": [genre],
            "moods": [mood],
        }
        values.update(overrides or {})
        movie = Movie(**values)
        db_session.add(movie)
        db_session.flush()
        db_session.add_all(
            [
                Role(movie_id=movie.id, person_id=selected_actor.id, role_type=RoleType.ACTOR),
                Role(
                    movie_id=movie.id, person_id=selected_director.id, role_type=RoleType.DIRECTOR
                ),
            ]
        )
        return movie.id

    allowed_ids = [add_movie(index) for index in range(73)]
    for index, changes in enumerate(
        (
            {"owned_4k": False},
            {"year": 1999},
            {"runtime": 160},
            {"runtime": 110},  # within the manual runtime but outside Under 100 preset
            {"imdb_rating": 5.0},
            {"rt_score": 45},
            {"collection": "Other collection"},
            {"genres": [other_genre]},
            {"moods": [other_mood]},
        ),
        100,
    ):
        add_movie(index, overrides=changes)
    add_movie(110, selected_actor=wrong_person)
    add_movie(111, selected_director=wrong_person)
    db_session.commit()
    calls = []
    monkeypatch.setattr(grid_router, "semantic_search_enabled", lambda db: True)

    def rank_fixture(db, *, query, filtered_query, limit, page, page_size, clamp_page, **kwargs):
        # Real SQLAlchemy filters are exercised; only embedding/ranking is stubbed.
        calls.append((query, page, page_size, clamp_page))
        ranked = filtered_query(db.query(Movie)).order_by(Movie.id.desc()).limit(limit).all()
        assert {movie.id for movie in ranked} == set(allowed_ids)
        if clamp_page:
            page = min(page, max(1, (len(ranked) + page_size - 1) // page_size))
        offset = (page - 1) * page_size
        return [(movie, 0.1) for movie in ranked[offset : offset + page_size]], len(ranked)

    monkeypatch.setattr(grid_router, "semantic_search_movies", rank_fixture)
    params = {
        "q": "stories of lost friends",
        "owned_4k": "1",
        "genres": genre.name,
        "moods": mood.name,
        "year_min": "2000",
        "year_max": "2010",
        "runtime_max": "150",
        "collection": "Synthetic collection",
        "actor_id": actor.id,
        "director_id": director.id,
        "imdb_min": "7.5",
        "rt_min": "85",
        "preset": "under-100",
        "order_by": "title_asc",
    }

    keyword = client.get("/ui/movies", params=params)
    assert "<strong>0</strong> movies" in keyword.text
    assert calls == []

    smart_params = {**params, "semantic": "1"}
    expected_order = list(reversed(allowed_ids))
    first = client.get("/ui/movies", params=smart_params)
    assert first.status_code == 200
    assert "<strong>73</strong> movies" in first.text
    assert "Page 1 of 3" in first.text
    assert "Smart matches ranked by relevance." in first.text
    assert "checked" in _smart_checkbox(first.text).group()
    assert 'id="keyword-order" value="title_asc"' in first.text
    assert 'id="order-by"' not in first.text
    assert "library-toolbar--smart" in first.text
    assert re.search(r'id="pick-button"[^>]+disabled', first.text)
    assert (
        list(map(int, re.findall(r'data-movie-card\s+data-movie-id="(\d+)"', first.text)))
        == expected_order[:36]
    )
    next_href = re.search(
        r'href="([^"]+)"\s+aria-disabled="false"\s+data-disabled="false"\s+data-goto-page="2"',
        first.text,
    )
    assert next_href is not None
    next_url = unescape(next_href.group(1))
    next_query = parse_qs(urlsplit(next_url).query)
    assert next_query["semantic"] == ["1"]
    assert next_query["owned_4k"] == ["1"]
    assert next_query["q"] == [params["q"]]
    assert next_query["collection"] == [params["collection"]]
    assert next_query["actor_id"] == [str(actor.id)]

    second = client.get(next_url)
    assert second.status_code == 200
    assert "Page 2 of 3" in second.text
    assert (
        list(map(int, re.findall(r'data-movie-card\s+data-movie-id="(\d+)"', second.text)))
        == expected_order[36:72]
    )

    last = client.get("/ui/movies", params={**smart_params, "page": "99", "view": "list"})
    assert last.status_code == 200
    assert "Page 3 of 3" in last.text
    assert last.text.count("data-movie-row") == 1
    assert f'data-movie-id="{expected_order[-1]}"' in last.text
    assert 'aria-sort="none"' in last.text
    assert "data-table-sort" not in last.text
    assert len(calls) == 3
    assert all(call[2:] == (36, True) for call in calls)
    assert calls[2][1] == 99

    # Navigating a detail's exact metadata pills is a new keyword browse, not
    # another Smart request. Only Back to Library restores the Smart URL.
    detail = client.get(
        f"/ui/movies/{allowed_ids[0]}",
        params={"return_to": first.request.url.path + "?" + first.request.url.query.decode()},
    )
    assert detail.status_code == 200
    pills = [
        unescape(href)
        for href in re.findall(
            r'<a[^>]*class="[^"]*detail-pill--browse[^"]*"[^>]*href="(/ui/movies\?[^"]+)"',
            detail.text,
        )
        if any(key in href for key in ("actor_id=", "collection="))
    ]
    assert pills
    actor_pill = next(href for href in pills if "actor_id=" in href)
    collection_pill = next(href for href in pills if "collection=" in href)
    for href in (actor_pill, collection_pill):
        assert "semantic=" not in href
        browsed = client.get(href)
        assert browsed.status_code == 200
        assert "checked" not in _smart_checkbox(browsed.text).group()
        assert "Smart matches ranked by relevance." not in browsed.text
    assert len(calls) == 3
