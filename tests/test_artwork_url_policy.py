import httpx
import pytest

from api.models.movie import Movie
from api.routers.ui import manual_add
from api.schemas.movie import MovieLookupCandidate
from api.services import movie_lookup, poster_cache
from api.utils.artwork_urls import (
    approved_artwork_url,
    provider_artwork_url,
    restrict_artwork_images,
)

ALLOWED = "img-src 'self' data: https://image.tmdb.org https://media.themoviedb.org https://m.media-amazon.com;"
BASELINE = "img-src 'self' data: https:;"
POSTER = "https://m.media-amazon.com/images/M/Movie@._V1_SX300.jpg"
BACKDROP = "https://image.tmdb.org/t/p/w780/movie.jpg"
INVALID = [
    "http://image.tmdb.org/t/p/w500/movie.jpg",
    "https://example.invalid/movie.jpg",
    "https://image.tmdb.org.example.invalid/t/p/w500/movie.jpg",
    "https://user:fake@m.media-amazon.com/images/M/movie.jpg",
    "https://m.media-amazon.com:444/images/M/movie.jpg",
    "https://image.tmdb.org:9999/t/p/w500/movie.jpg",
    "https://image.tmdb.org/t/p/w500/movie.jpg#fragment",
    "https://image.tmdb.org/t/p/w500/a%2fmovie.jpg",
    "https://image.tmdb.org/t/p/w500/a%252fmovie.jpg",
    "https://image.tmdb.org/t/p/w500/a\\movie.jpg",
    "https://image.tmdb.org/t/p/w500/a\nmovie.jpg",
    "https://image.tmdb.org/t/p/w500/movie.svg",
    "https://image.tmdb.org/not-an-image.jpg",
    "/ui/posters/1/w342",
    "data:image/png;base64,example",
]


@pytest.mark.parametrize("url", INVALID)
def test_unsupported_artwork_rejected_on_write_and_hidden_in_candidates(url):
    with pytest.raises(ValueError, match="Artwork"):
        approved_artwork_url(url)
    assert provider_artwork_url(url) is None
    assert (
        MovieLookupCandidate(title="Synthetic", poster_url=url, backdrop_url=url).poster_url is None
    )
    assert (
        MovieLookupCandidate(title="Synthetic", poster_url=url, backdrop_url=url).backdrop_url
        is None
    )
    assert not poster_cache.is_cacheable_poster_source(url)


def test_provider_sources_are_canonicalized_with_cache_sizes():
    assert (
        approved_artwork_url(" https://media.themoviedb.org/t/p/original/movie.jpg ")
        == "https://image.tmdb.org/t/p/original/movie.jpg"
    )
    assert (
        poster_cache.poster_source_url(BACKDROP, "w185")
        == "https://image.tmdb.org/t/p/w185/movie.jpg"
    )
    assert poster_cache.poster_source_url(POSTER, "w342") == POSTER
    assert approved_artwork_url(POSTER.replace(".jpg", ".webp")) == POSTER.replace(".jpg", ".webp")


@pytest.mark.parametrize(
    "method,path,payload",
    [
        (
            "POST",
            "/movies/",
            {"title": "Synthetic Bad Artwork", "poster_url": "https://example.invalid/track.png"},
        ),
        ("PATCH", "/movies/1", {"backdrop_url": "https://example.invalid/track.png"}),
        (
            "POST",
            "/ui/movies/manual-add",
            {"title": "Synthetic Bad Artwork", "metadata": {"poster_url": "/ui/posters/1/w342"}},
        ),
    ],
)
def test_unsupported_artwork_http_writes_do_not_persist(
    client, db_session, admin_headers, method, path, payload
):
    before_count = db_session.query(Movie).count()
    before = db_session.get(Movie, 1).backdrop_url
    response = client.request(method, path, json=payload, headers=admin_headers)
    assert response.status_code == 422
    assert "supported HTTPS provider image" in response.json()["message"]
    db_session.expire_all()
    assert db_session.query(Movie).count() == before_count
    assert db_session.get(Movie, 1).backdrop_url == before


def test_legacy_art_is_readable_but_not_rendered_and_unrelated_edit_works(
    client, db_session, admin_headers
):
    movie = db_session.get(Movie, 1)
    movie.poster_url = "https://example.invalid/old.jpg"
    movie.backdrop_url = "https://example.invalid/track.png"
    db_session.commit()
    detail = client.get("/ui/movies/1")
    assert detail.status_code == 200
    assert "https://example.invalid/" not in detail.text
    assert "data-poster-fallback" in detail.text
    assert ALLOWED in detail.headers["content-security-policy"]
    raw = client.get("/movies/1/detail")
    assert raw.json()["backdrop_url"] == movie.backdrop_url
    edit = client.patch("/movies/1", json={"runtime": 99}, headers=admin_headers)
    assert edit.status_code == 200
    assert edit.json()["poster_url"] == movie.poster_url
    assert edit.json()["backdrop_url"] == movie.backdrop_url
    assert client.get("/ui/posters/1/w342").status_code == 404


