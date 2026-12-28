from __future__ import annotations

# Shared picker/filter helpers for FastAPI and UI clients.

from dataclasses import dataclass
import re
from typing import Iterable, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Query

from api.models.movie import Genre, Mood, Movie
from api.models.person import Person, Role, RoleType
from api.utils.query_params import parse_optional_non_negative_int
from core.genres import search_terms_for_label
from core.audience_policy import LIGHT_MOOD, SPOOKY_MOOD, family_predicate, mood_predicate
from core.moods import normalize_mood_labels
from core.person_identity import person_identity_ids
from core.story_groups import STORY_GROUPS, story_group_predicate

_ALLOWED_ORDERING = {
    "id_asc",
    "id_desc",
    "title_asc",
    "title_desc",
    "year_asc",
    "year_desc",
    "runtime_asc",
    "runtime_desc",
    "imdb_desc",
    "rt_desc",
    "flic",
    "random",
}

_MAX_SEARCH_QUERY_LENGTH = 200
_MAX_FILTER_LIST_RAW_LENGTH = 1000
_MAX_FILTER_ITEM_COUNT = 20
_MAX_FILTER_LABEL_LENGTH = 80


@dataclass(frozen=True)
class MovieFilterParams:
    q: Optional[str] = None
    year_min: Optional[int] = None
    year_max: Optional[int] = None
    runtime_min: Optional[int] = None
    runtime_max: Optional[int] = None
    genres: Tuple[str, ...] = ()
    moods: Tuple[str, ...] = ()
    order_by: str = "title_asc"
    actor_id: Optional[int] = None
    director_id: Optional[int] = None
    collection: Optional[str] = None
    story_group: Optional[str] = None
    owned_4k: bool = False
    imdb_min: Optional[float] = None
    rt_min: Optional[int] = None

    def to_cookie_payload(self, *, page: Optional[int] = None) -> dict[str, object]:
        payload: dict[str, object] = {
            "q": self.q,
            "genres": list(self.genres),
            "moods": list(self.moods),
            "year_min": self.year_min,
            "year_max": self.year_max,
            "runtime_min": self.runtime_min,
            "runtime_max": self.runtime_max,
            "order_by": self.order_by,
        }
        for key in ("actor_id", "director_id", "collection", "story_group", "imdb_min", "rt_min"):
            value = getattr(self, key)
            if value is not None:
                payload[key] = value
        if self.owned_4k:
            payload["owned_4k"] = True
        if page is not None:
            payload["page"] = page
        return payload


def _raise_bad_filter(detail: str) -> None:
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=detail,
    )


def _parse_list(value: Optional[Sequence[str] | str], field_name: str) -> Tuple[str, ...]:
    if value is None:
        return ()
    items: list[str] = []
    if isinstance(value, str):
        if len(value) > _MAX_FILTER_LIST_RAW_LENGTH:
            _raise_bad_filter(
                f"{field_name} must be {_MAX_FILTER_LIST_RAW_LENGTH} characters or fewer"
            )
        raw_iterable: Iterable[str] = value.split(",")
    else:
        raw_iterable = value
    raw_count = 0
    for raw in raw_iterable:
        if raw is None:
            continue
        raw_count += 1
        if raw_count > _MAX_FILTER_ITEM_COUNT:
            _raise_bad_filter(f"{field_name} can include at most {_MAX_FILTER_ITEM_COUNT} values")
        candidate = str(raw).strip()
        if len(candidate) > _MAX_FILTER_LABEL_LENGTH:
            _raise_bad_filter(
                f"{field_name} values must be {_MAX_FILTER_LABEL_LENGTH} characters or fewer"
            )
        if candidate and candidate not in items:
            items.append(candidate)
    return tuple(items)


def _normalize_mood_filters(values: Tuple[str, ...]) -> Tuple[str, ...]:
    normalized_values: list[str] = []
    for value in values:
        normalized = normalize_mood_labels((value,))
        label = normalized[0] if normalized else value
        if label not in normalized_values:
            normalized_values.append(label)
    return tuple(normalized_values)


