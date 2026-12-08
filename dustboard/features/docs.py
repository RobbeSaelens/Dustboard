"""The in-app manual and changelog, read from dustboard/docs/*.md and sent as plain data (see mdlite.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from aiohttp import web

from .. import __version__, mdlite

DOCS = Path(__file__).resolve().parent.parent / "docs"
_cache: dict[str, tuple[float, Any]] = {}


def load(name: str, parser) -> dict[str, Any]:
    path = DOCS / name
    mtime = path.stat().st_mtime
    hit = _cache.get(name)
    if hit and hit[0] == mtime:
        return hit[1]
    data = parser(path.read_text(encoding="utf-8"))
    _cache[name] = (mtime, data)
    return data


def routes(ctx):
    async def manual(_):
        return web.json_response({**load("manual.md", mdlite.parse_manual), "version": __version__})

    async def changelog(_):
        return web.json_response({**load("CHANGELOG.md", mdlite.parse_changelog), "version": __version__})

    return [("GET", "/api/docs/manual", manual), ("GET", "/api/docs/changelog", changelog)]
