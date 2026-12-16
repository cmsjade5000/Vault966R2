from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from random import Random
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session, selectinload

from api.db import get_db
from api.models.movie import Genre, Movie, movie_genres
from api.models.profile import MoviePreference
from api.routers.ui.ask_flic import allowed as ask_flic_allowed
from api.services.double_feature import DEFAULT_DOUBLE_FEATURE_RUNTIME, pick_double_feature
from api.services.flic_ordering import fetch_movies_in_rank_order, rank_movie_ids_by_flic
from api.services.profiles import (
    ensure_profile_cookie,
    get_active_profile_id,
    get_preferences_for_movies,
    get_profiles,
)
from api.services.ui.grid import attach_genre_display, attach_poster_themes
from api.services.ui.templates import TEMPLATES
from api.services.trusted_movies import get_untrusted_movie_ids, trusted_movie_query
from core.picker import PickerFilters

router = APIRouter()

DISCOVER_TIME_ZONE = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class RailDefinition:
    key: str
    title: str
    description: str


RAIL_DEFINITIONS = (
    RailDefinition(
        "recently-added",
        "Recently Added",
        "The newest trusted Vault entries.",
    ),
    RailDefinition(
        "under-100",
        "Under 100 Minutes",
        "Shorter picks that still feel like a full movie night.",
    ),
    RailDefinition(
        "highly-rated",
        "Highly Rated",
        "Strong audience or critic scores with meaningful support.",
    ),
    RailDefinition(
        "hidden-gems",
        "Hidden Gems",
        "Well-liked titles outside the most heavily voted mainstream.",
    ),
    RailDefinition(
        "before-2000",
        "Before 2000",
        "Trusted favorites from the earlier shelves.",
    ),
    RailDefinition(
        "edition-cuts",
        "Edition Cuts",
        "Unrated, extended, director's cuts, and other named editions.",
    ),
)


def _with_poster(query):
    return query.filter(
        Movie.poster_url.isnot(None),
        Movie.poster_url != "",
        Movie.poster_url != "N/A",
    )


def _discover_day() -> date:
    return datetime.now(DISCOVER_TIME_ZONE).date()


def _stable_daily_rank(day: date, scope: str, stable_id: str) -> str:
    value = f"discover:v2|{day.isoformat()}|{scope}|{stable_id}"
    return sha256(value.encode("utf-8")).hexdigest()


def _stable_movie_id(movie: Movie) -> str:
    return movie.vault_id or f"movie-{movie.id}"


def _ordered_rail_definitions(day: date) -> list[RailDefinition]:
    return sorted(
        RAIL_DEFINITIONS,
        key=lambda rail: _stable_daily_rank(day, "rail-order", rail.key),
    )


def _rail_candidates(db: Session, key: str) -> list[Movie]:
    query = _with_poster(trusted_movie_query(db)).options(selectinload(Movie.genres))
    if key == "recently-added":
        return query.order_by(Movie.id.desc()).limit(80).all()
    if key == "under-100":
        query = query.filter(Movie.runtime.isnot(None), Movie.runtime <= 100)
    elif key == "highly-rated":
        query = query.filter(
            or_(
                (Movie.imdb_rating >= 7.5) & (Movie.imdb_votes >= 10_000),
                Movie.rt_score >= 85,
            )
        )
    elif key == "hidden-gems":
        query = query.filter(
            Movie.imdb_rating >= 6.8,
            Movie.imdb_votes.isnot(None),
            Movie.imdb_votes < 100_000,
        )
    elif key == "before-2000":
        query = query.filter(Movie.year.isnot(None), Movie.year < 2000)
    elif key == "edition-cuts":
        markers = (
            "%(Unrated)%",
            "%(Extended%",
            "%Director's Cut%",
            "%Special Edition%",
            "%Anniversary Edition%",
            "%Final Cut%",
        )
        query = query.filter(or_(*(Movie.title.ilike(marker) for marker in markers)))
    return query.all()


