"""Review-first mood suggestions. Reading the queue never writes to the catalog."""

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload

from api.config import settings
from api.models.mood_review import MoodReviewDecision
from api.models.movie import Genre, Mood, Movie
from api.models.profile import Profile
from api.services.profiles import ROLE_ADMIN
from api.services.session import get_session_secret
from api.services.trusted_movies import get_untrusted_movie_ids, trusted_movie_query
from core.moods import MOOD_TAXONOMY, analyze_moods, cozy_has_positive_evidence

Lane = Literal["cozy", "untagged"]
ReviewLane = Literal["cozy", "untagged", "family"]
Action = Literal["apply", "keep", "skip", "undo", "label"]
VERSION = "vault-mood-review-v1"
STALE = "This mood card changed. Review the updated card before saving."
CONTRAST = {"Scary", "Intense", "Bleak"}
LANES = {"cozy": "Cozy", "untagged": "Untagged films", "family": "Family audience"}


@dataclass(frozen=True)
class Suggestion:
    after: list[str]
    reason: str
    cues: list[str]
    priority: bool
    can_apply: bool


def _digest(values) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _identity(movie: Movie) -> str:
    return _digest(
        [movie.id, movie.vault_id, movie.title, movie.year, movie.imdb_id, movie.tmdb_id]
    )


def _names(movie: Movie) -> list[str]:
    return sorted(tag.name for tag in movie.moods)


def _genres(movie: Movie) -> list[str]:
    return sorted(tag.name for tag in movie.genres)


def _evidence(movie: Movie) -> str:
    return _digest(
        [VERSION, _genres(movie), movie.keywords, movie.plot, movie.certificate, movie.runtime]
    )


def _analyses(movie: Movie):
    return analyze_moods(
        _genres(movie),
        keywords=movie.keywords,
        plot=movie.plot,
        certificate=movie.certificate,
        runtime=movie.runtime,
        review_comfort_evidence=True,
    )


def _cue(e) -> str:
    source = {
        "genre": "Genre",
        "keyword": "Keyword",
        "plot": "Synopsis",
        "runtime": "Runtime",
        "certificate": "Rating",
    }
    return f"{source.get(e.source, 'Evidence')}: {e.signal}"


def suggestion(movie: Movie, lane: Lane, vocab: set[str]) -> Suggestion | None:
    current = _names(movie)
    if lane == "cozy":
        if "Cozy" not in current:
            return None
        candidate = next((c for c in _analyses(movie).candidates if c.mood == "Cozy"), None)
        evidence = candidate.evidence if candidate else ()
        if cozy_has_positive_evidence(evidence):
            return None
        disagreement = set(current) & CONTRAST
        if "Horror" in _genres(movie):
            disagreement.add("Horror genre")
        cues = [_cue(e) for e in evidence][:5]
        if disagreement:
            cues.append("Contrast: " + ", ".join(sorted(disagreement)))
        reason = (
            "Vault has no affirmative comfort cue. Check whether the saved Cozy tag is deliberate."
        )
        if disagreement:
            reason = "Cozy overlaps with a darker tag or genre and has no affirmative comfort cue. Both can still be intentional."
        return Suggestion(
            [m for m in current if m != "Cozy"], reason, cues, bool(disagreement), True
        )
    if current:
        return None
    # Start with conservative suggestions; no genre/rating/runtime-only evidence.
    chosen = []
    cues = []
    for candidate in _analyses(movie).selected:
        content = [e for e in candidate.evidence if e.source in {"genre", "keyword", "plot"}]
        if (
            candidate.mood not in vocab
            or candidate.mood in {"Family", "Cozy", "Light"}
            or sum(e.weight for e in content) < 8
            or len({e.source for e in content}) < 2
        ):
            continue
        chosen.append(candidate.mood)
        cues.extend(f"{candidate.mood} · {_cue(e)}" for e in content[:3])
        if len(chosen) == 2:
            break
    reason = (
        "Recorded cues from multiple sources support these candidate moods."
        if chosen
        else "This title has no mood tags, but the evidence is too weak to suggest one safely."
    )
    return Suggestion(sorted(chosen), reason, cues, bool(chosen), bool(chosen))


def _proof(
    movie: Movie, lane: Lane, actor: int, event: MoodReviewDecision | None, proposal=None
) -> str:
    state = [
        VERSION,
        actor,
        lane,
        _identity(movie),
        _evidence(movie),
        _names(movie),
        [event.id, event.action, bool(event.undone_at)] if event else None,
        [proposal.after, proposal.can_apply, proposal.reason, proposal.cues] if proposal else None,
    ]
    key = get_session_secret(settings.login_session_secret).encode()
    return hmac.new(key, json.dumps(state).encode(), hashlib.sha256).hexdigest()


