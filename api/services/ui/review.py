"""Pure selection and navigation for the Vault Health review workbench."""

from __future__ import annotations

from urllib.parse import quote

SOURCE_REVIEW_VIEWS = {
    "differences",
    "research",
    "ambiguous",
    "new",
    "duplicates",
}
REVIEW_VIEWS = {
    *SOURCE_REVIEW_VIEWS,
    "vault",
    "flags",
}
REVIEW_TABS = [
    ("differences", "Differences"),
    ("research", "Needs research"),
    ("ambiguous", "Ambiguous"),
    ("new", "New movies"),
    ("duplicates", "Duplicates"),
    ("vault", "Vault checks"),
    ("flags", "Flags"),
]


def select_review_view(requested_view: str | None, review_counts: dict[str, int]) -> str:
    view = requested_view or "differences"
    if view not in REVIEW_VIEWS:
        raise ValueError("Review category not found")
    if requested_view is None and review_counts[view] == 0:
        return next((key for key, _ in REVIEW_TABS if review_counts[key]), view)
    return view


def selected_review_queue(view: str, inventory: dict) -> list:
    if view == "vault":
        return inventory["queue"]
    if view == "flags":
        return inventory["flags"]
    return inventory["source_groups"][view]


def _review_item_id(view: str, item) -> int:
    if view == "vault":
        return item.movie.id
    if view == "flags":
        return item.movie_id
    return item.source_row.id


def review_navigation_context(
    *,
    view: str,
    selected_queue: list,
    requested_item_id: int | None,
    selected_flag_reason: str | None,
) -> dict:
    selected_index = 0
    if requested_item_id is not None:
        selected_index = next(
            (
                index
                for index, item in enumerate(selected_queue)
                if _review_item_id(view, item) == requested_item_id
            ),
            0,
        )
    review_item = selected_queue[selected_index] if selected_queue else None
    item_param = "movie" if view in {"vault", "flags"} else "row"
    previous_item = selected_queue[selected_index - 1] if selected_index > 0 else None
    next_item = (
        selected_queue[selected_index + 1] if selected_index + 1 < len(selected_queue) else None
    )

    def item_url(item) -> str | None:
        if item is None:
            return None
        item_id = _review_item_id(view, item)
        params = [f"view={quote(view)}", f"{item_param}={item_id}"]
        if view == "flags" and selected_flag_reason:
            params.append(f"flag_reason={quote(selected_flag_reason, safe='')}")
        return f"/ui/movies/health?{'&'.join(params)}#review-workbench"

    return {
        "review_item": review_item,
        "review_position": selected_index + 1 if review_item else 0,
        "review_queue_count": len(selected_queue),
        "previous_item_url": item_url(previous_item),
        "next_item_url": item_url(next_item),
    }
