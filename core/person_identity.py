"""Browse verified credit identities, without merging people or matching names alone."""

from sqlalchemy import or_
from sqlalchemy.orm import Session

from api.models.movie import Movie
from api.models.person import Person, Role

# Legacy records that lack provider IDs can only be joined when every stored
# credit is among an explicitly verified set. Do not generalize by name.
# The listed film IMDb IDs identify credits of the same actors.
_VERIFIED_LEGACY = {
    738: ("Sean Connery", {"tt0099810"}),
    8784: (
        "Daniel Craig",
        {"tt0146316", "tt0409847", "tt1074638", "tt2379713", "tt8946378"},
    ),
}


def person_identity_ids(db: Session, person_id: int) -> set[int]:
    person = db.get(Person, person_id)
    if person is None:
        return set()
    result = {person.id}
    # Identify known equivalent provider records; conflicting provider IDs
    # override an otherwise shared identifier.
    candidates = []
    if person.tmdb_id:
        candidates.append(Person.tmdb_id == person.tmdb_id)
    if person.imdb_id:
        candidates.append(Person.imdb_id == person.imdb_id)
    if candidates:
        for other in db.query(Person).filter(or_(*candidates)):
            if (
                person.tmdb_id
                and other.tmdb_id
                and person.tmdb_id != other.tmdb_id
                or person.imdb_id
                and other.imdb_id
                and person.imdb_id != other.imdb_id
            ):
                continue
            result.add(other.id)

    for tmdb_id, (name, verified_films) in _VERIFIED_LEGACY.items():
        if person.name != name:
            continue
        canonical = db.query(Person).filter_by(name=name, tmdb_id=tmdb_id).all()
        if len(canonical) != 1:
            continue
        legacy_candidates = db.query(Person).filter_by(name=name, tmdb_id=None, imdb_id=None).all()
        verified = set()
        for legacy in legacy_candidates:
            credits = (
                db.query(Movie.imdb_id, Role.role_type)
                .join(Role, Role.movie_id == Movie.id)
                .filter(Role.person_id == legacy.id)
                .all()
            )
            if credits and all(
                film in verified_films and role == "ACTOR" for film, role in credits
            ):
                verified.add(legacy.id)
        group = {canonical[0].id, *verified}
        if person.id in group:
            result.update(group)
    return result
