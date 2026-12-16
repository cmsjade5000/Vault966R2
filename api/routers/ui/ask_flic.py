"""Private Discover POSTs. Keep only short-lived, session-bound result cards in RAM."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from api.config import settings
from api.db import get_db
from api.deps.auth import (
    require_strict_same_origin,
    require_provider_work_budget,
)
from api.services import ask_flic
from api.models.profile import AppSetup
from api.services.profiles import ROLE_ADMIN
from api.services.session import SESSION_COOKIE_NAME

router = APIRouter(include_in_schema=False)
PRIVATE = {"Cache-Control": "private, no-store"}
_lock = Lock()
_recent: dict[str, tuple] = {}


def allowed(request: Request, db: Session) -> bool:
    if not settings.ask_flic_enabled or settings.disable_auth:
        return False
    actor = getattr(request.state, "session_profile_id", None)
    if (
        not isinstance(actor, int)
        or actor < 1
        or getattr(request.state, "session_profile_role", None) != ROLE_ADMIN
        or not request.cookies.get(SESSION_COOKIE_NAME)
    ):
        return False
    setup = db.get(AppSetup, 1)
    return bool(setup and setup.completed and setup.owner_profile_id == actor)


def _access(request: Request, db: Session = Depends(get_db)):
    if not allowed(request, db):
        raise HTTPException(404, "Unavailable")


@router.get("/ui/discover/flic.webp", dependencies=[Depends(_access)])
def artwork():
    return FileResponse(
        Path(__file__).resolve().parents[2] / "assets" / "flic.webp",
        media_type="image/webp",
        headers=PRIVATE,
    )


def _stamp(f):
    return sha256(
        repr(
            (
                f.id,
                f.title,
                f.year,
                f.runtime,
                f.certificate,
                f.owned,
                f.gore,
                f.poster,
                sorted(f.tags),
                f.text,
                f.astronaut_evidence,
            )
        ).encode()
    ).digest()


def _versions(db, items):
    return {f.id: _stamp(f) for f in ask_flic.catalog(db, [x["id"] for x in items])}


def _run(db, scope, op, value):
    now = monotonic()
    with _lock:
        for key in list(_recent):
            if _recent[key][0] <= now:
                _recent.pop(key)
        if op in {"restore", "clear"}:
            entry = _recent.get(value)
            if not entry or entry[1] != scope:
                raise HTTPException(404, "Expired")
            if op == "clear":
                _recent.pop(value)
                return {}
    if op == "restore":
        _, _, result, versions = entry
        if _versions(db, result["items"]) != versions:
            raise HTTPException(409, "Results changed")
        return result
    result = ask_flic.search(db, value, without_ending=op == "without-ending")
    if result["items"]:
        versions = _versions(db, result["items"])
        if len(versions) != len(result["items"]):
            raise HTTPException(409, "Results changed")
        handle = token_urlsafe(24)
        result["handle"] = handle
        with _lock:
            if len(_recent) >= 64:
                del _recent[next(iter(_recent))]
            _recent[handle] = (now + 1200, scope, result, versions)
    return result


@router.post(
    "/ui/discover/ask", dependencies=[Depends(_access), Depends(require_strict_same_origin)]
)
async def ask(request: Request, db: Session = Depends(get_db)):
    require_provider_work_budget(request, scope="ask_flic", max_requests=40)
    op = request.headers.get("X-Flic-Action", "search")
    if (
        op not in {"search", "without-ending", "restore", "clear"}
        or request.url.query
        or request.headers.get("content-type", "").split(";")[0].lower() != "text/plain"
    ):
        raise HTTPException(400, "Invalid search")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 1024:
            raise HTTPException(413, "Search too long")
        data.extend(chunk)
    try:
        value = data.decode("utf-8")
    except UnicodeError:
        raise HTTPException(400, "Invalid text") from None
    if len(value) > 220:
        raise HTTPException(413, "Search too long")
    scope = sha256(request.cookies[SESSION_COOKIE_NAME].encode()).digest()
    return JSONResponse(await run_in_threadpool(_run, db, scope, op, value), headers=PRIVATE)
