"""Behavior locks for loaded source-review decisions, independent of DB writes."""

from __future__ import annotations

import pytest

from api.models.movie import Movie
from api.models.person import Person, Role, RoleType
from api.models.source_sync import SourceFieldDecision, SourceMovieRow, SourceReconciliationMatch
from api.services import source_sync, source_sync_review_policy as policy
from api.services.source_sync_contracts import (
    ResearchLink,
    ResearchLinkSet,
    SourceFieldConflict,
    SourceReviewItem,
)


@pytest.mark.parametrize(
    ("field", "source", "vault", "different"),
    [
        ("title", "Blue-Harbor", "blue harbor", False),
        ("title", "Blue Harbor", "Green Harbor", True),
        ("title", "", None, False),
        ("year", None, 2000, False),
        ("year", 2000, None, True),
        ("year", 2000, 2001, True),
        ("year", 2000, 2000, False),
        ("runtime", None, 100, False),
        ("runtime", 100, None, True),
        ("runtime", 103, 100, False),
        ("runtime", 104, 100, True),
        ("runtime", 96, 100, True),
        ("runtime", 97, 100, False),
        ("director", "Unknown", ("A Director",), False),
        ("director", ("n/a", "not found", "unknown"), ("A Director",), False),
        ("director", ("B Director", "A Director"), ("a director", "B Director"), False),
        ("director", "A Director & B Director", ("B Director", "A Director"), False),
        ("director", ("A Director",), (), True),
        ("director", ("A Director",), ("B Director",), True),
        ("director", ("A Director", "A Director"), ("A Director",), False),
    ],
)
def test_identity_difference_policy(field, source, vault, different):
    assert policy.values_differ(field, source, vault) is different


@pytest.mark.parametrize(
    ("value", "display"),
    [
        (None, "Missing"),
        ("", "Missing"),
        ((), "Missing"),
        ([], "Missing"),
        (0, "0"),
        (False, "False"),
        (["A", "B"], "A, B"),
        (("A", "B"), "A, B"),
    ],
)
def test_display_projection(value, display):
    assert policy.display_value(value) == display


def fixture():
    row = SourceMovieRow(
        title="Synthetic Lighthouse", year=2001, runtime=106, director="A Director & B Director"
    )
    movie = Movie(
        title="Synthetic Lantern",
        year=2000,
        runtime=100,
        roles=[
            Role(person=Person(name="C Director"), role_type=RoleType.DIRECTOR),
            Role(person=Person(name="A Actor"), role_type=RoleType.ACTOR),
            Role(person=None, role_type=RoleType.DIRECTOR),
        ],
    )
    return row, movie


def test_loaded_conflicts_preserve_order_labels_and_decision_semantics_without_a_session():
    row, movie = fixture()
    before = policy.field_values(row, movie)
    assert before == {
        "title": ("Synthetic Lighthouse", "Synthetic Lantern"),
        "year": (2001, 2000),
        "runtime": (106, 100),
        "director": (("A Director", "B Director"), ("C Director",)),
    }
    assert policy.build_source_field_conflicts(row, movie, decisions={}) == (
        SourceFieldConflict("title", "Title", "Synthetic Lighthouse", "Synthetic Lantern"),
        SourceFieldConflict("year", "Year", "2001", "2000"),
        SourceFieldConflict("runtime", "Runtime", "106", "100"),
        SourceFieldConflict("director", "Director", "A Director, B Director", "C Director"),
    )
    decisions = {
        "title": SourceFieldDecision(decision="keep_vault"),
        "year": SourceFieldDecision(decision="use_source"),
        "runtime": SourceFieldDecision(decision="needs_research"),
    }
    projected = policy.build_source_field_conflicts(row, movie, decisions=decisions)
    assert projected == (
        SourceFieldConflict("runtime", "Runtime", "106", "100", research=True),
        SourceFieldConflict("director", "Director", "A Director, B Director", "C Director"),
    )
    assert policy.field_values(row, movie) == before
    assert {k: v.decision for k, v in decisions.items()} == {
        "title": "keep_vault",
        "year": "use_source",
        "runtime": "needs_research",
    }


def test_partition_preserves_metadata_order_and_original_items():
    row, movie = fixture()
    normal = SourceFieldConflict("year", "Year", "2001", "2000")
    research = SourceFieldConflict("runtime", "Runtime", "106", "100", True)
    links = ResearchLinkSet(
        current=(),
        searches=(ResearchLink("Search", "https://example.invalid", "synthetic", "search"),),
        search_title=row.title,
    )
    mixed = SourceReviewItem(
        row,
        SourceReconciliationMatch(match_type="matched"),
        movie,
        (normal, research),
        (movie,),
        links,
        {1: links},
    )
    ambiguous = SourceReviewItem(row, SourceReconciliationMatch(match_type="ambiguous"), None, ())
    new = SourceReviewItem(row, SourceReconciliationMatch(match_type="source_only"), None, ())
    duplicate = SourceReviewItem(row, SourceReconciliationMatch(match_type="duplicate"), movie, ())
    ignored = SourceReviewItem(row, SourceReconciliationMatch(match_type="matched"), movie, ())
    groups = policy.partition_source_review_queue([ambiguous, mixed, new, duplicate, ignored])
    assert list(groups) == ["differences", "research", "ambiguous", "new", "duplicates"]
    for key, expected in (("differences", normal), ("research", research)):
        (projected,) = groups[key]
        assert projected.conflicts == (expected,)
        assert (
            projected.source_row is row
            and projected.movie is movie
            and projected.match is mixed.match
        )
        assert projected.candidate_movies is mixed.candidate_movies
        assert projected.research_links is links
        assert projected.candidate_research_links is mixed.candidate_research_links
    assert groups["ambiguous"] == [ambiguous]
    assert groups["new"] == [new]
    assert groups["duplicates"] == [duplicate]
    assert mixed.conflicts == (normal, research)
    assert all(not group for group in policy.partition_source_review_queue([]).values())
    assert source_sync.partition_source_review_queue is policy.partition_source_review_queue
