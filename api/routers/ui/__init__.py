from __future__ import annotations

from fastapi import APIRouter

from . import (
    ask_flic,
    detail,
    discover,
    events,
    first_import,
    flags,
    grid,
    gore,
    mood_review,
    login,
    manual_add,
    match,
    posters,
    review,
    setup,
    source_sync,
    top,
)

router = APIRouter(tags=["ui"])
router.include_router(setup.router, tags=["ui"])
router.include_router(login.router, tags=["ui"])
router.include_router(grid.router, tags=["ui"])
router.include_router(gore.router, tags=["ui"])
router.include_router(mood_review.router, tags=["ui"])
router.include_router(discover.router, tags=["ui"])
router.include_router(ask_flic.router, tags=["ui"])
router.include_router(match.router, tags=["ui"])
router.include_router(posters.router, tags=["ui"])
router.include_router(top.router, tags=["ui"])
router.include_router(detail.router, tags=["ui"])
router.include_router(manual_add.router, tags=["ui"])
router.include_router(first_import.router, tags=["ui"])
router.include_router(flags.router, tags=["ui"])
router.include_router(review.router, tags=["ui"])
router.include_router(source_sync.router, tags=["ui"])
router.include_router(events.router, tags=["ui"])

__all__ = ["router"]