def _build_discover_rails(
    db: Session,
    *,
    used_ids: set[int],
    limit: int = 5,
    day: Optional[date] = None,
) -> list[dict[str, object]]:
    day = day or _discover_day()
    rails: list[dict[str, object]] = []
    for definition in _ordered_rail_definitions(day):
        candidates = sorted(
            _rail_candidates(db, definition.key),
            key=lambda movie: _stable_daily_rank(
                day,
                definition.key,
                _stable_movie_id(movie),
            ),
        )
        fresh = [movie for movie in candidates if movie.id is not None and movie.id not in used_ids]
        selected = fresh[:limit]
        if len(selected) < limit:
            selected_ids = {movie.id for movie in selected}
            selected.extend(
                movie
                for movie in candidates
                if movie.id is not None
                and movie.id not in used_ids
                and movie.id not in selected_ids
            )
            selected = selected[:limit]
        used_ids.update(movie.id for movie in selected if movie.id is not None)
        rails.append(
            {
                "key": definition.key,
                "title": definition.title,
                "description": definition.description,
                "movies": selected,
                "href": f"/ui/movies?preset={definition.key}&view=grid&page=1",
            }
        )
    return rails


def _top_imdb(
    db: Session,
    *,
    limit: int,
    exclude_ids: Optional[set[int]] = None,
) -> list[Movie]:
    query = (
        db.query(Movie)
        .options(selectinload(Movie.genres))
        .filter(Movie.imdb_rating.isnot(None))
        .order_by(
            Movie.imdb_rating.desc(),
            Movie.imdb_votes.desc().nullslast(),
            Movie.title.asc(),
        )
    )
    if exclude_ids:
        query = query.filter(~Movie.id.in_(exclude_ids))
    return query.limit(limit).all()


def _top_rt(
    db: Session,
    *,
    limit: int,
    exclude_ids: Optional[set[int]] = None,
) -> list[Movie]:
    query = (
        db.query(Movie)
        .options(selectinload(Movie.genres))
        .filter(Movie.rt_score.isnot(None))
        .order_by(
            Movie.rt_score.desc(),
            Movie.imdb_votes.desc().nullslast(),
            Movie.title.asc(),
        )
    )
    if exclude_ids:
        query = query.filter(~Movie.id.in_(exclude_ids))
    return query.limit(limit).all()


def _top_genre_names(db: Session, *, limit: int) -> list[str]:
    excluded_ids = get_untrusted_movie_ids(db)
    rows = (
        db.query(Genre.name, func.count().label("count"))
        .join(movie_genres, Genre.id == movie_genres.c.genre_id)
        .join(Movie, Movie.id == movie_genres.c.movie_id)
        .filter(~Movie.id.in_(excluded_ids) if excluded_ids else True)
        .group_by(Genre.name)
        .order_by(func.count().desc())
        .limit(limit)
        .all()
    )
    return [row[0] for row in rows if row[0]]


def _movie_genres(movie: Movie) -> list[str]:
    return [genre.name for genre in getattr(movie, "genres", []) if genre.name]


def _movie_moods(movie: Movie) -> list[str]:
    return [mood.name for mood in getattr(movie, "moods", []) if mood.name]


def _reason_tags_for_movie(
    movie: Movie,
    *,
    forced_tags: Optional[list[str]] = None,
    include_rating: bool = False,
) -> list[str]:
    tags: list[str] = []
    for tag in forced_tags or []:
        clean = tag.strip()
        if clean and clean not in tags:
            tags.append(clean)

    if include_rating:
        imdb_rating = movie.imdb_rating
        rt_score = movie.rt_score
        if imdb_rating is not None:
            tags.append(f"IMDb {imdb_rating:.1f}")
        elif rt_score is not None:
            tags.append(f"RT {rt_score}%")

    if len(tags) < 2:
        genres = _movie_genres(movie)
        if genres:
            tags.append(genres[0])

    return tags[:2]


def _watch_tonight_reason(movie: Movie, *, prefix: str = "Tonight") -> list[str]:
    tags: list[str] = []
    if movie.runtime:
        if movie.runtime <= 100:
            tags.append("Short runtime")
        elif movie.runtime <= 125:
            tags.append("One-night runtime")
    moods = _movie_moods(movie)
    if moods:
        tags.append(moods[0])
    if len(tags) < 2 and movie.imdb_rating is not None:
        tags.append(f"IMDb {movie.imdb_rating:.1f}")
    if len(tags) < 2:
        genres = _movie_genres(movie)
        if genres:
            tags.append(genres[0])
    if not tags:
        tags.append(f"{prefix} pick")
    return tags[:2]


