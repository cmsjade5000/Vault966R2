"""Compare source identity fields and project review queues without transactions."""

from __future__ import annotations

from api.models.movie import Movie
from api.models.person import RoleType
from api.models.source_sync import SourceFieldDecision, SourceMovieRow
from api.services.source_sync_contracts import SourceFieldConflict, SourceReviewItem
from api.services.source_sync_identity import normalize_title, normalized_directors, parse_directors


def display_value(value: object) -> str:
    if value is None or value == "":
        return "Missing"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value) or "Missing"
    return str(value)


def field_values(row: SourceMovieRow, movie: Movie) -> dict[str, tuple[object, object]]:
    source_directors = tuple(parse_directors(row.director))
    vault_directors = tuple(
        role.person.name
        for role in movie.roles
        if role.role_type == RoleType.DIRECTOR and role.person is not None
    )
    return {
        "title": (row.title, movie.title),
        "year": (row.year, movie.year),
        "runtime": (row.runtime, movie.runtime),
        "director": (source_directors, vault_directors),
    }


def values_differ(field_name: str, source_value: object, vault_value: object) -> bool:
    if field_name == "title":
        return normalize_title(source_value) != normalize_title(vault_value)
    if field_name == "director":

        def director_set(value: object) -> set[str]:
            if isinstance(value, (list, tuple, set)):
                return {
                    normalize_title(item)
                    for item in value
                    if normalize_title(item)
                    and normalize_title(item) not in {"unknown", "not found", "n a"}
                }
            return set(normalized_directors(value))

        source_set = director_set(source_value)
        vault_set = director_set(vault_value)
        if not source_set:
            return False
        return source_set != vault_set
    if field_name == "runtime":
        if source_value is None:
            return False
        if vault_value is None:
            return True
        return abs(int(source_value) - int(vault_value)) > 3
    return source_value is not None and source_value != vault_value


def build_source_field_conflicts(
    row: SourceMovieRow,
    movie: Movie,
    *,
    decisions: dict[str, SourceFieldDecision],
) -> tuple[SourceFieldConflict, ...]:
    """Project loaded source decisions; caller owns query and transaction boundaries."""
    labels = {
        "title": "Title",
        "year": "Year",
        "runtime": "Runtime",
        "director": "Director",
    }
    conflicts: list[SourceFieldConflict] = []
    for field_name, (source_value, vault_value) in field_values(row, movie).items():
        if not values_differ(field_name, source_value, vault_value):
            continue
        decision = decisions.get(field_name)
        if decision is not None and decision.decision in {"use_source", "keep_vault"}:
            continue
        conflicts.append(
            SourceFieldConflict(
                field_name=field_name,
                label=labels[field_name],
                source_value=display_value(source_value),
                vault_value=display_value(vault_value),
                research=decision is not None and decision.decision == "needs_research",
            )
        )
    return tuple(conflicts)


def partition_source_review_queue(
    items: list[SourceReviewItem],
) -> dict[str, list[SourceReviewItem]]:
    groups: dict[str, list[SourceReviewItem]] = {
        "differences": [],
        "research": [],
        "ambiguous": [],
        "new": [],
        "duplicates": [],
    }
    for item in items:
        if item.conflicts:
            normal = tuple(conflict for conflict in item.conflicts if not conflict.research)
            research = tuple(conflict for conflict in item.conflicts if conflict.research)
            if normal:
                groups["differences"].append(
                    SourceReviewItem(
                        source_row=item.source_row,
                        match=item.match,
                        movie=item.movie,
                        conflicts=normal,
                        candidate_movies=item.candidate_movies,
                        research_links=item.research_links,
                        candidate_research_links=item.candidate_research_links,
                    )
                )
            if research:
                groups["research"].append(
                    SourceReviewItem(
                        source_row=item.source_row,
                        match=item.match,
                        movie=item.movie,
                        conflicts=research,
                        candidate_movies=item.candidate_movies,
                        research_links=item.research_links,
                        candidate_research_links=item.candidate_research_links,
                    )
                )
        elif item.match.match_type == "ambiguous":
            groups["ambiguous"].append(item)
        elif item.match.match_type == "source_only":
            groups["new"].append(item)
        elif item.match.match_type == "duplicate":
            groups["duplicates"].append(item)
    return groups
