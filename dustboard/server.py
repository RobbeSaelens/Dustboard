"""The web side of Dustboard: login, first-run setup, settings, and the dashboard's API.

Setup mode: with no saved config, only /setup and its API answer, and every one of them needs the
one-time setup code printed in the terminal. After setup, everything needs a login cookie.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import platform
import re
import secrets
import socket
import sys
import time
from typing import Any

import aiohttp
from aiohttp import web
from roombapy_prime import AuthCredentialsError, CloudAccount
from roombapy_prime.auth import AuthRateLimitedError, is_prime_sku

from . import __version__, auth
from .app import COMMANDS, Dustboard, desktop_notifier, error_help
from .config import Config, home, load_config
from .creds import forget_password, set_password
from .features import load_features, public_prefixes

STATIC = __import__("pathlib").Path(__file__).resolve().parent / "static"
log = logging.getLogger("dustboard")

SETUP_PAGES = {"/setup", "/theme.css", "/logo.svg", "/dust.js", "/i18n.js"}
PUBLIC_PAGES = {"/login", "/theme.css", "/logo.svg", "/dust.js", "/i18n.js"}
SETUP_TTL = 15 * 60


def page(name: str) -> web.FileResponse:
    return web.FileResponse(STATIC / name, headers={"Cache-Control": "no-cache"})


def fail(status: int, message: str, code: str | None = None, args: dict[str, Any] | None = None) -> web.Response:
    """Raises a JSON error the pages can show as-is. message stays English; a page that translates uses
    t("err."+code, args) instead (code is stable, args fill the {placeholders})."""
    body: dict[str, Any] = {"error": message}
    if code:
        body["code"] = code
        if args:
            body["args"] = args
    raise {400: web.HTTPBadRequest, 401: web.HTTPUnauthorized, 403: web.HTTPForbidden, 409: web.HTTPConflict,
           429: web.HTTPTooManyRequests, 503: web.HTTPServiceUnavailable}[status](
        text=json.dumps(body), content_type="application/json")


def new_setup_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


class Context:
    """Holds the config and, once set up, the running robot connection."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.sn: Dustboard | None = None
        self.limiter = auth.RateLimiter()
        self.setup_code = ""
        self.setup_secret = auth.new_secret()          # signs the setup cookie; new on every start
        self.setup_account: dict[str, Any] | None = None
        self.http: aiohttp.ClientSession | None = None
        self.robot_factory = Dustboard                  # `dustboard --demo` swaps in a simulated robot
        self.restart = False                           # set by the "Restart now" button: main() starts a fresh process after shutdown
        self.features = load_features()
        self.public = public_prefixes(self.features)

    def begin_setup(self) -> None:
        self.setup_code = new_setup_code()
        self.setup_secret = auth.new_secret()
        self.setup_account = None
        banner = f"  First run: open this address and enter the setup code  {self.setup_code}  "
        print("\n" + "=" * len(banner) + "\n" + banner + "\n" + "=" * len(banner) + "\n", flush=True)

    async def start_robot(self) -> None:
        self.sn = self.robot_factory(self.cfg)
        await self.sn.start()
        for feature in self.features:
            hook = getattr(feature, "on_robot", None)
            if hook:
                try:
                    hook(self, self.sn)
                except Exception:
                    log.exception("feature %s failed in on_robot", feature.__name__)

    async def stop_robot(self) -> None:
        for feature in self.features:
            hook = getattr(feature, "on_stop", None)
            if hook:
                try:
                    hook(self)
                except Exception:
                    log.exception("feature %s failed in on_stop", feature.__name__)
        if self.sn:
            await self.sn.stop()
            self.sn = None


class RobotProxy:
    """Lets the existing handlers say sn.something while the robot may not exist yet."""

    def __init__(self, ctx: Context):
        self._ctx = ctx

    def __getattr__(self, name: str):
        if self._ctx.sn is None:
            fail(503, "Dustboard is not set up yet", "not_set_up")
        return getattr(self._ctx.sn, name)


def _client_key(request: web.Request) -> str:
    """Who is asking, for rate limits. Behind a proxy on this computer (tailscale serve, Caddy) every request comes
    from 127.0.0.1, so there the proxy's X-Forwarded-For names the real caller. Only a loopback peer may set it, and
    only the last entry counts: that is the address the proxy itself saw, while earlier entries are whatever the caller sent."""
    peer = request.remote or "unknown"
    if peer in ("127.0.0.1", "::1"):
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
        if forwarded and len(forwarded) <= 64:
            return forwarded
    return peer


