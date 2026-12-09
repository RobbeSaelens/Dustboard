"""Tells you when a newer Dustboard is out, and which command updates the way you installed it.

It asks GitHub for the latest release of the project (one small request, at most every four hours, no account, no token and
nothing about you in it) and compares the version number. It never downloads or installs anything: a running server must not
replace itself behind your back, so you get the command and run it yourself. The check is off until you turn it on in Settings, About.

After you ran that command the new files are on disk but the server still runs the old code. This module notices that (the installed
version is newer than the running one) and offers a "Restart now" button, which stops the server cleanly and starts it again in place.
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import os
import re
import signal
import sys
import time
from pathlib import Path
from typing import Any

import aiohttp
from aiohttp import web

from .. import REPO, __version__

DEFAULTS = {"enabled": False}  # opt-in: the request shows GitHub this computer's IP address
CHECK_EVERY = 4 * 3600
MANUAL_MIN_GAP = 60
MAX_BODY = 200_000
API = "https://api.github.com/repos/{repo}/releases/latest"

# ---------------- pure helpers (unit-tested) ----------------
def parse_version(text: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(text).strip())
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]

def is_newer(latest: str, current: str) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)

def install_method() -> str:
    """How this copy was installed: docker, pipx, source (a git checkout) or pip."""
    if Path("/.dockerenv").exists() or os.environ.get("DUSTBOARD_HOME") == "/data":
        return "docker"
    if "pipx" in sys.prefix.lower() or "pipx" in sys.executable.lower():
        return "pipx"
    if (Path(__file__).resolve().parents[2] / ".git").exists():
        return "source"
    return "pip"

def installed_version() -> str | None:
    """The version of the Dustboard files on disk right now (a running process only knows the version it started with)."""
    try:
        return importlib.metadata.version("dustboard")
    except importlib.metadata.PackageNotFoundError:
        return None

def restart_pending() -> bool:
    return is_newer(installed_version() or "", __version__)

def can_restart() -> bool:
    return sys.platform != "win32"

def stop_server() -> None:
    """Ask this process to shut down gracefully; main() then starts it again (see Context.restart)."""
    os.kill(os.getpid(), signal.SIGTERM)

def update_command(method: str) -> str:
    return {"docker": "docker compose pull && docker compose up -d",
            "pipx": "pipx upgrade dustboard",
            "source": "git pull && .venv/bin/pip install .",
            "pip": "pip install --upgrade dustboard"}.get(method, "pip install --upgrade dustboard")

def release_from(data: Any, repo: str = REPO) -> dict[str, str] | None:
    """The version, page and date of a GitHub release, or None when it is not a normal published release of this repository."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag, url = str(data.get("tag_name") or ""), str(data.get("html_url") or "")
    if not parse_version(tag) or not url.startswith(f"https://github.com/{repo}/"):
        return None
    return {"version": tag.lstrip("v"), "url": url, "published": str(data.get("published_at") or "")[:10]}


async def fetch_latest(session: aiohttp.ClientSession, repo: str = REPO) -> dict[str, str] | None:
    """The latest release, or None when the project has none yet. Raises on a network error."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "dustboard-update-check"}
    async with session.get(API.format(repo=repo), headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as r:
        if r.status == 404:
            return None
        if r.status != 200:
            raise RuntimeError(f"GitHub answered {r.status}")
        raw = await r.content.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise RuntimeError("GitHub's answer was unexpectedly large")
        return release_from(json.loads(raw))


# ---------------- web ----------------
def routes(ctx):
    state: dict[str, Any] = {"checked": 0.0, "latest": None, "error": None}

    def enabled() -> bool:
        return bool(ctx.cfg.feature("updates", DEFAULTS)["enabled"])

    async def check(force: bool) -> None:
        now = time.time()
        gap = MANUAL_MIN_GAP if force else CHECK_EVERY
        if not enabled() or ctx.http is None or now - state["checked"] < gap:
            return
        state["checked"] = now
        try:
            state["latest"], state["error"] = await fetch_latest(ctx.http), None
        except Exception as exc:
            state["error"] = f"Could not reach GitHub ({type(exc).__name__})"

    def view() -> dict[str, Any]:
        latest = state["latest"]
        available = bool(enabled() and latest and is_newer(latest["version"], __version__))
        method = install_method()
        return {"enabled": enabled(), "current": __version__, "latest": latest["version"] if latest else None, "available": available,
                "url": latest["url"] if latest else None, "published": latest["published"] if latest else None,
                "method": method, "command": update_command(method), "installed": installed_version(),
                "restart_pending": restart_pending(), "can_restart": can_restart(),
                "checked_at": state["checked"] or None, "error": state["error"]}

    async def get_update(_):
        await check(False)
        return web.json_response(view())

    async def post_check(_):
        await check(True)
        return web.json_response(view())

    async def put_settings(request):
        body = await request.json()
        if type(body.get("enabled")) is not bool:
            raise web.HTTPBadRequest(text="enabled must be true or false")
        ctx.cfg.feature("updates", DEFAULTS)["enabled"] = body["enabled"]
        ctx.cfg.save()
        return web.json_response(view())

    async def post_restart(_):
        if not can_restart():
            raise web.HTTPNotImplemented(text="Restarting from the page is not available on this system")
        if not restart_pending():
            raise web.HTTPConflict(text="There is no update waiting for a restart")
        ctx.restart = True
        asyncio.get_running_loop().call_later(0.5, stop_server)   # let this answer reach the browser first
        return web.json_response({"restarting": True})

    return [("GET", "/api/update", get_update), ("POST", "/api/update/check", post_check), ("PUT", "/api/update/settings", put_settings),
            ("POST", "/api/update/restart", post_restart)]
