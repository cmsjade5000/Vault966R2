from __future__ import annotations

import hashlib
import json
import re
import pathlib
from functools import lru_cache

from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from core.display_titles import display_movie_title
from api.utils.artwork_urls import provider_artwork_url

ROOT = pathlib.Path(__file__).resolve().parents[3]
STATIC_ROOT = ROOT / "static"


@lru_cache(maxsize=None)
def _asset_version(path: str) -> str:
    asset = (STATIC_ROOT / path).resolve()
    if not asset.is_relative_to(STATIC_ROOT) or asset.suffix not in {".css", ".js"}:
        raise ValueError(f"Unsupported static asset path: {path}")
    return hashlib.sha256(asset.read_bytes()).hexdigest()[:12]


@pass_context
def static_asset(context, path: str) -> str:
    request = context["request"]
    url = request.url_for("static", path=path)
    return f"{url}?v={_asset_version(path)}"


def poster_image_url(value: object, size: str = "w342") -> str:
    return provider_artwork_url(value, size=size) or ""


@lru_cache(maxsize=1)
def release_display() -> dict[str, str]:
    """Read the immutable installed release identity, never the live database."""
    manifest_path = ROOT.parent / "release-manifest.json"
    if not manifest_path.is_file():
        return {"label": "Development build", "build": ""}
    try:
        manifest = json.loads(manifest_path.read_text())
        release_id = manifest["release_id"]
        version = manifest.get("version")
        if (
            manifest.get("format") != 1
            or not isinstance(release_id, str)
            or not re.fullmatch(r"[0-9a-f]{12}-[0-9a-f]{12}", release_id)
            or ROOT.parent.name != release_id
        ):
            raise ValueError("Invalid release identity")
        if version is None:
            return {"label": "Release build " + release_id.split("-")[0], "build": release_id}
        if not isinstance(version, str) or not re.fullmatch(
            r"[0-9]{4}(?:\.[0-9]{2}){2}\.[0-9]{6}", version
        ):
            raise ValueError("Invalid release version")
        display_version = manifest.get("display_version")
        if display_version is not None:
            if (
                not isinstance(display_version, str)
                or not re.fullmatch(r"[1-9][0-9]*\.[0-9]{2}", display_version)
                or len(display_version) > 12
            ):
                raise ValueError("Invalid numbered release")
            return {"label": "Version " + display_version, "build": release_id, "date": version}
        return {"label": "Version " + version, "build": release_id}
    except (OSError, ValueError, KeyError, TypeError):
        return {"label": "Release version unavailable", "build": ""}


TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
TEMPLATES.env.filters["display_title"] = display_movie_title
TEMPLATES.env.globals["static_asset"] = static_asset
TEMPLATES.env.globals["release_display"] = release_display
TEMPLATES.env.globals["poster_image_url"] = poster_image_url
TEMPLATES.env.globals["provider_artwork_url"] = provider_artwork_url

__all__ = ["TEMPLATES", "poster_image_url", "static_asset"]
