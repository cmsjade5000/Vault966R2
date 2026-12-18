"""Admin-only queue for reviewing movie mood tags."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from api.config import settings
from api.db import get_db
from api.deps.auth import require_profile_role, require_strict_same_origin
from api.models.profile import Profile
from api.services import mood_review
from api.services.profiles import ROLE_ADMIN, get_active_profile_id, get_profiles
from api.services.review_desk import REVIEW_LANES
from api.services.ui.templates import TEMPLATES

PATH = "/ui/movies/health/moods"
PRIVATE = {"Cache-Control": "private, no-store"}
router = APIRouter(
    prefix=PATH,
    include_in_schema=False,
    dependencies=[Depends(require_profile_role(ROLE_ADMIN))],
)
NOTICES = {
    "apply": "Saved the proposed mood change.",
    "label": "Saved your chosen mood.",
    "keep": "Kept the current tags. This is now an intentional choice.",
    "skip": "Skipped. The tags are unchanged.",
    "undo": "Undid the latest review decision.",
}


def actor_for(request: Request, db: Session) -> int:
    actor = getattr(request.state, "session_profile_id", None)
    if settings.disable_auth and actor is None:
        actor = get_active_profile_id(request, db)
    profile = db.get(Profile, actor) if isinstance(actor, int) and actor > 0 else None
    if not profile or profile.archived_at or profile.role != ROLE_ADMIN:
        raise HTTPException(403, "Active admin profile required.")
    return profile.id


def render(request, db, lane, *, error=None, status_code=200):
    actor = actor_for(request, db)
    return TEMPLATES.TemplateResponse(
        request,
        "movies_mood_review.html",
        dict(
            profiles=get_profiles(db),
            active_profile_id=actor,
            queue=mood_review.inventory(db, lane, actor),
            review_lanes=(*REVIEW_LANES, ("mood", "Mood Review", PATH)),
            lane=lane,
            lanes=mood_review.LANES,
            notice=NOTICES.get(request.query_params.get("status", "")) if not error else None,
            error=error,
        ),
        headers=PRIVATE,
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
def queue(request: Request, lane: mood_review.ReviewLane = "cozy", db: Session = Depends(get_db)):
    return render(request, db, lane)


@router.post("/decision", dependencies=[Depends(require_strict_same_origin)])
def choose(
    request: Request,
    movie_id: Annotated[int, Form(gt=0)],
    lane: Annotated[mood_review.Lane, Form()],
    action: Annotated[mood_review.Action, Form()],
    proof: Annotated[str, Form(pattern=r"^[a-f0-9]{64}$", min_length=64, max_length=64)],
    db: Session = Depends(get_db),
    label: Annotated[str | None, Form(max_length=30)] = None,
):
    try:
        mood_review.decide(db, movie_id, lane, actor_for(request, db), action, proof, label=label)
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        return render(request, db, lane, error=exc.detail, status_code=409)
    return RedirectResponse(f"{PATH}?lane={lane}&status={action}", status_code=303, headers=PRIVATE)
