"""A private webhook so Shortcuts, NFC tags, Home Assistant or a wall button can drive the robot.

POST /hook/<token>/<action>, where action is a robot command (start, pause, resume, stop, dock, find) or
POST /hook/<token>/preset/<name> for a quick-clean preset. GET is refused on purpose: link previews and
browser prefetch must never start the robot. The token is its own secret, not the access code. Without a
token set, the webhook is off.
"""

from __future__ import annotations

import logging
import secrets

from aiohttp import web

from .. import auth
from . import presets

log = logging.getLogger("dustboard")
PUBLIC = ("/hook/",)
TOKEN_BYTES = 24
ACTIONS = {"start", "pause", "resume", "stop", "dock", "find"}          # what the README promises, nothing more


def routes(ctx):
    limiter = auth.RateLimiter(limit=10, window=60)          # wrong tokens, per caller
    calls = auth.RateLimiter(limit=12, window=60)            # right-token calls: a leaked token cannot make the robot flap

    def box() -> dict:
        return ctx.cfg.feature("hooks", {"token": ""})

    async def hook_help(request):
        return web.json_response({"error": "Use POST. Example: POST /hook/<token>/dock"}, status=405, headers={"Allow": "POST"})

    async def hook(request):
        from ..server import _client_key

        key = _client_key(request)
        token = box().get("token") or ""
        given = request.match_info["token"]
        if not token or not secrets.compare_digest(given.encode(), token.encode()):
            if limiter.blocked(key):
                return web.json_response({"error": "Too many attempts"}, status=429)
            limiter.fail(key)
            return web.json_response({"error": "Not found"}, status=404)       # same answer whether off or wrong
        if calls.blocked("all"):
            return web.json_response({"error": "Too many calls. Wait a minute."}, status=429)
        calls.fail("all")
        sn = ctx.sn
        if sn is None:
            return web.json_response({"error": "Not connected to the robot yet"}, status=503)
        action = request.match_info["action"]
        try:
            if action == "preset":
                name = request.match_info.get("name", "")           # aiohttp has already decoded the path
                preset = presets.find_preset(ctx.cfg, name)
                if preset is None:
                    return web.json_response({"error": "Unknown preset"}, status=404)
                result = await presets.run_preset(sn, preset)
                log.info("webhook: preset %s", preset["name"])
                return web.json_response(result)
            if action not in ACTIONS:
                return web.json_response({"error": f"Unknown action. Use one of: {', '.join(sorted(ACTIONS))}, preset/<name>"}, status=400)
            ok = await sn.command(action, "localApp")
            log.info("webhook: %s", action)                              # not an event: calls must not push real alerts out of the log
            return web.json_response({"ok": ok})
        except web.HTTPException as exc:
            return web.json_response({"error": exc.text or exc.reason}, status=exc.status)

    async def get_state(_):
        return web.json_response({"enabled": bool(box().get("token"))})

    async def reveal(_):
        return web.json_response({"token": box().get("token") or ""})

    async def regenerate(_):
        box()["token"] = secrets.token_urlsafe(TOKEN_BYTES)
        ctx.cfg.save()
        return web.json_response({"token": box()["token"]})

    async def disable(_):
        box()["token"] = ""
        ctx.cfg.save()
        return web.json_response({"enabled": False})

    return [("POST", "/hook/{token}/{action}", hook), ("POST", "/hook/{token}/{action}/{name}", hook),
            ("GET", "/hook/{token}/{action}", hook_help), ("GET", "/hook/{token}/{action}/{name}", hook_help),
            ("GET", "/api/hooks", get_state), ("POST", "/api/hooks/reveal", reveal),
            ("POST", "/api/hooks/regenerate", regenerate), ("POST", "/api/hooks/disable", disable)]