async def _json(request: web.Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception:
        fail(400, "Expected JSON", "expected_json")
    if not isinstance(body, dict):
        fail(400, "Expected a JSON object", "expected_json_object")
    return body


def _clean_url(request: web.Request) -> str:
    query = [(k, v) for k, v in request.query.items() if k != "token"]
    return "/" + request.path.lstrip("/") + ("?" + "&".join(f"{k}={v}" for k, v in query) if query else "")


def load_i18n_tables(folder=None) -> dict[str, dict[str, str]]:
    """Every language table in static/i18n/*.json. A file that cannot be read (bad JSON, not a table of strings) is skipped
    and logged, so one broken language never takes the pages down; English is the fallback of all others, so it must be sound."""
    folder = folder or STATIC / "i18n"
    tables: dict[str, dict[str, str]] = {}
    for f in sorted(folder.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))           # utf-8-sig: an editor's BOM is harmless
            if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
                raise ValueError("it must be one object of text values")
            tables[f.stem] = data
        except (OSError, ValueError) as exc:
            if f.stem == "en":
                raise RuntimeError(f"{f} cannot be used ({exc}). English is the fallback of every language; fix or restore it.") from exc
            log.warning("Skipping language file %s: %s", f.name, exc)
    if "en" not in tables:
        raise RuntimeError(f"{folder}/en.json is missing. English is the fallback of every language; restore it.")
    return tables


