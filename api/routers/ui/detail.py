from __future__ import annotations

from urllib.parse import urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from api.db import get_db
from api.deps.auth import require_profile_role, require_strict_same_origin
from api.models.movie import Movie
from api.services import gore_review
from api.services.ui.grid import load_filter_cookie
from core.story_groups import story_groups_for_movie
from api.schemas.common import FOUND_REDIRECT_RESPONSES
from api.schemas.movie import FLAG_REASONS
from api.services.movies_detail import get_movie_detail, get_review_neighbors
from api.services.profiles import (
    ROLE_ADMIN,
    ensure_profile_cookie,
    get_active_profile_id,
    get_active_profile_role,
    get_preferences_for_movies,
    get_profiles,
)
from api.services.ui.spotlight import build_spotlight_reason
from api.services.ui.templates import TEMPLATES
from api.services.source_sync import source_provenance_for_movie
from api.services.trusted_movies import get_untrusted_movie_ids

router = APIRouter()


_RETURN_SURFACES = {
    "/ui/discover": ("← Back to Discover", "Returning to Discover…"),
    "/ui/match": ("← Back to Picker", "Returning to the Picker…"),
    "/ui/movies": ("← Back to Library", "Returning to the Library…"),
    "/ui/watchlist": ("← Back to Watchlist", "Returning to the Watchlist…"),
}


def _detail_return_context(return_to: str | None) -> dict[str, object]:
    fallback = {
        "back_url": "/ui/movies",
        "back_label": "← Back to results",
        "back_busy_message": "Returning to the Library…",
        "back_context_explicit": False,
    }
    if (
        not return_to
        or len(return_to) > 2048
        or not return_to.startswith("/")
        or any(ord(char) < 32 for char in return_to)
    ):
        return fallback

    parsed = urlsplit(return_to)
    surface = _RETURN_SURFACES.get(parsed.path)
    if parsed.scheme or parsed.netloc or surface is None:
        return fallback

    label, busy_message = surface
    return {
        "back_url": urlunsplit(("", "", parsed.path, parsed.query, parsed.fragment)),
        "back_label": label,
        "back_busy_message": busy_message,
        "back_context_explicit": True,
    }


def _primary_genre(label_list: list[str]) -> str:
    for label in label_list:
        text = label.strip()
        if text:
            return text.lower()
    return ""


def _pick_diverse(similar, *, limit: int, used_ids: set[int]) -> list:
    picks: list = []
    used_genres: set[str] = set()

    for item in similar:
        if len(picks) >= limit:
            break
        if item.id in used_ids:
            continue
        primary = _primary_genre(getattr(item, "genres", []) or [])
        if primary and primary in used_genres:
            continue
        picks.append(item)
        used_ids.add(item.id)
        if primary:
            used_genres.add(primary)

    if len(picks) >= limit:
        return picks

    for item in similar:
        if len(picks) >= limit:
            break
        if item.id in used_ids:
            continue
        picks.append(item)
        used_ids.add(item.id)

    return picks


@router.get(
    "/ui/movies/review",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses=FOUND_REDIRECT_RESPONSES,
)
def start_review(request: Request, db: Session = Depends(get_db)) -> RedirectResponse:
    # Compatibility alias for the retired standalone review mode. Vault checks
    # now live inside the Health workbench.
    return RedirectResponse(
        url="/ui/movies/health?view=vault#review-workbench",
        status_code=302,
    )


@router.post(
    "/ui/movies/{movie_id}/content-levels",
    response_class=RedirectResponse,
    status_code=303,
    include_in_schema=False,
)
def update_content_levels(
    movie_id: int,
    request: Request,
    revision: str = Form(..., pattern=r"^[a-f0-9]{64}$", max_length=64),
    scare_level: gore_review.Level = Form(...),
    gore_level: gore_review.Level = Form(...),
    db: Session = Depends(get_db),
    _: str = Depends(require_profile_role(ROLE_ADMIN)),
    __: None = Depends(require_strict_same_origin),
):
    gore_review.save(
        db, movie_id, get_active_profile_id(request, db), revision, gore_level, scares=scare_level
    )
    return RedirectResponse(f"/ui/movies/{movie_id}", status_code=303)


