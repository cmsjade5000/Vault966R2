"""Owner-only deck for the existing movie-level gore label."""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from api.db import get_db
from api.deps.auth import require_profile_role, require_strict_same_origin
from api.services import gore_review
from api.services.profiles import ROLE_ADMIN, get_active_profile_id, get_profiles
from api.services.ui.templates import TEMPLATES

router = APIRouter(
    prefix="/ui/movies/health/gore",
    include_in_schema=False,
    dependencies=[Depends(require_profile_role(ROLE_ADMIN))],
)
PRIVATE = {"Cache-Control": "private, no-store"}


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    level: gore_review.Level
    revision: str = Field(pattern=r"^[a-f0-9]{64}$", max_length=64)


@router.get("", response_class=HTMLResponse)
def deck(request: Request, db: Session = Depends(get_db)):
    actor = get_active_profile_id(request, db)
    return TEMPLATES.TemplateResponse(
        request,
        "gore_review.html",
        dict(profiles=get_profiles(db), active_profile_id=actor, deck=gore_review.inventory(db)),
        headers=PRIVATE,
    )


@router.get("/{movie_id}")
def read_card(movie_id: int, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    return gore_review.card(db, movie_id, get_active_profile_id(request, db))


@router.post("/{movie_id}", dependencies=[Depends(require_strict_same_origin)])
def apply_choice(
    movie_id: int,
    choice: Choice,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return gore_review.save(
        db, movie_id, get_active_profile_id(request, db), choice.revision, choice.level
    )