def _build_flic_shortlist(
    db: Session,
    *,
    used_ids: set[int],
    limit: int = 6,
    rotation_seed: Optional[int] = None,
) -> list[Movie]:
    filters = PickerFilters.from_values(runtime_max=125, year_min=1990).to_payload()
    base_query = trusted_movie_query(db).filter(
        or_(Movie.runtime.is_(None), Movie.runtime <= 150),
        or_(Movie.imdb_rating.isnot(None), Movie.rt_score.isnot(None)),
    )
    if used_ids:
        base_query = base_query.filter(~Movie.id.in_(used_ids))

    ranked = rank_movie_ids_by_flic(db, base_query=base_query, filters=filters)
    window_size = max(limit * 12, limit)
    ranked_window = ranked[:window_size]
    if rotation_seed is not None:
        cutoff_score = ranked[min(window_size, len(ranked)) - 1][0] if ranked else None
        eligible_band = [
            item for item in ranked if cutoff_score is not None and item[0] >= cutoff_score
        ]
        ordered_band = sorted(
            eligible_band,
            key=lambda item: _stable_daily_rank(
                _discover_day(),
                "weeknight-shortlist",
                str(item[1]),
            ),
        )
        offset = rotation_seed % len(ordered_band) if ordered_band else 0
        ordered_band = ordered_band[offset:] + ordered_band[:offset]
        ranked_window = ordered_band[:window_size]
    ranked_ids = [movie_id for _score, movie_id in ranked_window]
    score_by_id = {movie_id: score for score, movie_id in ranked}
    candidates = fetch_movies_in_rank_order(
        db,
        ranked_ids=ranked_ids,
        options=[selectinload(Movie.genres), selectinload(Movie.moods)],
    )

    selected: list[Movie] = []
    for movie in candidates:
        if movie.id is None or movie.id in used_ids:
            continue
        setattr(movie, "flic_score", score_by_id.get(movie.id, float("-inf")))
        setattr(movie, "reason_labels", _watch_tonight_reason(movie))
        selected.append(movie)
        if len(selected) >= limit:
            break

    if len(selected) < limit:
        selected_ids = {movie.id for movie in selected if movie.id is not None}
        fallback_query = trusted_movie_query(db).options(
            selectinload(Movie.genres),
            selectinload(Movie.moods),
        )
        excluded = set(used_ids) | selected_ids
        if excluded:
            fallback_query = fallback_query.filter(~Movie.id.in_(excluded))
        fallback_limit = max((limit - len(selected)) * 6, limit - len(selected))
        fallback_movies = (
            fallback_query.order_by(
                Movie.imdb_rating.desc().nullslast(),
                Movie.rt_score.desc().nullslast(),
                Movie.title.asc(),
            )
            .limit(fallback_limit)
            .all()
        )
        if rotation_seed is not None and fallback_movies:
            fallback_movies = sorted(
                fallback_movies,
                key=lambda movie: _stable_daily_rank(
                    _discover_day(),
                    "weeknight-fallback",
                    _stable_movie_id(movie),
                ),
            )
            offset = rotation_seed % len(fallback_movies)
            fallback_movies = fallback_movies[offset:] + fallback_movies[:offset]
        fallback_movies = fallback_movies[: limit - len(selected)]
        for movie in fallback_movies:
            setattr(movie, "reason_labels", _watch_tonight_reason(movie))
        selected.extend(fallback_movies)

    used_ids.update(movie.id for movie in selected if movie.id is not None)
    return selected


