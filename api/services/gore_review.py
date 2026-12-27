"""Guarded single-film content labels for the admin review deck."""

import hashlib
import hmac
import json
import secrets
import re
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from api.config import settings
from api.models.movie import Genre, Movie
from api.models.movie_review import MovieReviewCheck
from api.models.profile import Profile
from api.services.profiles import ROLE_ADMIN
from api.services.session import get_session_secret
from api.services.trusted_movies import get_untrusted_movie_ids, trusted_movie_query

Level = Literal["none", "low", "moderate", "high", "unknown"]
ISSUE = "gore_review"
SCARES_ISSUE = "scares_review"
STALE = "This card changed. Check the latest version before saving."


def inventory(db: Session) -> dict:
    """Latest reviewed titles first in the editor, real Horror genre first in the deck."""
    latest = (
        select(MovieReviewCheck.movie_id, func.max(MovieReviewCheck.id).label("last_id"))
        .where(MovieReviewCheck.issue_type == ISSUE)
        .group_by(MovieReviewCheck.movie_id)
        .subquery()
    )
    horror = Movie.genres.any(func.lower(Genre.name) == "horror")
    rows = (
        trusted_movie_query(db)
        .outerjoin(latest, latest.c.movie_id == Movie.id)
        .with_entities(
            Movie.id, Movie.title, Movie.year, Movie.gore_level, horror, latest.c.last_id
        )
        .order_by(horror.desc(), func.lower(Movie.title), Movie.id)
        .all()
    )
    pending = [mid for mid, _, _, level, _, _ in rows if level is None]
    history = [
        dict(id=mid, title=title, year=year, level=level, reviewed=bool(last))
        for mid, title, year, level, _, last in sorted(rows, key=lambda r: -(r.last_id or 0))
        if last or level is not None
    ]
    return dict(pending=pending, history=history)


def revision(db: Session, movie: Movie, actor: int) -> str:
    # A new gore or scares review fingerprint invalidates open cards even after A -> B -> A.
    last = db.scalar(
        select(MovieReviewCheck.issue_fingerprint)
        .where(
            MovieReviewCheck.movie_id == movie.id,
            MovieReviewCheck.issue_type.in_((ISSUE, SCARES_ISSUE)),
        )
        .order_by(MovieReviewCheck.id.desc())
        .limit(1)
    )
    state = [
        "vault-gore-v1",
        actor,
        movie.id,
        movie.vault_id,
        movie.title,
        movie.year,
        movie.runtime,
        movie.imdb_id,
        movie.tmdb_id,
        movie.poster_url,
        movie.owned_4k,
        sorted(g.name for g in movie.genres),
        movie.gore_level,
        movie.scare_level,
        last,
    ]
    key = get_session_secret(settings.login_session_secret).encode()
    return hmac.new(key, json.dumps(state).encode(), hashlib.sha256).hexdigest()


def check_card(db: Session, movie: Movie | None) -> None:
    if movie is None:
        raise HTTPException(404, "Movie unavailable.")
    if movie.id in get_untrusted_movie_ids(db, [movie.id]):
        raise HTTPException(409, "Review the movie in Vault Health before assigning a label.")


def card(db: Session, mid: int, actor: int) -> dict:
    movie = db.get(Movie, mid)
    check_card(db, movie)
    return dict(
        id=mid,
        title=movie.title,
        year=movie.year,
        runtime=movie.runtime,
        vault=movie.vault_id,
        imdb=movie.imdb_id if re.fullmatch(r"tt[0-9]+", movie.imdb_id or "") else None,
        tmdb=movie.tmdb_id,
        genres=sorted(g.name for g in movie.genres),
        poster=f"/ui/posters/{mid}/w342" if movie.poster_url else None,
        level=movie.gore_level,
        revision=revision(db, movie, actor),
    )


def save(
    db: Session, mid: int, actor: int, proof: str, level: Level, *, scares: Level | None = None
):
    """Save checked content labels without altering other movie facts."""
    try:
        db.rollback()
        if db.get_bind().dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        movie = db.scalar(select(Movie).where(Movie.id == mid).with_for_update())
        profile = db.get(Profile, actor, populate_existing=True, with_for_update=True)
        if not profile or profile.archived_at or profile.role != ROLE_ADMIN:
            raise HTTPException(403, "Admin access required.")
        check_card(db, movie)
        if not hmac.compare_digest(proof, revision(db, movie, actor)):
            raise HTTPException(409, STALE)
        value = None if level == "unknown" else level
        if movie.gore_level != value:
            db.add(
                MovieReviewCheck(
                    movie_id=mid,
                    checked_by_profile_id=actor,
                    issue_type=ISSUE,
                    issue_fingerprint=secrets.token_hex(32),
                    decision=f"{movie.gore_level or 'unknown'}>{level}",
                )
            )
            movie.gore_level = value
        if scares is not None:
            scare_value = None if scares == "unknown" else scares
            if movie.scare_level != scare_value:
                db.add(
                    MovieReviewCheck(
                        movie_id=mid,
                        checked_by_profile_id=actor,
                        issue_type=SCARES_ISSUE,
                        issue_fingerprint=secrets.token_hex(32),
                        decision=f"{movie.scare_level or 'unknown'}>{scares}",
                    )
                )
                movie.scare_level = scare_value
        db.commit()
        return {"id": mid, "level": value}
    except HTTPException:
        db.rollback()
        raise
    except (IntegrityError, OperationalError):
        db.rollback()
        raise HTTPException(409, STALE) from None