def _resolved(movie: Movie, event: MoodReviewDecision | None) -> bool:
    if not event or event.undone_at or event.identity != _identity(movie):
        return False
    if event.action == "keep":
        # Keep decisions are deliberate overrides, not expiring guesses.
        return True
    return (
        event.action == "skip"
        and event.evidence == _evidence(movie)
        and event.before == _names(movie)
    )


def _undoable(movie: Movie, event: MoodReviewDecision) -> bool:
    if event.undone_at or event.identity != _identity(movie):
        return False
    if event.action != "apply":
        return True
    return event.evidence == _evidence(movie) and event.after == _names(movie)


def _latest(db: Session, movie_id: int, lane: Lane | None = None) -> MoodReviewDecision | None:
    stmt = select(MoodReviewDecision).where(MoodReviewDecision.movie_id == movie_id)
    if lane:
        stmt = stmt.where(MoodReviewDecision.lane == lane)
    return db.scalar(stmt.order_by(MoodReviewDecision.id.desc()).limit(1))


def _prior_family_predicate():
    return or_(
        Movie.genres.any(func.lower(Genre.name) == "family"),
        Movie.moods.any(func.lower(Mood.name) == "family"),
    )


def _review_films(db: Session, predicate=None):
    query = trusted_movie_query(db)
    if predicate is not None:
        query = query.filter(predicate)
    return (
        query.options(selectinload(Movie.genres), selectinload(Movie.moods))
        .order_by(Movie.id)
        .all()
    )


def _family_hold(movie: Movie):
    genres = {tag.name.casefold() for tag in movie.genres}
    saved_genre = "family" in genres
    has_family = saved_genre or any(tag.name.casefold() == "family" for tag in movie.moods)
    rating = (movie.certificate or "").strip().upper()
    if not has_family or (saved_genre and rating in {"G", "PG"}):
        return None
    if rating in {"R", "NC-17", "NC17"}:
        priority, reason = 0, f"Saved {rating} rating is outside the G/PG search rule."
    elif "horror" in genres:
        priority, reason = 0, "Horror is recorded and clear Family audience evidence is missing."
    elif rating in {"", "NR", "N/A", "NOT RATED", "UNRATED"}:
        priority, reason = 1, "A clear G or PG audience rating is not recorded."
    elif saved_genre:
        priority, reason = 2, "Check the saved Family genre against the provider record."
    else:
        priority, reason = 3, "Family is saved as a mood only, not as a verified genre."
    return dict(movie=movie, priority=priority, reason=reason)


def pending_summary(db: Session) -> tuple[int, ReviewLane]:
    """Count each pending film once and choose the first nonempty lane."""
    latest_ids = (
        select(func.max(MoodReviewDecision.id))
        .where(MoodReviewDecision.lane.in_(("cozy", "untagged")))
        .group_by(MoodReviewDecision.movie_id, MoodReviewDecision.lane)
    )
    latest = {
        (row.movie_id, row.lane): row
        for row in db.scalars(
            select(MoodReviewDecision).where(MoodReviewDecision.id.in_(latest_ids))
        )
    }
    relevant = or_(
        _prior_family_predicate(),
        Movie.moods.any(Mood.name == "Cozy"),
        ~Movie.moods.any(),
    )
    total = 0
    pending: set[ReviewLane] = set()
    for movie in _review_films(db, relevant):
        family = _family_hold(movie) is not None
        untagged = not movie.moods and not _resolved(movie, latest.get((movie.id, "untagged")))
        cozy = (
            not _resolved(movie, latest.get((movie.id, "cozy")))
            and suggestion(movie, "cozy", set()) is not None
        )
        if cozy:
            pending.add("cozy")
        if untagged:
            pending.add("untagged")
        if family:
            pending.add("family")
        total += bool(cozy or untagged or family)
    first: ReviewLane = next(
        (lane for lane in ("cozy", "untagged", "family") if lane in pending), "cozy"
    )
    return total, first


def pending_count(db: Session) -> int:
    """Count each trusted pending film once across all visible review lanes."""
    return pending_summary(db)[0]