def _build_tonight_shortlist(
    db: Session,
    *,
    used_ids: set[int],
    limit: int = 7,
    day: Optional[date] = None,
    rotation: int = 0,
) -> list[Movie]:
    """Build a small daily shortlist without ranking the full collection.

    Discover is an entry surface, so its first response should not pay the cost
    of the full Picker or double-feature pipelines. Start with a bounded pool of
    strong, poster-backed candidates and rotate that pool deterministically.
    """

    day = day or _discover_day()
    candidates = (
        _with_poster(trusted_movie_query(db))
        .options(selectinload(Movie.genres), selectinload(Movie.moods))
        .filter(or_(Movie.runtime.is_(None), Movie.runtime <= 150))
        .filter(or_(Movie.imdb_rating.isnot(None), Movie.rt_score.isnot(None)))
        .order_by(
            Movie.imdb_rating.desc().nullslast(),
            Movie.rt_score.desc().nullslast(),
            Movie.imdb_votes.desc().nullslast(),
            Movie.title.asc(),
        )
        .limit(64)
        .all()
    )
    candidates.sort(
        key=lambda movie: _stable_daily_rank(day, "tonight-shortlist", _stable_movie_id(movie))
    )

    eligible = [movie for movie in candidates if movie.id is not None and movie.id not in used_ids]
    if eligible:
        offset = rotation % len(eligible)
        eligible = eligible[offset:] + eligible[:offset]
    selected = eligible[:limit]
    for movie in selected:
        setattr(movie, "reason_labels", _watch_tonight_reason(movie))
    used_ids.update(movie.id for movie in selected if movie.id is not None)
    return selected


def _collect_movies(*groups: object) -> list[Movie]:
    movies: dict[int, Movie] = {}

    def add(movie: object) -> None:
        if isinstance(movie, Movie) and movie.id is not None:
            movies[movie.id] = movie

    for group in groups:
        if isinstance(group, Movie):
            add(group)
        elif isinstance(group, dict):
            for value in group.values():
                add(value)
        elif isinstance(group, Iterable):
            for item in group:
                if isinstance(item, dict):
                    for value in item.values():
                        add(value)
                elif hasattr(item, "primary") and hasattr(item, "secondary"):
                    add(getattr(item, "primary"))
                    add(getattr(item, "secondary"))
                else:
                    add(item)
    return list(movies.values())


def _pairing_reason_tags(primary: Movie, secondary: Movie, theme_label: Optional[str]) -> list[str]:
    tags: list[str] = []
    if theme_label:
        tags.append(theme_label)

    primary_genres = _movie_genres(primary)
    secondary_genres = _movie_genres(secondary)
    secondary_set = {label.lower() for label in secondary_genres}
    shared_genres = [label for label in primary_genres if label.lower() in secondary_set]
    if shared_genres and len(tags) < 2:
        tags.append(f"Shared {shared_genres[0]}")

    if len(tags) < 2:
        primary_rating = primary.imdb_rating or 0
        secondary_rating = secondary.imdb_rating or 0
        if primary_rating >= 7.8 and secondary_rating >= 7.8:
            tags.append("High rated")

    return tags[:2]


def _pick_selected_for_you(
    db: Session,
    profile_id: int,
    *,
    limit: int = 6,
    exclude_ids: Optional[set[int]] = None,
) -> tuple[list[Movie], list[str]]:
    if not profile_id:
        return [], []

    liked_movies = (
        db.query(Movie)
        .join(MoviePreference, MoviePreference.movie_id == Movie.id)
        .options(selectinload(Movie.genres))
        .filter(MoviePreference.profile_id == profile_id)
        .filter(MoviePreference.liked.is_(True))
        .order_by(desc(MoviePreference.updated_at), Movie.title.asc())
        .limit(24)
        .all()
    )
    if not liked_movies:
        return [], []

    preference_rows = (
        db.query(MoviePreference)
        .filter(MoviePreference.profile_id == profile_id)
        .filter(
            or_(
                MoviePreference.liked.is_(True),
                MoviePreference.watchlist.is_(True),
            )
        )
        .all()
    )
    preferred_ids = {preference.movie_id for preference in preference_rows}
    excluded = set(exclude_ids or set()) | preferred_ids

    genre_counts: dict[str, int] = {}
    for movie in liked_movies:
        for genre in getattr(movie, "genres", []) or []:
            name = getattr(genre, "name", None)
            if name:
                genre_counts[name] = genre_counts.get(name, 0) + 1

    top_genres = [
        name
        for name, _count in sorted(
            genre_counts.items(), key=lambda item: (-item[1], item[0].lower())
        )
    ][:3]
    if not top_genres:
        return [], []

    candidates = (
        _with_poster(trusted_movie_query(db))
        .options(selectinload(Movie.genres))
        .filter(Movie.genres.any(Genre.name.in_(top_genres)))
        .filter(or_(Movie.imdb_rating.isnot(None), Movie.rt_score.isnot(None)))
        .filter(~Movie.id.in_(excluded))
        .order_by(
            Movie.imdb_rating.desc().nullslast(),
            Movie.rt_score.desc().nullslast(),
            Movie.imdb_votes.desc().nullslast(),
            Movie.title.asc(),
        )
        .limit(limit * 4)
        .all()
    )

    selected: list[Movie] = []
    used_genres: set[str] = set()
    for movie in candidates:
        if movie.id is None or movie.id in excluded:
            continue
        genre_labels = _movie_genres(movie)
        primary = genre_labels[0].lower() if genre_labels else ""
        if primary and primary in used_genres:
            continue
        selected.append(movie)
        if primary:
            used_genres.add(primary)
        if len(selected) >= limit:
            break

    if len(selected) < limit:
        selected_ids = {movie.id for movie in selected if movie.id is not None}
        for movie in candidates:
            if movie.id is None or movie.id in excluded or movie.id in selected_ids:
                continue
            selected.append(movie)
            if len(selected) >= limit:
                break

    return selected, top_genres