# ---------------- web ----------------
def make_app(ctx: Context) -> web.Application:
    sn = RobotProxy(ctx)
    cfg = ctx.cfg

    @web.middleware
    async def guard(request: web.Request, handler):
        path, method = request.path, request.method
        if method not in ("GET", "HEAD", "OPTIONS") and not path.startswith(ctx.public) and not auth.same_origin(request):
            fail(403, "Cross-site request refused", "cross_site")
        if path.startswith("/fonts/"):
            return await handler(request)

        if not cfg.configured:                       # ---- setup mode
            if path in SETUP_PAGES or path == "/api/setup/unlock":
                return await handler(request)
            if path.startswith("/api/setup/"):
                if not auth.cookie_valid(ctx.setup_secret, request.cookies.get("dustboard_setup")):
                    fail(401, "Enter the setup code first", "setup_code_first")
                return await handler(request)
            if path.startswith("/api/"):
                fail(503, "Dustboard is not set up yet", "not_set_up")
            raise web.HTTPFound("/setup")

        cfg.refresh_access()                          # a code reset from the command line applies at once
        if path == "/setup" or path.startswith("/api/setup/"):
            raise web.HTTPNotFound()                  # setup is over; nothing here to claim
        if path in PUBLIC_PAGES or path in ("/api/login",) or path.startswith(ctx.public):
            return await handler(request)

        token = request.query.get("token")            # old bookmarks: ?token=<code> logs in once
        if token and method == "GET" and not path.startswith("/api/"):
            key = _client_key(request)
            if ctx.limiter.blocked(key):
                fail(429, "Too many attempts. Wait a minute.", "rate_limited")
            if auth.verify_code(token, cfg["access"]):
                ctx.limiter.reset(key)
                resp = web.HTTPFound(_clean_url(request))
                auth.set_login_cookie(request, resp, cfg["session_secret"])
                raise resp
            ctx.limiter.fail(key)

        if auth.cookie_valid(cfg["session_secret"], request.cookies.get(auth.COOKIE)):
            return await handler(request)
        if path.startswith("/api/"):
            fail(401, "Sign in required", "sign_in_required")
        raise web.HTTPFound("/login")

    @web.middleware
    async def headers(request: web.Request, handler):
        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            resp = exc
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        if isinstance(resp, web.HTTPException):
            raise resp
        return resp

    app = web.Application(middlewares=[headers, guard])

    # ----- login -----
    async def login_page(_):
        return page("login.html")

    async def post_login(request):
        body = await _json(request)
        key = _client_key(request)
        if ctx.limiter.blocked(key):
            fail(429, "Too many attempts. Wait a minute.", "rate_limited")
        if not auth.verify_code(str(body.get("code") or ""), cfg["access"]):
            ctx.limiter.fail(key)
            fail(401, "That code is not right.", "login_bad_code")
        ctx.limiter.reset(key)
        resp = web.json_response({"ok": True})
        auth.set_login_cookie(request, resp, cfg["session_secret"])
        return resp

    async def post_logout(_):
        resp = web.json_response({"ok": True})
        resp.del_cookie(auth.COOKIE, path="/")
        return resp

    # ----- setup wizard -----
    async def setup_page(_):
        return page("setup.html")

    async def setup_unlock(request):
        body = await _json(request)
        key = _client_key(request)
        if ctx.limiter.blocked(key):
            fail(429, "Too many attempts. Wait a minute.", "rate_limited")
        given = re.sub(r"[^A-Z0-9]", "", str(body.get("code") or "").upper())
        want = ctx.setup_code.replace("-", "")
        if not want or not secrets.compare_digest(given.encode(), want.encode()):
            ctx.limiter.fail(key)
            fail(401, "That setup code is not right. It is printed where you started Dustboard.", "setup_bad_code")
        ctx.limiter.reset(key)
        resp = web.json_response({"ok": True})
        resp.set_cookie("dustboard_setup", auth.make_cookie(ctx.setup_secret), max_age=3600,
                        httponly=True, samesite="Strict", path="/")
        return resp

    async def cloud_login(email: str, password: str, country: str) -> CloudAccount:
        try:
            return await CloudAccount.login(ctx.http, email, password, country)
        except AuthCredentialsError:
            fail(401, "iRobot says the email or password is wrong. If you sign in to the iRobot app with Apple or Google, "
                      "set a password in the iRobot app first.", "irobot_bad_credentials")
        except AuthRateLimitedError:
            fail(429, "iRobot is limiting sign-ins. Wait a few minutes and try again.", "irobot_rate_limited")
        except Exception as exc:
            log.warning("iRobot sign-in failed: %s", type(exc).__name__)
            fail(503, "Could not reach iRobot's cloud. Check this computer's internet connection.", "irobot_unreachable")

    def robot_list(account: CloudAccount) -> list[dict[str, Any]]:
        out = []
        for blid, entry in account.robots.items():
            sku = getattr(entry, "sku", None)
            out.append({"blid": blid, "name": getattr(entry, "name", None) or "Robot", "sku": sku,
                        "supported": is_prime_sku(sku)})
        return out

    async def setup_login(request):
        body = await _json(request)
        email = str(body.get("email") or "").strip()
        password = str(body.get("password") or "")
        country = str(body.get("country") or "").strip().upper()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            fail(400, "Enter the email you use in the iRobot app.", "email_required")
        if not password:
            fail(400, "Enter your iRobot password.", "password_required")
        if not re.fullmatch(r"[A-Z]{2}", country):
            fail(400, "Pick your country.", "country_required")
        account = await cloud_login(email, password, country)
        robots = robot_list(account)
        if not robots:
            fail(409, "This iRobot account has no robots.", "no_robots")
        ctx.setup_account = {"email": email, "password": password, "country": country, "robots": robots, "t": time.time()}
        return web.json_response({"robots": robots})

    async def setup_finish(request):
        body = await _json(request)
        pending = ctx.setup_account
        if not pending or time.time() - pending["t"] > SETUP_TTL:
            ctx.setup_account = None
            fail(409, "That sign-in expired. Go back and sign in again.", "setup_expired")
        robot = next((r for r in pending["robots"] if r["blid"] == body.get("blid")), None)
        if robot is None:
            fail(400, "Pick one of your robots.", "pick_robot")
        if not robot["supported"]:
            fail(409, "This robot model is not supported yet. Dustboard works with iRobot Prime (V4) robots.", "robot_unsupported")
        code = str(body.get("access_code") or "")
        problem = auth.code_problem(code)
        if problem:
            fail(400, problem[0], problem[1], problem[2])
        topic = str(body.get("ntfy_topic") or "").strip()
        changes = {"desktop_notifications": bool(body.get("desktop_notifications", True)), "ntfy_topic": topic}
        if topic and (len(topic) > 100 or not all(c.isalnum() or c in "-_" for c in topic)):
            fail(400, "ntfy topic: letters, digits, - and _ only", "ntfy_topic_invalid")
        set_password(pending["email"], pending["password"])
        cfg.update({"email": pending["email"], "country": pending["country"], "blid": robot["blid"],
                    "robot_name": robot["name"], "robot_sku": robot["sku"] or "", **changes,
                    "access": auth.hash_code(code), "session_secret": auth.new_secret()})
        cfg.save()
        ctx.setup_account = None
        await ctx.start_robot()
        resp = web.json_response({"ok": True})
        resp.del_cookie("dustboard_setup", path="/")
        auth.set_login_cookie(request, resp, cfg["session_secret"])
        return resp

    # ----- settings -----
    async def get_config(request):
        return web.json_response({
            "config": cfg.public(), "desktop": desktop_notifier(), "version": __version__,
            "secure": request.secure or request.headers.get("X-Forwarded-Proto") == "https",
            "env_host": bool(__import__("os").environ.get("DUSTBOARD_HOST")),
        })

    async def patch_config(request):
        body = await _json(request)
        restart = False
        if "lan_access" in body:
            if type(body["lan_access"]) is not bool:
                fail(400, "lan_access must be true or false", "lan_access_bool")
            host = "0.0.0.0" if body.pop("lan_access") else "127.0.0.1"
            restart = host != cfg.get("host")
            cfg["host"] = host
        try:
            cfg.update_editable(body)
        except ValueError as exc:
            fail(400, str(exc))
        return web.json_response({"config": cfg.public(), "restart_required": restart})

    async def post_access(request):
        body = await _json(request)
        key = _client_key(request)
        if ctx.limiter.blocked(key):
            fail(429, "Too many attempts. Wait a minute.", "rate_limited")
        if not auth.verify_code(str(body.get("current") or ""), cfg["access"]):
            ctx.limiter.fail(key)
            fail(401, "The current code is not right.", "current_code_wrong")
        new = str(body.get("new") or "")
        problem = auth.code_problem(new)
        if problem:
            fail(400, problem[0], problem[1], problem[2])
        cfg["access"] = auth.hash_code(new)
        cfg["session_secret"] = auth.new_secret()      # signs every other device out
        rotated = auth.rotate_hook_token(cfg)          # and a copied webhook address stops working too
        cfg.save()
        resp = web.json_response({"ok": True, "hook_rotated": rotated})
        auth.set_login_cookie(request, resp, cfg["session_secret"])
        return resp

    async def post_connection(request):
        """Sign in again (new iRobot password); the robot connection restarts."""
        body = await _json(request)
        password = str(body.get("password") or "")
        if not password:
            fail(400, "Enter your iRobot password.", "password_required")
        account = await cloud_login(cfg["email"], password, cfg["country"])
        if cfg["blid"] not in account.robots:
            fail(409, "This account no longer has the robot you set up.", "account_robot_gone")
        set_password(cfg["email"], password)
        await ctx.stop_robot()
        await ctx.start_robot()
        return web.json_response({"ok": True})

    async def post_forget(request):
        body = await _json(request)
        key = _client_key(request)
        if ctx.limiter.blocked(key):
            fail(429, "Too many attempts. Wait a minute.", "rate_limited")
        if not auth.verify_code(str(body.get("code") or ""), cfg["access"]):
            ctx.limiter.fail(key)
            fail(401, "The access code is not right.", "access_code_wrong")
        ctx.limiter.reset(key)
        await ctx.stop_robot()
        forget_password(cfg["email"])
        cfg.update({"email": "", "country": "", "blid": "", "robot_name": "", "robot_sku": "",
                    "access": None, "session_secret": "", "empty_bin_room": None, "features": {}})
        cfg.save()
        ctx.begin_setup()
        resp = web.json_response({"ok": True})
        resp.del_cookie(auth.COOKIE, path="/")
        return resp

    async def post_notify_test(_):
        sn.event("info", "Test notification from Dustboard", True, kind="test", key="test_notification")
        return web.json_response({"ok": True})

    async def get_about(_):
        state = ctx.sn.snapshot() if ctx.sn else {}
        events = [f"{time.strftime('%H:%M:%S', time.localtime(e['t']))} [{e['level']}] {e['text']}"
                  for e in list(ctx.sn.events)[:20]] if ctx.sn else []
        diag = "\n".join([
            f"Dustboard {__version__}", f"Python {platform.python_version()} on {platform.system()} {platform.machine()}",
            f"Robot model {cfg.get('robot_sku') or 'unknown'}",
            f"Connected {state.get('connected')}  Robot online {state.get('robotOnline')}",
            f"Phase {state.get('phase')}  Battery {state.get('battery')}", "Recent events:", *events])
        return web.json_response({"version": __version__, "diagnostics": diag})

    async def index(_):
        return page("index.html")

    async def get_state(_):
        return web.json_response(sn.snapshot())

    async def post_cmd(request):
        name = request.match_info["name"]
        if name not in COMMANDS:
            raise web.HTTPNotFound(text="unknown command")
        initiator = request.query.get("initiator", "localApp")
        if initiator not in ("localApp", "rmtApp"):
            raise web.HTTPBadRequest(text="initiator must be localApp or rmtApp")
        return web.json_response({"ok": await sn.command(name, initiator)})

    async def post_upstairs(request):
        try:
            body = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="expected JSON")
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected JSON object")
        on = bool(body.get("on"))
        try:
            up_map = next((m for m in sn.maps if m.get("hasDock") is False and m["rooms"]), None)
            if on and body.get("start") and up_map:
                # the floor without a base: clean all its rooms (also turns upstairs mode on)
                await sn.clean_rooms(up_map["id"], [r["id"] for r in up_map["rooms"]])
            elif on and body.get("start"):
                await sn.command("start")  # raises 503 if not connected; mode stays as it was
                sn.set_upstairs(on)
            elif not (on and sn.upstairs):
                sn.set_upstairs(on)
        finally:
            sn.broadcast()
        return web.json_response({"upstairs": sn.upstairs})

    async def post_empty_bin(_):
        return web.json_response({"ok": await sn.empty_bin(), "room": sn.cfg["empty_bin_room"].get("room")})

    async def post_clean(request):
        body = await request.json()
        ok = await sn.clean_rooms(str(body.get("map") or ""), list(body.get("rooms") or []))
        return web.json_response({"ok": ok})

    async def get_history(request):
        try:
            limit = max(1, min(60, int(request.query.get("limit", "0") or 0)))
        except ValueError:
            raise web.HTTPBadRequest(text="limit must be a number")
        try:
            if request.query.get("limit"):
                return web.json_response((await sn.history_long(90))[:limit])
            return web.json_response(await sn.history())
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"History unavailable: {exc}")

    async def get_error_help(request):
        """iRobot's own error text in the browser's language (the state snapshot only carries the English one)."""
        try:
            code = int(request.query.get("code", ""))
        except ValueError:
            fail(400, "code must be a number")
        lang = request.query.get("lang", "en")
        if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?", lang):
            lang = "en"
        return web.json_response(error_help(code, None, lang) or {})

    async def post_setting(request):
        body = await request.json()
        return web.json_response({"ok": await sn.change_setting(str(body.get("key")), body.get("value"))})

    async def get_schedules(_):
        return web.json_response(await sn.schedules())

    async def post_schedule_new(request):
        return web.json_response(await sn.create_schedule(await _json(request)))

    async def delete_schedule(request):
        return web.json_response(await sn.delete_schedule(request.match_info["id"]))

    async def post_schedule(request):
        body = await request.json()
        return web.json_response(await sn.update_schedule(
            request.match_info["id"], body.get("enabled"), body.get("days"), body.get("time")))

    async def get_map(request):
        geo = sn.map_geometry(request.match_info["id"])
        if geo is None:
            raise web.HTTPNotFound(text="No geometry for this map")
        return web.json_response(geo)

    async def post_refresh(_):
        if not await sn.refresh():
            raise web.HTTPServiceUnavailable(text="Could not read robot state")
        return web.json_response(sn.snapshot())

    async def events(request):
        cookie = request.cookies.get(auth.COOKIE)

        def still_signed_in() -> bool:
            cfg.refresh_access()  # a reset-code run in another process; an idle stream makes no request that would load it
            return auth.cookie_valid(cfg["session_secret"], cookie)

        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        await resp.prepare(request)
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        sn.listeners.add(q)
        try:
            await resp.write(f"data: {json.dumps({'type': 'state', 'state': sn.snapshot()})}\n\n".encode())
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=25)
                    if not still_signed_in():
                        break
                    await resp.write(f"data: {json.dumps(msg)}\n\n".encode())
                except asyncio.TimeoutError:
                    if not still_signed_in():
                        break
                    await resp.write(b": ping\n\n")
        except ConnectionResetError:
            pass
        finally:
            sn.listeners.discard(q)
        return resp

    app.router.add_get("/", index)
    app.router.add_get("/login", login_page)
    app.router.add_post("/api/login", post_login)
    app.router.add_post("/api/logout", post_logout)
    app.router.add_get("/setup", setup_page)
    app.router.add_post("/api/setup/unlock", setup_unlock)
    app.router.add_post("/api/setup/login", setup_login)
    app.router.add_post("/api/setup/finish", setup_finish)
    app.router.add_get("/api/config", get_config)
    app.router.add_patch("/api/config", patch_config)
    app.router.add_post("/api/access", post_access)
    app.router.add_post("/api/connection", post_connection)
    app.router.add_post("/api/connection/forget", post_forget)
    app.router.add_post("/api/notify/test", post_notify_test)
    app.router.add_get("/api/about", get_about)
    async def features_js(_):
        parts = [f"/* {f.name} */\n{f.read_text()}" for f in sorted((STATIC / "features").glob("*.js"))]
        return web.Response(text="\n".join(parts), content_type="application/javascript", headers={"Cache-Control": "no-cache"})

    async def logo(_):
        return page("logo.svg")

    async def theme(_):
        return page("theme.css")

    async def dust_js(_):
        return page("dust.js")

    load_i18n_tables()                              # a broken English table stops Dustboard at startup, with a clear message

    async def i18n_js(_):
        """The helper plus every language table in static/i18n/*.json, in one script (so a language is one dropped-in file)."""
        blob = json.dumps(load_i18n_tables(), ensure_ascii=False).replace("</", "<\\/")
        text = (STATIC / "i18n.js").read_text(encoding="utf-8").replace("/*TABLES*/{}", blob, 1)
        return web.Response(text=text, content_type="application/javascript", headers={"Cache-Control": "no-cache"})

    app.router.add_get("/features.js", features_js)
    app.router.add_get("/i18n.js", i18n_js)
    app.router.add_get("/logo.svg", logo)
    app.router.add_get("/theme.css", theme)
    app.router.add_get("/dust.js", dust_js)
    app.router.add_static("/fonts/", STATIC / "fonts")  # public font files, no secrets
    app.router.add_get("/api/state", get_state)
    app.router.add_post("/api/cmd/{name}", post_cmd)
    app.router.add_post("/api/upstairs", post_upstairs)
    app.router.add_post("/api/emptybin", post_empty_bin)
    app.router.add_post("/api/refresh", post_refresh)
    app.router.add_post("/api/clean", post_clean)
    app.router.add_post("/api/setting", post_setting)
    app.router.add_get("/api/schedules", get_schedules)
    app.router.add_post("/api/schedule/{id}", post_schedule)
    app.router.add_post("/api/schedules", post_schedule_new)
    app.router.add_delete("/api/schedule/{id}", delete_schedule)
    app.router.add_get("/api/map/{id}", get_map)
    app.router.add_get("/api/history", get_history)
    app.router.add_get("/api/error-help", get_error_help)
    app.router.add_get("/api/events", events)

    async def on_startup(_):
        ctx.http = aiohttp.ClientSession()
        if cfg.configured:
            await ctx.start_robot()
        else:
            ctx.begin_setup()

    async def on_cleanup(_):
        await ctx.stop_robot()
        if ctx.http:
            await ctx.http.close()

    for feature in ctx.features:
        routes = getattr(feature, "routes", None)
        for method, path, handler in (routes(ctx) if routes else []):
            app.router.add_route(method, path, handler)

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def lan_ip() -> str:
    """The address other devices on the network can use. UDP connect() sends no packets."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.254.254.254", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def generate_code() -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))


def reset_code(generate: bool) -> None:
    """Sets a new access code. Needs access to this computer's files, which is the proof of ownership."""
    import getpass

    cfg = load_config()
    if not cfg.configured:
        raise SystemExit("Dustboard is not set up yet. Start it and open the address to run the setup wizard.")
    if generate:
        code = generate_code()
    else:
        code = getpass.getpass("New access code (8 or more characters): ")
        problem = auth.check_code_strength(code)
        if problem:
            raise SystemExit(problem)
        if getpass.getpass("Repeat the code: ") != code:
            raise SystemExit("The two codes do not match.")
    cfg["access"] = auth.hash_code(code)
    cfg["session_secret"] = auth.new_secret()          # signs every device out
    rotated = auth.rotate_hook_token(cfg)
    cfg.save()
    if generate:
        print(f"New access code: {code}")
    print("Access code changed and all devices signed out. A running Dustboard picks it up right away.")
    if rotated:
        print("The webhook token was replaced as well; copy the new address from Settings, Webhook.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="dustboard", description="Unofficial dashboard for iRobot Roomba robots.")
    parser.add_argument("--version", action="version", version=f"dustboard {__version__}")
    parser.add_argument("--demo", action="store_true", help="try the dashboard with a simulated robot (no account, nothing real)")
    parser.add_argument("--port", type=int, default=None, help="port for --demo (default 8800)")
    sub = parser.add_subparsers(dest="command")
    rc = sub.add_parser("reset-code", help="Set a new access code (run this on the computer where Dustboard is installed)")
    rc.add_argument("--generate", action="store_true", help="make a random code and print it, instead of asking for one")
    sv = sub.add_parser("service", help="Start Dustboard at login and keep it running (macOS launchd, Linux systemd)")
    sv.add_argument("action", choices=["install", "uninstall", "status"])
    sv.add_argument("--lan", action="store_true", help="also answer other devices on your network (phone, tablet)")
    mbp = sub.add_parser("menubar", help="Robot status and Clean, Dock, Find, Pause in the macOS menu bar (needs the menubar extra)")
    mbp.add_argument("--url", help="where Dustboard runs (default: from your settings, normally http://127.0.0.1:8799)")
    mbp.add_argument("--logout", action="store_true", help="forget the saved sign-in for this address (Keychain entry) and exit")
    mbp.add_argument("--allow-http", action="store_true", help="allow plain http:// to another computer (not recommended)")
    mbp.add_argument("--install-login-item", action="store_true", help="start the helper when you log in (launchd agent)")
    mbp.add_argument("--remove-login-item", action="store_true", help="stop starting the helper at login")
    args = parser.parse_args()
    if args.demo:
        if args.command:
            raise SystemExit("--demo cannot be combined with a command.")
        from . import demo
        demo.run(args.port or demo.DEFAULT_PORT)
        return
    if args.port is not None:
        raise SystemExit("--port is only for --demo. Set the port of a normal run with DUSTBOARD_PORT.")
    if args.command == "menubar":
        from . import menubar
        if args.remove_login_item:
            print(menubar.remove_login_item())
            return
        try:
            url = menubar.check_url(args.url or menubar.default_url(), args.allow_http or args.logout)   # logout sends nothing
        except ValueError as exc:
            raise SystemExit(str(exc))
        if args.logout:
            store = menubar.KeychainStore(url)
            result = store.clear()
            if result == "failed":
                raise SystemExit(f"Could not remove the saved sign-in for {store.account}. Delete 'dustboard-menubar' in Keychain Access.")
            print(f"Forgot the saved sign-in for {store.account}." if result == "removed" else f"No saved sign-in for {store.account}.",
                  "A helper that is already running keeps its session until you restart it (or use Sign out in its menu).")
            return
        if args.install_login_item:
            print(menubar.install_login_item(url, args.allow_http))
            return
        if sys.platform != "darwin":
            raise SystemExit("The menu-bar helper only works on macOS.")
        try:
            import rumps  # noqa: F401

            from . import menubar_app
        except ImportError:
            raise SystemExit('The menu-bar helper needs an extra package. Install it with:  pip install "dustboard[menubar]"')
        menubar_app.run(url)
        return
    if args.command == "reset-code":
        reset_code(args.generate)
        return
    if args.command == "service":
        from . import service
        print({"install": lambda: service.install(args.lan), "uninstall": service.uninstall, "status": service.status}[args.action]())
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    cfg = load_config()
    ctx = Context(cfg)
    host, port = cfg["host"], cfg["port"]
    shown = lan_ip() if host == "0.0.0.0" else ("localhost" if host in ("127.0.0.1", "::1") else host)
    print(f"\n  Dustboard {__version__}:  http://{shown}:{port}/   (settings in {home()})\n", flush=True)
    web.run_app(make_app(ctx), host=host, port=port, print=None, shutdown_timeout=3)  # open browser streams must not hold up a restart
    if ctx.restart:                                # everything is closed again; run the (newly installed) code in this same process
        os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])


if __name__ == "__main__":
    main()