@router.get("/ui/movies/{movie_id}", response_class=HTMLResponse)
def movie_detail(
    movie_id: int,
    request: Request,
    review: bool = Query(default=False),
    spotlight: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return_context = _detail_return_context(request.query_params.get("return_to"))
    view = load_filter_cookie(request).get("view")
    if view not in ("grid", "list"):
        view = "grid"

    def library_pill(**filters):
        return "/ui/movies?" + urlencode({"_filters": 1, "view": view, **filters})

    detail = get_movie_detail(db, movie_id)
    if detail is None:
        return TEMPLATES.TemplateResponse(
            request,
            "movie_detail.html",
            {
                "movie": None,
                "roles": [],
                "collection_lineup": [],
                "similar": [],
                "similar_preferences": {},
                "collection_preferences": {},
                "spotlight_reason": None,
                "review_mode": False,
                "review_prev_id": None,
                "review_next_id": None,
                "profiles": get_profiles(db),
                "active_profile_id": get_active_profile_id(request, db),
                "source_provenance": None,
                "flag_reasons": FLAG_REASONS,
                **return_context,
            },
            status_code=404,
        )

    spotlight_reason = None
    if spotlight:
        spotlight_reason = build_spotlight_reason(detail)

    review_prev_id = None
    review_next_id = None
    if review:
        review_prev_id, review_next_id = get_review_neighbors(db, detail.id)

    profiles = get_profiles(db)
    active_profile_id = get_active_profile_id(request, db)
    can_manage_flags = get_active_profile_role(request, db) == ROLE_ADMIN
    content_movie = db.get(Movie, movie_id)
    content_revision = (
        gore_review.revision(db, content_movie, active_profile_id)
        if can_manage_flags
        and content_movie
        and movie_id not in get_untrusted_movie_ids(db, [movie_id])
        else None
    )
    intensity = " · ".join(
        f"{getattr(content_movie, field).capitalize()} {label}"
        for field, label in (("scare_level", "scares"), ("gore_level", "gore"))
        if content_movie and getattr(content_movie, field) in {"low", "moderate", "high"}
    )
    similar_ids = {item.id for item in (detail.similar or []) if item.id is not None}
    untrusted_ids = get_untrusted_movie_ids(db, similar_ids)
    similar_list = [item for item in (detail.similar or []) if item.id not in untrusted_ids]
    collection_ids = {item.id for item in (detail.collection_lineup or []) if item.id is not None}
    collection_untrusted_ids = get_untrusted_movie_ids(db, collection_ids)
    collection_lineup = [
        item for item in (detail.collection_lineup or []) if item.id not in collection_untrusted_ids
    ]
    lineup_ids = {item.id for item in collection_lineup if item.id}
    more_like = _pick_diverse(similar_list, limit=4, used_ids=set(lineup_ids))

    preference_ids = (
        [detail.id]
        + [item.id for item in collection_lineup if item.id]
        + [item.id for item in more_like if item.id]
    )
    preferences = get_preferences_for_movies(db, active_profile_id, preference_ids)
    pref = preferences.get(detail.id, {})
    collection_preferences = {
        item.id: preferences.get(item.id, {}) for item in collection_lineup if item.id
    }
    similar_preferences = {
        item_id: preferences.get(item_id, {}) for item_id in preference_ids if item_id != detail.id
    }
    response = TEMPLATES.TemplateResponse(
        request,
        "movie_detail.html",
        {
            "movie": detail,
            "roles": detail.roles,
            "library_pill": library_pill,
            "story_groups": story_groups_for_movie(detail),
            "content_movie": content_movie,
            "content_revision": content_revision,
            "intensity": intensity,
            "collection_lineup": collection_lineup,
            "similar": similar_list,
            "spotlight_reason": spotlight_reason,
            "review_mode": review,
            "review_prev_id": review_prev_id,
            "review_next_id": review_next_id,
            "profiles": profiles,
            "active_profile_id": active_profile_id,
            "can_manage_flags": can_manage_flags,
            "movie_liked": pref.get("liked", False),
            "movie_watchlist": pref.get("watchlist", False),
            "collection_preferences": collection_preferences,
            "similar_preferences": similar_preferences,
            "more_like": more_like,
            "source_provenance": source_provenance_for_movie(db, detail.id),
            "flag_reasons": FLAG_REASONS,
            **return_context,
        },
    )
    ensure_profile_cookie(request, response, db)
    return response
