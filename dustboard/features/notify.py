"""Notification settings: which events notify, quiet hours, and extra channels (Telegram, Discord).

The built-in channels (desktop notification, ntfy) are filtered through sn.notify_gate. Telegram and Discord are
sent from here. Tokens and webhook URLs are write-only: no endpoint ever returns them.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

import aiohttp
from aiohttp import web

log = logging.getLogger("dustboard")

KINDS = {"done": "A clean finishes", "stuck": "The robot gets stuck", "error": "An error is reported", "bin": "The bin is missing",
         "battery": "The battery is low", "offline": "The robot goes offline", "online": "The robot is back online",
         "started": "A clean starts"}
URGENT = {"stuck", "error", "bin"}
DEFAULTS = {
    "events": {"done": True, "stuck": True, "error": True, "bin": True, "battery": True,
               "offline": True, "online": False, "started": False},
    "quiet": {"enabled": False, "start": "22:00", "end": "07:00", "urgent_ok": True},
    "telegram": {"token": "", "chat_id": ""},
    "discord_url": "",
}
TELEGRAM_TOKEN = re.compile(r"^\d{5,12}:[A-Za-z0-9_-]{30,50}$")
TELEGRAM_CHAT = re.compile(r"^-?\d{1,20}$|^@[A-Za-z0-9_]{4,64}$")
DISCORD_URL = re.compile(r"^https://(?:canary\.|ptb\.)?(?:discord|discordapp)\.com/api/webhooks/\d+/[A-Za-z0-9_-]+$")
CLOCK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def in_quiet(quiet: dict[str, Any], now: datetime | None = None) -> bool:
    """True inside the quiet window (it may cross midnight)."""
    if not quiet.get("enabled"):
        return False
    now = now or datetime.now()
    cur = now.hour * 60 + now.minute
    a = int(quiet["start"][:2]) * 60 + int(quiet["start"][3:])
    b = int(quiet["end"][:2]) * 60 + int(quiet["end"][3:])
    return a <= cur < b if a < b else (cur >= a or cur < b) if a != b else False


def allowed(settings: dict[str, Any], ev: dict[str, Any], now: datetime | None = None) -> bool:
    kind = ev.get("kind", "info")
    if kind == "test":
        return True
    if not settings["events"].get(kind, False):
        return False
    if in_quiet(settings["quiet"], now) and not (settings["quiet"].get("urgent_ok") and kind in URGENT):
        return False
    return True


def validate(body: dict[str, Any]) -> dict[str, Any]:
    """Checks a partial update from the browser; returns what to apply. Raises ValueError with a readable message."""
    out: dict[str, Any] = {}
    if "events" in body:
        ev = body["events"]
        if not isinstance(ev, dict) or set(ev) - set(KINDS) or not all(type(v) is bool for v in ev.values()):
            raise ValueError("events must switch known events on or off")
        out["events"] = ev
    if "quiet" in body:
        q = body["quiet"]
        if (not isinstance(q, dict) or type(q.get("enabled")) is not bool or type(q.get("urgent_ok")) is not bool
                or not CLOCK.match(str(q.get("start"))) or not CLOCK.match(str(q.get("end")))):
            raise ValueError("Quiet hours need on/off, two times as HH:MM, and the urgent switch")
        out["quiet"] = {k: q[k] for k in ("enabled", "start", "end", "urgent_ok")}
    if "telegram" in body:
        t = body["telegram"]
        if not isinstance(t, dict):
            raise ValueError("telegram must be an object")
        token, chat = str(t.get("token") or ""), str(t.get("chat_id") or "")
        if (token and not TELEGRAM_TOKEN.match(token)) or (chat and not TELEGRAM_CHAT.match(chat)):
            raise ValueError("That does not look like a Telegram bot token and chat id")
        out["telegram"] = {"token": token, "chat_id": chat, "clear": bool(t.get("clear"))}
    if "discord_url" in body:
        url = str(body["discord_url"] or "")
        if url and not DISCORD_URL.match(url):
            raise ValueError("That is not a Discord webhook address")
        out["discord_url"] = url
    return out


async def send_extra(session: aiohttp.ClientSession, settings: dict[str, Any], text: str) -> list[str]:
    """Posts to the configured extra channels. Returns the names that failed; never logs a token or URL."""
    failed = []
    tg, discord = settings["telegram"], settings["discord_url"]
    timeout = aiohttp.ClientTimeout(total=10)
    if tg["token"] and tg["chat_id"]:
        try:
            async with session.post(f"https://api.telegram.org/bot{tg['token']}/sendMessage", json={"chat_id": tg["chat_id"], "text": text},
                                    timeout=timeout) as r:
                if r.status >= 300:
                    failed.append(f"telegram ({r.status})")
        except Exception as exc:
            failed.append(f"telegram ({type(exc).__name__})")
    if discord:
        try:
            async with session.post(discord, json={"content": text[:1900], "allowed_mentions": {"parse": []}}, timeout=timeout) as r:
                if r.status >= 300:
                    failed.append(f"discord ({r.status})")
        except Exception as exc:
            failed.append(f"discord ({type(exc).__name__})")
    return failed


def load_settings(cfg: Any) -> dict[str, Any]:
    """The saved settings with every key present."""
    s = cfg.feature("notify")
    for key, default in DEFAULTS.items():
        if key not in s:
            s[key] = {**default} if isinstance(default, dict) else default
    for key, default in DEFAULTS["events"].items():
        s["events"].setdefault(key, default)
    return s


def routes(ctx):
    def public() -> dict[str, Any]:
        s = load_settings(ctx.cfg)
        return {"kinds": KINDS, "events": s["events"], "quiet": s["quiet"],
                "telegram": {"configured": bool(s["telegram"]["token"] and s["telegram"]["chat_id"]), "chat_id": s["telegram"]["chat_id"]},
                "discord": bool(s["discord_url"])}

    async def get_settings(_):
        return web.json_response(public())

    async def put_settings(request):
        body = await request.json()
        try:
            change = validate(body)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
        s = load_settings(ctx.cfg)
        for key in ("events", "quiet"):
            if key in change:
                s[key] = change[key]
        if "telegram" in change:
            t = change["telegram"]
            if t["clear"]:
                s["telegram"] = {"token": "", "chat_id": ""}
            else:    # an empty field keeps what is saved: the page never receives the token back
                s["telegram"] = {"token": t["token"] or s["telegram"]["token"], "chat_id": t["chat_id"] or s["telegram"]["chat_id"]}
        if change.get("discord_url"):
            s["discord_url"] = change["discord_url"]
        if body.get("clear_discord") is True:
            s["discord_url"] = ""
        ctx.cfg.save()
        return web.json_response(public())

    async def test(_):
        failed = await send_extra(ctx.http, load_settings(ctx.cfg), "Test notification from Dustboard")
        return web.json_response({"ok": not failed, "failed": failed})

    return [("GET", "/api/notify/settings", get_settings), ("PUT", "/api/notify/settings", put_settings),
            ("POST", "/api/notify/extra-test", test)]


def on_robot(ctx, sn) -> None:
    sn.notify_gate = lambda ev: allowed(load_settings(ctx.cfg), ev)

    async def send(text: str) -> None:
        failed = await send_extra(ctx.http, load_settings(ctx.cfg), text)
        if failed:
            log.warning("notify: could not reach %s", ", ".join(failed))

    def handle(kind: str, data: Any) -> None:
        if kind != "event" or not data.get("notify") or ctx.http is None:
            return
        s = load_settings(ctx.cfg)
        if (s["telegram"]["token"] or s["discord_url"]) and allowed(s, data):
            sn.spawn(send(data["text"]))

    sn.subscribe(handle)
