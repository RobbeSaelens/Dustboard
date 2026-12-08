"""The in-app manual and changelog, read from dustboard/docs/*.md and sent as plain data (see mdlite.py)."""

from __future__ import annotations

import re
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


LANG = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?")


def localized(base: str, lang: str | None) -> str:
    """manual.md -> manual.nl.md (or manual.pt-BR.md, then manual.pt.md) when ?lang= names a translation that exists, else
    the English file. lang must look like a language tag; the file is picked from the folder listing, never built from lang."""
    if lang and lang.isascii() and LANG.fullmatch(lang) and lang.lower() != "en":
        stem, _, ext = base.rpartition(".")
        want = lang.lower().replace("_", "-")
        found = {p.name.lower(): p.name for p in DOCS.glob(f"{stem}.*.{ext}")}
        for tag in (want, want.split("-")[0]):
            if f"{stem}.{tag}.{ext}".lower() in found:
                return found[f"{stem}.{tag}.{ext}".lower()]
    return base


def routes(ctx):
    async def manual(request):
        name = localized("manual.md", request.query.get("lang"))
        return web.json_response({**load(name, mdlite.parse_manual), "version": __version__})

    async def changelog(request):
        name = localized("CHANGELOG.md", request.query.get("lang"))
        return web.json_response({**load(name, mdlite.parse_changelog), "version": __version__})

    return [("GET", "/api/docs/manual", manual), ("GET", "/api/docs/changelog", changelog)]