def _personalized_reason(movie: Movie, preferred_genres: list[str]) -> str:
    movie_genres = {genre.lower(): genre for genre in _movie_genres(movie)}
    for genre in preferred_genres:
        if genre.lower() in movie_genres:
            return f"Because you like {movie_genres[genre.lower()]}"
    if movie.imdb_rating is not None:
        return f"IMDb {movie.imdb_rating:.1f} match"
    if movie.rt_score is not None:
        return f"RT {movie.rt_score}% match"
    return "Matches your recent likes"


def _pick_genre_spotlights(
    db: Session,
    genre_names: Iterable[str],
    used_ids: set[int],
    *,
    seed: Optional[int] = None,
    pool_size: int = 6,
) -> list[dict[str, object]]:
    spotlights: list[dict[str, object]] = []
    base_rng = Random(seed) if seed is not None else None
    for genre_name in genre_names:
        genre_rng = Random((seed or 0) + len(spotlights)) if base_rng else None
        query = (
            _with_poster(trusted_movie_query(db))
            .options(selectinload(Movie.genres))
            .filter(Movie.genres.any(Genre.name == genre_name))
            .filter(or_(Movie.imdb_rating.isnot(None), Movie.rt_score.isnot(None)))
        )
        if used_ids:
            query = query.filter(~Movie.id.in_(used_ids))
        candidates = (
            query.order_by(
                Movie.imdb_rating.desc().nullslast(),
                Movie.rt_score.desc().nullslast(),
                Movie.imdb_votes.desc().nullslast(),
                Movie.title.asc(),
            )
            .limit(pool_size)
            .all()
        )
        if not candidates:
            continue
        movie = candidates[0] if not genre_rng else genre_rng.choice(candidates)
        if not movie or movie.id is None:
            continue
        used_ids.add(movie.id)
        spotlights.append({"genre": genre_name, "movie": movie})
    return spotlights


def _pick_pairings(
    db: Session,
    genre_names: list[str],
    used_ids: set[int],
    *,
    limit: int = 3,
    seed: Optional[int] = None,
) -> list[object]:
    pairings: list[object] = []
    seen_pairs: set[tuple[int, int]] = set()
    if seed is None:
        seeds = [7, 19, 31, 47]
    else:
        rng = Random(seed)
        seeds = [rng.randint(1, 1000000) for _ in range(limit + 2)]

    def register(selection) -> None:
        primary_id = getattr(selection.primary, "id", None)
        secondary_id = getattr(selection.secondary, "id", None)
        if primary_id is None or secondary_id is None:
            return
        key = tuple(sorted((primary_id, secondary_id)))
        if key in seen_pairs:
            return
        seen_pairs.add(key)
        used_ids.update({primary_id, secondary_id})
        pairings.append(selection)

    for idx, genre_name in enumerate(genre_names[: limit + 1]):
        selection = pick_double_feature(
            db,
            runtime_cap=DEFAULT_DOUBLE_FEATURE_RUNTIME,
            genre=genre_name,
            seed=seeds[idx % len(seeds)],
            require_poster=False,
        )
        if selection:
            register(selection)
        if len(pairings) >= limit:
            break

    if len(pairings) < limit:
        selection = pick_double_feature(
            db,
            runtime_cap=DEFAULT_DOUBLE_FEATURE_RUNTIME,
            seed=seeds[-1],
            require_poster=False,
        )
        if selection:
            register(selection)

    return pairings


