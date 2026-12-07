"""Install Dustboard as an app: web manifest, service worker and icons.

These three load before the login (browsers fetch them without asking), so they hold nothing private.
"""

from __future__ import annotations

import json
from pathlib import Path

from aiohttp import web

PUBLIC = ("/manifest.webmanifest", "/sw.js", "/icons/")

STATIC = Path(__file__).resolve().parent.parent / "static"
ICONS = {"icon-192.png", "icon-512.png", "maskable-512.png", "apple-touch-icon.png"}

MANIFEST = {
    "name": "Dustboard",
    "short_name": "Dustboard",
    "description": "Unofficial dashboard for iRobot Roomba robots.",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#171718",
    "theme_color": "#171718",
    "icons": [
        {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}


async def manifest(_: web.Request) -> web.Response:
    return web.Response(text=json.dumps(MANIFEST), content_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache"})


async def service_worker(_: web.Request) -> web.Response:
    return web.Response(body=(STATIC / "sw.js").read_bytes(), content_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


async def icon(request: web.Request) -> web.StreamResponse:
    name = request.match_info["name"]
    if name not in ICONS:                       # a fixed list, so no path can escape the icons folder
        raise web.HTTPNotFound()
    return web.FileResponse(STATIC / "icons" / name, headers={"Cache-Control": "public, max-age=86400"})


def routes(ctx):
    return [("GET", "/manifest.webmanifest", manifest), ("GET", "/sw.js", service_worker), ("GET", "/icons/{name}", icon)]