def parse_movie_filters(
    *,
    q: Optional[str],
    year_min: Optional[str | int],
    year_max: Optional[str | int],
    runtime_min: Optional[str | int],
    runtime_max: Optional[str | int],
    genres: Optional[Sequence[str] | str],
    moods: Optional[Sequence[str] | str],
    order_by: Optional[str],
    actor_id: Optional[str | int] = None,
    director_id: Optional[str | int] = None,
    collection: Optional[str] = None,
    story_group: Optional[str] = None,
    owned_4k: bool = False,
    imdb_min: Optional[str | float] = None,
    rt_min: Optional[str | int] = None,
) -> MovieFilterParams:
    if q is not None and len(q) > _MAX_SEARCH_QUERY_LENGTH:
        _raise_bad_filter(f"q must be {_MAX_SEARCH_QUERY_LENGTH} characters or fewer")
    person_filters = {}
    for field, value in (("actor_id", actor_id), ("director_id", director_id)):
        if value is not None and value != "":
            if not re.fullmatch(r"[1-9][0-9]{0,8}", str(value)):
                _raise_bad_filter(f"Invalid {field}")
            person_filters[field] = int(value)
    if story_group and story_group not in STORY_GROUPS:
        _raise_bad_filter("Unknown story group")
    clean_collection = collection.strip() if isinstance(collection, str) else ""
    if len(clean_collection) > 240:
        _raise_bad_filter("Collection must be 240 characters or fewer")
    imdb_value = str(imdb_min) if imdb_min is not None else ""
    if imdb_value and not re.fullmatch(r"(?:[0-9](?:\.[0-9]0*)?|10(?:\.0+)?)", imdb_value):
        _raise_bad_filter("IMDb minimum must be 0 to 10 with at most one decimal")
    rt_value = parse_optional_non_negative_int(rt_min, "rt_min")
    if rt_value is not None and rt_value > 100:
        _raise_bad_filter("Rotten Tomatoes minimum must be 0 to 100")
    clean_q = q.strip() if q else None
    clean_year_min = parse_optional_non_negative_int(year_min, "year_min")
    clean_year_max = parse_optional_non_negative_int(year_max, "year_max")
    clean_runtime_min = parse_optional_non_negative_int(runtime_min, "runtime_min")
    clean_runtime_max = parse_optional_non_negative_int(runtime_max, "runtime_max")
    clean_genres = _parse_list(genres, "genres")
    clean_moods = _normalize_mood_filters(_parse_list(moods, "moods"))
    clean_order = order_by or "title_asc"
    if clean_order not in _ALLOWED_ORDERING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid order_by value",
        )
    if (
        clean_year_min is not None
        and clean_year_max is not None
        and clean_year_min > clean_year_max
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="year_min cannot be greater than year_max",
        )
    if (
        clean_runtime_min is not None
        and clean_runtime_max is not None
        and clean_runtime_min > clean_runtime_max
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="runtime_min cannot be greater than runtime_max",
        )
    return MovieFilterParams(
        q=clean_q,
        year_min=clean_year_min,
        year_max=clean_year_max,
        runtime_min=clean_runtime_min,
        runtime_max=clean_runtime_max,
        genres=clean_genres,
        moods=clean_moods,
        order_by=clean_order,
        collection=clean_collection or None,
        story_group=story_group or None,
        owned_4k=owned_4k,
        imdb_min=float(imdb_value) if imdb_value else None,
        rt_min=rt_value,
        **person_filters,
    )


def _to_like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def apply_filters(
    query: Query, params: MovieFilterParams, *, library_audience_moods: bool = False
) -> Query:
    if params.owned_4k:
        query = query.filter(Movie.owned_4k.is_(True))
    if params.imdb_min is not None:
        query = query.filter(Movie.imdb_rating >= max(0, params.imdb_min - 0.05))
    if params.rt_min is not None:
        query = query.filter(Movie.rt_score >= params.rt_min)
    if params.story_group:
        query = query.filter(story_group_predicate(params.story_group, Movie))
    if params.collection:
        query = query.filter(
            func.lower(func.trim(Movie.collection)) == func.lower(params.collection)
        )
    for person_id, role_type in (
        (params.actor_id, RoleType.ACTOR),
        (params.director_id, RoleType.DIRECTOR),
    ):
        if person_id is not None:
            ids = person_identity_ids(query.session, person_id)
            query = query.filter(
                Movie.id.in_(
                    select(Role.movie_id).where(
                        Role.person_id.in_(ids), Role.role_type == role_type
                    )
                )
            )
    if params.q:
        pattern = _to_like_pattern(params.q)
        query = query.filter(
            or_(
                Movie.title.ilike(pattern, escape="\\"),
                Movie.vault_id.ilike(pattern, escape="\\"),
                Movie.imdb_id.ilike(pattern, escape="\\"),
                cast(Movie.year, String).ilike(pattern, escape="\\"),
                Movie.plot.ilike(pattern, escape="\\"),
                Movie.genres.any(Genre.name.ilike(pattern, escape="\\")),
                Movie.roles.any(Role.person.has(Person.name.ilike(pattern, escape="\\"))),
            )
        )
    for genre_name in params.genres:
        search_terms = search_terms_for_label(genre_name)
        if search_terms:
            expressions = [
                Genre.name.ilike(_to_like_pattern(term), escape="\\") for term in search_terms
            ]
            query = query.filter(Movie.genres.any(or_(*expressions)))
        else:
            query = query.filter(Movie.genres.any(Genre.name == genre_name))
    for mood_name in params.moods:
        key = mood_name.casefold()
        if library_audience_moods and key == "family":
            query = query.filter(family_predicate())
        elif library_audience_moods and key in {"light", "spooky"}:
            query = query.filter(mood_predicate(LIGHT_MOOD if key == "light" else SPOOKY_MOOD))
        else:
            query = query.filter(Movie.moods.any(Mood.name == mood_name))
    if params.year_min is not None:
        query = query.filter(Movie.year >= params.year_min)
    if params.year_max is not None:
        query = query.filter(Movie.year <= params.year_max)
    if params.runtime_min is not None:
        query = query.filter(Movie.runtime >= params.runtime_min)
    if params.runtime_max is not None:
        query = query.filter(Movie.runtime <= params.runtime_max)
    return query


def ordering_clause(order_by: str):
    mapping = {
        "id_asc": (Movie.vault_id.asc().nullslast(), Movie.id.asc()),
        "id_desc": (Movie.vault_id.desc().nullslast(), Movie.id.desc()),
        "title_asc": (Movie.title.asc(), Movie.id.asc()),
        "title_desc": (Movie.title.desc(), Movie.id.asc()),
        "year_asc": (Movie.year.asc().nullslast(), Movie.id.asc()),
        "year_desc": (Movie.year.desc().nullslast(), Movie.id.asc()),
        "runtime_asc": (Movie.runtime.asc().nullslast(), Movie.id.asc()),
        "runtime_desc": (Movie.runtime.desc().nullslast(), Movie.id.asc()),
        "imdb_desc": (Movie.imdb_rating.desc().nullslast(), Movie.id.asc()),
        "rt_desc": (Movie.rt_score.desc().nullslast(), Movie.id.asc()),
        "flic": None,
        "random": (func.random(), Movie.id.asc()),
    }
    return mapping[order_by]


__all__ = [
    "MovieFilterParams",
    "apply_filters",
    "ordering_clause",
    "parse_movie_filters",
]