def _discover_movie_payload(movie: Movie, reasons: list[str]) -> dict:
    return {
        "id": movie.id,
        "title": movie.title,
        "year": movie.year,
        "poster_url": movie.poster_url,
        "poster_theme": getattr(movie, "poster_theme", None),
        "liked": getattr(movie, "liked", False),
        "watchlist": getattr(movie, "watchlist", False),
        "reasons": reasons,
    }


@router.get("/api/discover/refresh")
def discover_refresh(
    request: Request,
    db: Session = Depends(get_db),
    seed: Optional[int] = Query(default=None, ge=1, le=2_000_000_000),
    pairings_limit: int = Query(default=2, ge=1, le=4),
    genre_limit: int = Query(default=6, ge=3, le=12),
) -> dict:
    # Compatibility JSON endpoint retained for generated clients and external
    # callers that refresh Discover without loading the server-rendered page.
    top_genres = _top_genre_names(db, limit=genre_limit)

    used_ids: set[int] = set()
    pairings = _pick_pairings(
        db,
        top_genres,
        used_ids,
        limit=pairings_limit,
        seed=seed,
    )
    genre_spotlights = _pick_genre_spotlights(
        db,
        top_genres,
        used_ids,
        seed=seed,
    )

    pairing_reasons: dict[str, list[str]] = {}
    discover_reasons: dict[int, list[str]] = {}
    for pairing in pairings:
        primary_id = getattr(pairing.primary, "id", None)
        secondary_id = getattr(pairing.secondary, "id", None)
        if primary_id is None or secondary_id is None:
            continue
        key = f"{primary_id}-{secondary_id}"
        pairing_reasons[key] = _pairing_reason_tags(
            pairing.primary, pairing.secondary, pairing.theme_label
        )
        discover_reasons[primary_id] = _reason_tags_for_movie(pairing.primary, include_rating=True)
        discover_reasons[secondary_id] = _reason_tags_for_movie(
            pairing.secondary, include_rating=True
        )

    for item in genre_spotlights:
        movie = item.get("movie")
        genre = item.get("genre")
        if isinstance(movie, Movie) and movie.id is not None and isinstance(genre, str):
            discover_reasons[movie.id] = _reason_tags_for_movie(
                movie, forced_tags=[genre], include_rating=True
            )

    all_movies: dict[int, Movie] = {}
    for item in genre_spotlights:
        movie = item.get("movie")
        if isinstance(movie, Movie) and movie.id is not None:
            all_movies[movie.id] = movie
    for pairing in pairings:
        for movie in (pairing.primary, pairing.secondary):
            if movie.id is not None:
                all_movies[movie.id] = movie

    attach_poster_themes(all_movies.values())

    active_profile_id = get_active_profile_id(request, db)
    preferences = get_preferences_for_movies(db, active_profile_id, all_movies.keys())
    for movie in all_movies.values():
        pref = preferences.get(movie.id or 0, {})
        setattr(movie, "liked", pref.get("liked", False))
        setattr(movie, "watchlist", pref.get("watchlist", False))

    pairing_payloads = []
    for pairing in pairings:
        primary = pairing.primary
        secondary = pairing.secondary
        if primary.id is None or secondary.id is None:
            continue
        key = f"{primary.id}-{secondary.id}"
        pairing_payloads.append(
            {
                "primary": _discover_movie_payload(primary, discover_reasons.get(primary.id, [])),
                "secondary": _discover_movie_payload(
                    secondary, discover_reasons.get(secondary.id, [])
                ),
                "theme_label": pairing.theme_label,
                "total_runtime": pairing.total_runtime,
                "pairing_reasons": pairing_reasons.get(key, []),
            }
        )

    genre_payloads = []
    for item in genre_spotlights:
        movie = item.get("movie")
        genre = item.get("genre")
        if isinstance(movie, Movie) and movie.id is not None and isinstance(genre, str):
            genre_payloads.append(
                {
                    "genre": genre,
                    "movie": _discover_movie_payload(movie, discover_reasons.get(movie.id, [])),
                }
            )

    return {
        "pairings": pairing_payloads,
        "genre_spotlights": genre_payloads,
    }