def test_approved_backdrop_is_rendered_and_provider_cached_poster_links_remain_local(
    client, db_session
):
    movie = db_session.get(Movie, 1)
    movie.poster_url = POSTER
    movie.backdrop_url = BACKDROP
    db_session.commit()
    response = client.get("/ui/movies/1")
    assert response.status_code == 200
    assert f'src="{BACKDROP}"' in response.text
    assert 'src="/ui/posters/1/w342"' in response.text
    assert ALLOWED in response.headers["content-security-policy"]
    assert BASELINE not in response.headers["content-security-policy"]


@pytest.mark.parametrize(
    "path",
    [
        "/ui/movies",
        "/ui/movies/health",
        "/ui/movies/1",
        "/ui/discover",
        "/ui/watchlist",
        "/ui/match",
        "/ui/first-import",
    ],
)
def test_movie_html_only_uses_provider_image_csp(client, path):
    response = client.get(path, follow_redirects=False)
    assert response.status_code == 200, path
    assert ALLOWED in response.headers["content-security-policy"]
    assert BASELINE not in response.headers["content-security-policy"]


@pytest.mark.parametrize("path", ["/health", "/docs", "/redoc", "/login", "/movies/"])
def test_non_movie_html_and_api_retain_prior_policy(client, path):
    response = client.get(path, follow_redirects=False)
    assert BASELINE in response.headers["content-security-policy"]
    assert ALLOWED not in response.headers["content-security-policy"]


def test_route_matching_is_exact_and_only_for_html():
    for path in ("/ui/moviesx", "/ui/discovery", "/ui/watchlist-extra", "/login"):
        assert not restrict_artwork_images(path, "text/html")
    assert not restrict_artwork_images("/ui/movies", "application/json")
    assert not restrict_artwork_images("/ui/movies", "")


def test_provider_preview_and_add_drop_unsupported_art_without_losing_metadata(
    client, admin_headers, monkeypatch
):
    fake = {
        "title": "Synthetic Provider",
        "runtime": 92,
        "imdb_id": "tt9999998",
        "poster_url": "https://example.invalid/track.jpg",
        "backdrop_url": BACKDROP,
    }
    monkeypatch.setattr(manual_add, "lookup_movie", lambda *_args: fake)
    monkeypatch.setattr(manual_add, "append_movie_to_cleaned_csv", lambda *_args: False)
    monkeypatch.setattr(manual_add, "append_movie_to_enriched_csv", lambda *_args: False)
    preview = client.post(
        "/ui/movies/manual-add/preview", json={"title": "Synthetic Provider"}, headers=admin_headers
    )
    assert preview.status_code == 200
    assert preview.json()["poster_url"] is None
    assert preview.json()["backdrop_url"] == BACKDROP
    result = client.post(
        "/ui/movies/manual-add", json={"title": "Synthetic Provider"}, headers=admin_headers
    )
    assert result.status_code == 201
    assert result.json()["runtime"] == 92
    assert result.json()["poster_url"] is None
    assert result.json()["backdrop_url"] == BACKDROP


def test_bad_omdb_poster_does_not_replace_supported_tmdb_art():
    candidate = {"poster_url": BACKDROP}
    movie_lookup._enrich_with_omdb(
        candidate, {"Poster": "https://example.invalid/track.jpg", "Plot": "Synthetic plot"}
    )
    assert candidate["poster_url"] == BACKDROP
    assert candidate["overview"] == "Synthetic plot"
    movie_lookup._enrich_with_omdb(candidate, {"Poster": POSTER})
    assert candidate["poster_url"] == POSTER


def test_cached_artwork_rejects_redirect_even_if_client_configured_to_follow(tmp_path):
    requested = []

    def mock_http(request):
        requested.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://example.invalid/track.jpg"})

    with httpx.Client(transport=httpx.MockTransport(mock_http), follow_redirects=True) as client:
        with pytest.raises(httpx.HTTPStatusError):
            poster_cache.download_poster(POSTER, tmp_path, "synthetic", client=client)
        with pytest.raises(ValueError):
            poster_cache.download_poster(
                "https://example.invalid/track.jpg", tmp_path, "synthetic", client=client
            )
    assert requested == [POSTER]
    assert not list(tmp_path.iterdir())


def test_maintenance_proposals_use_the_same_provider_policy():
    from scripts.backfill_backdrops import build_backdrop_url
    from scripts.backfill_posters import build_image_url, valid_tmdb_poster_url
    from scripts.backfill_clear_external_matches import poster_from_omdb, poster_from_tmdb

    assert build_backdrop_url("/movie.jpg") == BACKDROP
    assert build_backdrop_url("/../track.jpg") is None
    assert build_image_url("/movie.jpg", "w342") == "https://image.tmdb.org/t/p/w342/movie.jpg"
    assert build_image_url("/movie.svg", "w342") is None
    assert valid_tmdb_poster_url(POSTER) is None
    assert poster_from_omdb({"Poster": POSTER}) == POSTER
    assert poster_from_omdb({"Poster": "https://example.invalid/track.jpg"}) is None
    assert (
        poster_from_tmdb({"poster_path": "/movie.jpg"})
        == "https://image.tmdb.org/t/p/w500/movie.jpg"
    )
    assert poster_from_tmdb({"poster_path": "/../track.jpg"}) is None
