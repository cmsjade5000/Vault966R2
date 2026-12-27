"""Small, request-local search samples for the Library's empty search field."""

import random
import re
from itertools import zip_longest

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Query

from api.models.movie import Genre, Movie, movie_genres
from api.models.person import Person, Role, RoleType
from core.movie_filters import MovieFilterParams, apply_filters

SAMPLE_SIZE = 24
PER_CATEGORY = 3
SEARCH_MAXLENGTH = 120  # HTML search input, in UTF-16 code units


def _plot_phrase(plot: str | None, keywords: object) -> str | None:
    # Use complete, tagged phrases from the premise, never arbitrary snippets,
    # ending text or a keyword that isn't actually in the synopsis.
    if not plot or not isinstance(keywords, list):
        return None
    opening = re.split(r"[.!?]\s", plot[:160], maxsplit=1)[0].lower()
    for tag in keywords:
        if not isinstance(tag, str) or not 6 <= len(tag) <= 32 or tag.lower() not in opening:
            continue
        if not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){1,3}", tag):
            continue
        match = re.search(r"\b" + re.escape(tag) + r"\b", plot, re.I)
        if match and match.end() <= len(opening):
            return match.group()
    return None


def _credit(role: RoleType):
    return (
        select(Person.name)
        .join(Role, Role.person_id == Person.id)
        .where(Role.movie_id == Movie.id, Role.role_type == role)
        .order_by(Role.billing_order.asc().nullslast(), Role.id)
        .limit(1)
        .scalar_subquery()
    )


def _movie_sample_order():
    return func.random()


def _sample(filtered_query: Query):
    db = filtered_query.session
    ids = filtered_query.with_entities(Movie.id).order_by(_movie_sample_order()).limit(SAMPLE_SIZE)
    genre = (
        select(Genre.name)
        .join(movie_genres, movie_genres.c.genre_id == Genre.id)
        .where(movie_genres.c.movie_id == Movie.id)
        .order_by(func.random())
        .limit(1)
        .scalar_subquery()
    )
    return db.execute(
        select(
            Movie.id,
            Movie.title,
            Movie.year,
            Movie.plot,
            Movie.keywords,
            _credit(RoleType.ACTOR),
            _credit(RoleType.DIRECTOR),
            genre,
        ).where(Movie.id.in_(ids.statement))
    ).all()


def library_search_examples(filtered_query: Query) -> list[str]:
    """Draw before pagination, then prove each term against its eligible film."""
    db = filtered_query.session
    try:
        rows = _sample(filtered_query)
        groups = [[] for _ in range(6)]
        for mid, title, year, plot, tags, actor, director, genre in rows:
            terms = (title, actor, year, director, genre, _plot_phrase(plot, tags))
            for group, value in zip(groups, terms):
                text = str(value).strip() if value else ""
                if (
                    text
                    and text.isprintable()
                    and len(text.encode("utf-16-le")) <= 2 * SEARCH_MAXLENGTH
                ):
                    group.append((mid, text))

        # Every source ID passed the complete Library query. Test q on that
        # same film, including special searches like years and exact hooks.
        checks = []
        seen = set()
        deck = []
        for group in groups:
            random.shuffle(group)
            bucket = []
            for mid, text in group:
                if text.casefold() in seen:
                    continue
                seen.add(text.casefold())
                source = db.query(literal(text)).filter(Movie.id == mid)
                checks.append(apply_filters(source, MovieFilterParams(q=text)).statement)
                bucket.append(text)
                if len(bucket) == PER_CATEGORY:
                    break
            deck.append(bucket)

        if not checks:
            return []
        verified = set(db.scalars(union_all(*checks)))
    except SQLAlchemyError:
        # Optional examples must never replace the already loaded results.
        return []
    random.shuffle(deck)
    return [text for row in zip_longest(*deck) for text in row if text in verified]