def inventory(db: Session, lane: ReviewLane, actor: int) -> dict:
    if lane == "family":
        entries = [
            entry
            for movie in _review_films(db, _prior_family_predicate())
            if (entry := _family_hold(movie)) is not None
        ]
        entries.sort(
            key=lambda row: (row["priority"], row["movie"].title.casefold(), row["movie"].id)
        )
        return dict(remaining=len(entries), family_entries=entries)
    films = _review_films(db)
    latest = {}
    lanes = {}
    history = []
    by_id = {m.id: m for m in films}
    for record in db.scalars(select(MoodReviewDecision).order_by(MoodReviewDecision.id.desc())):
        movie = by_id.get(record.movie_id)
        if movie is None:
            continue
        latest.setdefault(movie.id, record)
        lanes.setdefault((movie.id, record.lane), record)
        if record.lane == lane and len(history) < 40:
            history.append(
                dict(
                    movie=movie,
                    event=record,
                    proof=(
                        _proof(movie, lane, actor, record)
                        if latest[movie.id] is record and _undoable(movie, record)
                        else None
                    ),
                )
            )
    vocab = set(db.scalars(select(Mood.name)))
    ready = []
    for movie in films:
        if _resolved(movie, lanes.get((movie.id, lane))):
            continue
        candidate = suggestion(movie, lane, vocab)
        if candidate is not None:
            ready.append((movie, candidate))
    ready.sort(key=lambda r: (not r[1].priority, r[0].title.casefold(), r[0].id))
    card = None
    if ready:
        movie, candidate = ready[0]
        card = dict(
            movie=movie,
            suggestion=candidate,
            current=_names(movie),
            proof=_proof(movie, lane, actor, latest.get(movie.id), candidate),
        )
    return dict(
        card=card,
        remaining=len(ready),
        history=history,
        manual_moods=sorted(vocab & MOOD_TAXONOMY.keys()) if lane == "untagged" else [],
    )


def _assign(db: Session, movie: Movie, names: list[str]) -> None:
    mapping = {m.name: m for m in db.scalars(select(Mood).where(Mood.name.in_(names)))}
    if set(mapping) != set(names):
        raise HTTPException(409, "The mood labels changed. No tags were saved.")
    movie.moods = [mapping[name] for name in names]


def decide(
    db: Session,
    movie_id: int,
    lane: Lane,
    actor: int,
    action: Action,
    proof: str,
    *,
    label: str | None = None,
):
    try:
        db.rollback()
        if db.get_bind().dialect.name == "sqlite":
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        movie = db.scalar(select(Movie).where(Movie.id == movie_id).with_for_update())
        profile = db.get(Profile, actor, populate_existing=True, with_for_update=True)
        if not profile or profile.archived_at or profile.role != ROLE_ADMIN:
            raise HTTPException(403, "Admin access required.")
        if not movie or movie_id in get_untrusted_movie_ids(db, [movie_id]):
            raise HTTPException(409, "This movie is unavailable for mood review.")
        latest = _latest(db, movie_id)
        if action != "label" and label is not None:
            raise HTTPException(422, "Manual mood choice is only allowed with the manual action.")
        if action == "undo":
            if (
                not latest
                or latest.lane != lane
                or not _undoable(movie, latest)
                or not hmac.compare_digest(proof, _proof(movie, lane, actor, latest))
            ):
                raise HTTPException(409, STALE)
            if latest.action == "apply":
                _assign(db, movie, latest.before)
            latest.undone_at = datetime.now(timezone.utc)
        else:
            lane_event = _latest(db, movie_id, lane)
            candidate = suggestion(movie, lane, set(db.scalars(select(Mood.name))))
            if (
                not candidate
                or _resolved(movie, lane_event)
                or not hmac.compare_digest(proof, _proof(movie, lane, actor, latest, candidate))
            ):
                raise HTTPException(409, STALE)
            before = _names(movie)
            after = before
            if action == "apply":
                if not candidate.can_apply:
                    raise HTTPException(409, "No supported change to apply.")
                after = candidate.after
                _assign(db, movie, after)
            if action == "label":
                if lane != "untagged" or before or label not in MOOD_TAXONOMY:
                    raise HTTPException(422, "Choose a known mood for an untagged movie.")
                after = [label]
                _assign(db, movie, after)
            db.add(
                MoodReviewDecision(
                    movie_id=movie_id,
                    actor_id=actor,
                    lane=lane,
                    action="apply" if action == "label" else action,
                    identity=_identity(movie),
                    evidence=_evidence(movie),
                    before=before,
                    after=after,
                )
            )
        db.commit()
    except (IntegrityError, OperationalError):
        db.rollback()
        raise HTTPException(409, STALE) from None
    except HTTPException:
        db.rollback()
        raise
