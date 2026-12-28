"""Characterize review selection and navigation independently of persistence."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.models.movie_flag import MovieFlag
from api.services.ui.review import (
    REVIEW_TABS,
    REVIEW_VIEWS,
    SOURCE_REVIEW_VIEWS,
    review_navigation_context,
    select_review_view,
    selected_review_queue,
)


def test_review_tab_order_and_source_view_membership() -> None:
    assert REVIEW_TABS == [
        ("differences", "Differences"),
        ("research", "Needs research"),
        ("ambiguous", "Ambiguous"),
        ("new", "New movies"),
        ("duplicates", "Duplicates"),
        ("vault", "Vault checks"),
        ("flags", "Flags"),
    ]
    assert REVIEW_VIEWS == {key for key, _ in REVIEW_TABS}
    assert SOURCE_REVIEW_VIEWS == REVIEW_VIEWS - {"vault", "flags"}


@pytest.mark.parametrize(
    ("requested", "nonempty", "expected"),
    [
        (None, [], "differences"),
        (None, ["differences", "flags"], "differences"),
        (None, ["vault", "research"], "research"),
        (None, ["flags"], "flags"),
        ("differences", ["flags"], "differences"),
        ("vault", ["differences"], "vault"),
        ("", ["flags"], "differences"),
    ],
)
def test_default_view_preserves_explicit_empty_selection(requested, nonempty, expected) -> None:
    counts = {key: int(key in nonempty) for key, _ in REVIEW_TABS}
    assert select_review_view(requested, counts) == expected


def test_invalid_view_rejected() -> None:
    with pytest.raises(ValueError, match="Review category not found"):
        select_review_view("invalid", {key: 0 for key, _ in REVIEW_TABS})


@pytest.mark.parametrize("view", sorted(REVIEW_VIEWS))
def test_selected_queue_is_exact_inventory_list(view) -> None:
    inventory = {
        "queue": [object()],
        "flags": [object()],
        "source_groups": {key: [object()] for key in SOURCE_REVIEW_VIEWS},
    }
    queues = {
        **inventory["source_groups"],
        "vault": inventory["queue"],
        "flags": inventory["flags"],
    }
    assert selected_review_queue(view, inventory) is queues[view]


def _row(view, item_id):
    if view == "vault":
        return SimpleNamespace(movie=SimpleNamespace(id=item_id))
    if view == "flags":
        return SimpleNamespace(movie_id=item_id)
    return SimpleNamespace(source_row=SimpleNamespace(id=item_id))


@pytest.mark.parametrize("view", sorted(REVIEW_VIEWS))
@pytest.mark.parametrize(
    ("requested", "position", "prev_id", "next_id"),
    [
        (None, 1, None, 15),
        (999, 1, None, 15),
        (7, 1, None, 15),
        (15, 2, 7, 42),
        (42, 3, 15, None),
    ],
)
def test_navigation_returns_exact_item_positions_and_neighbor_urls(
    view, requested, position, prev_id, next_id
) -> None:
    items = [_row(view, item_id) for item_id in (7, 15, 42)]
    reason = "Runtime/year & café?"
    param = "movie" if view in {"vault", "flags"} else "row"
    suffix = "&flag_reason=Runtime%2Fyear%20%26%20caf%C3%A9%3F" if view == "flags" else ""

    def expected_url(item_id):
        if item_id is None:
            return None
        return f"/ui/movies/health?view={view}&{param}={item_id}{suffix}#review-workbench"

    assert review_navigation_context(
        view=view, selected_queue=items, requested_item_id=requested, selected_flag_reason=reason
    ) == {
        "review_item": items[position - 1],
        "review_position": position,
        "review_queue_count": 3,
        "previous_item_url": expected_url(prev_id),
        "next_item_url": expected_url(next_id),
    }


@pytest.mark.parametrize("view", sorted(REVIEW_VIEWS))
def test_empty_queue_has_no_item_or_neighbors(view) -> None:
    assert review_navigation_context(
        view=view, selected_queue=[], requested_item_id=9, selected_flag_reason=None
    ) == {
        "review_item": None,
        "review_position": 0,
        "review_queue_count": 0,
        "previous_item_url": None,
        "next_item_url": None,
    }


def test_unfiltered_flag_url_has_no_flag_reason() -> None:
    context = review_navigation_context(
        view="flags",
        selected_queue=[_row("flags", 7), _row("flags", 15)],
        requested_item_id=7,
        selected_flag_reason=None,
    )
    assert context["next_item_url"] == "/ui/movies/health?view=flags&movie=15#review-workbench"


def test_review_invalid_view_remains_http_404(client: TestClient) -> None:
    response = client.get("/ui/movies/health", params={"view": "invalid"})
    assert response.status_code == 404
    body = response.json()
    assert body["error_code"] == "http_error"
    assert body["message"] == "Review category not found"
    assert body["request_id"]


def test_review_explicit_empty_view_does_not_jump_to_nonempty_flags(client: TestClient, db_session):
    db_session.add(MovieFlag(movie_id=1, reason="Synthetic flag"))
    db_session.commit()
    response = client.get("/ui/movies/health", params={"view": "differences"})
    assert response.status_code == 200
    assert "Differences queue is clear" in response.text


def test_filtered_flag_review_next_link_preserves_encoded_reason(client: TestClient, db_session):
    reason = "Runtime/year & café?"
    db_session.add_all([MovieFlag(movie_id=1, reason=reason), MovieFlag(movie_id=2, reason=reason)])
    db_session.commit()
    response = client.get(
        "/ui/movies/health", params={"view": "flags", "flag_reason": reason, "movie": 1}
    )
    assert response.status_code == 200
    # Order is based on updated_at then ID; requested item 1 can be either
    # endpoint depending on fixture timestamp precision.
    assert (
        "/ui/movies/health?view=flags&amp;movie=2&amp;flag_reason=Runtime%2Fyear%20%26%20caf%C3%A9%3F#review-workbench"
        in response.text
    )