@router.get("/ui/discover", response_class=HTMLResponse, include_in_schema=False)
def discover(
    request: Request,
    db: Session = Depends(get_db),
    rotation: int = Query(default=0, ge=0, le=2_000_000_000),
):
    if request.query_params.get("classic") != "1" and ask_flic_allowed(request, db):
        return TEMPLATES.TemplateResponse(
            request,
            "ask_flic.html",
            {"profiles": get_profiles(db), "active_profile_id": get_active_profile_id(request, db)},
            headers={"Cache-Control": "private, no-store"},
        )
    day = _discover_day()
    active_profile_id = get_active_profile_id(request, db)
    profiles = get_profiles(db)
    used_ids: set[int] = set()

    shortlist = _build_tonight_shortlist(db, used_ids=used_ids, limit=7, day=day, rotation=rotation)
    spotlight_lead = shortlist[0] if shortlist else None
    tonight_shortlist = shortlist[1:]

    selected_for_you, selected_for_you_genres = _pick_selected_for_you(
        db,
        active_profile_id,
        limit=6,
        exclude_ids=used_ids,
    )
    used_ids.update(movie.id for movie in selected_for_you if movie.id is not None)
    for movie in selected_for_you:
        setattr(movie, "reason_labels", [_personalized_reason(movie, selected_for_you_genres)])

    all_movies = _collect_movies(shortlist, selected_for_you)
    attach_poster_themes(all_movies)
    attach_genre_display(all_movies)
    preferences = get_preferences_for_movies(
        db,
        active_profile_id,
        {movie.id for movie in all_movies if movie.id is not None},
    )
    for movie in all_movies:
        pref = preferences.get(movie.id or 0, {})
        setattr(movie, "liked", pref.get("liked", False))
        setattr(movie, "watchlist", pref.get("watchlist", False))

    spotlight_reasons = {
        movie.id: " · ".join(_watch_tonight_reason(movie, prefix="Spotlight"))
        for movie in shortlist
        if movie.id is not None
    }
    decision_links = [
        {
            "label": "Short night",
            "description": "Under 100 minutes",
            "href": "/ui/movies?preset=under-100&view=grid&page=1",
        },
        {
            "label": "Hidden gem",
            "description": "Strong, less obvious picks",
            "href": "/ui/movies?preset=hidden-gems&view=grid&page=1",
        },
        {
            "label": "From watchlist",
            "description": "Already saved for later",
            "href": "/ui/watchlist",
        },
        {
            "label": "Scored shortlist",
            "description": "Runtime-friendly picks with strong signals",
            "href": "/ui/movies?order_by=flic&runtime_max=125&year_min=1990&view=grid&page=1",
        },
    ]
    explore_links = [
        {
            "label": definition.title,
            "description": definition.description,
            "href": f"/ui/movies?preset={definition.key}&view=grid&page=1",
        }
        for definition in _ordered_rail_definitions(day)
    ]

    context = {
        "request": request,
        "profiles": profiles,
        "active_profile_id": active_profile_id,
        "spotlight_lead": spotlight_lead,
        "spotlight_reasons": spotlight_reasons,
        "tonight_shortlist": tonight_shortlist,
        "discover_next_rotation": (rotation + 1) % 2_000_000_001,
        "selected_for_you": selected_for_you,
        "selected_for_you_genres": selected_for_you_genres,
        "decision_links": decision_links,
        "explore_links": explore_links,
    }
    response = TEMPLATES.TemplateResponse(request, "movies_discover.html", context)
    ensure_profile_cookie(request, response, db)
    return response
