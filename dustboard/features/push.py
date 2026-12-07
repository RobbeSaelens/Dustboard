"""Web Push notifications (optional). Needs the extra:  pip install "dustboard[push]"  (pywebpush).

Without pywebpush, GET /api/push/status says so and nothing else happens. The VAPID key pair is made once and kept in the
feature's part of the config; the private key is never returned by any endpoint and never logged.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlparse

from aiohttp import web

log = logging.getLogger("dustboard")

try:                                                    # optional dependency
    from pywebpush import WebPushException, webpush
    IMPORT_ERROR = ""
except Exception as exc:                                # missing, or broken on this platform
    webpush = None
    WebPushException = Exception                        # type: ignore[assignment,misc]
    IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

MAX_SUBSCRIPTIONS = 20
GONE = (404, 410)
CONTACT = "mailto:dustboard@example.com"


def defaults() -> dict[str, Any]:                         # fresh lists each time, never shared between configs
    return {"vapid_private": "", "vapid_public": "", "contact": CONTACT, "subscriptions": []}


_lock = threading.Lock()                                # config edits from the sender threads and the web handlers
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="dustboard-push")


def available() -> bool:
    return webpush is not None


def unavailable_reason() -> str:
    return ("Push needs the optional pywebpush package. Install it with: pip install \"dustboard[push]\""
            + (f" ({IMPORT_ERROR})" if IMPORT_ERROR else ""))


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _generate_keys() -> tuple[str, str]:
    """A new VAPID pair as (private, public): both URL-safe base64, the public one in the form browsers expect."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    private = _b64(key.private_numbers().private_value.to_bytes(32, "big"))
    public = _b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    return private, public


def settings(ctx) -> dict[str, Any]:
    box = ctx.cfg.feature("push", defaults())
    if available() and not (box["vapid_private"] and box["vapid_public"]):
        with _lock:
            if not (box["vapid_private"] and box["vapid_public"]):
                box["vapid_private"], box["vapid_public"] = _generate_keys()
                ctx.cfg.save()
    return box


def _json(data: Any, status: int = 200) -> web.Response:
    return web.json_response(data, status=status)


def _problem(status: int, message: str) -> web.Response:
    return _json({"error": message}, status)


def is_https(request: web.Request) -> bool:
    return request.scheme == "https" or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"


def clean_subscription(body: Any) -> dict[str, Any] | None:
    """The subscription from the browser, cut down to what we use, or None when it is not a real one."""
    if not isinstance(body, dict):
        return None
    endpoint, keys = body.get("endpoint"), body.get("keys")
    if not isinstance(endpoint, str) or not isinstance(keys, dict) or len(endpoint) > 2048:
        return None
    p256dh, auth = keys.get("p256dh"), keys.get("auth")
    if not (isinstance(p256dh, str) and isinstance(auth, str) and 0 < len(p256dh) <= 256 and 0 < len(auth) <= 256):
        return None
    try:
        url = urlparse(endpoint)
        host = url.hostname or ""
    except ValueError:
        return None
    if url.scheme != "https" or not host or host == "localhost" or host.endswith(".localhost"):
        return None
    if not _is_push_service(host):
        return None                                     # only the browsers' own push services, never an address on our network
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com")
PUSH_SUFFIXES = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")


def _is_push_service(host: str) -> bool:
    host = host.lower().rstrip(".")
    return host in PUSH_HOSTS or host.endswith(PUSH_SUFFIXES)


def _send_one(sub: dict[str, Any], payload: str, box: dict[str, Any]) -> bool | None:
    """True when delivered, False when the push service says the subscription is gone, None on any other failure."""
    try:
        webpush(subscription_info=sub, data=payload, vapid_private_key=box["vapid_private"],
                vapid_claims={"sub": box.get("contact") or CONTACT}, ttl=3600, timeout=10)
        return True
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in GONE:
            return False
        log.warning("push to %s failed (%s)", urlparse(sub["endpoint"]).hostname, status or type(exc).__name__)
    except Exception as exc:
        log.warning("push failed (%s)", type(exc).__name__)
    return None


def send_all(ctx, title: str, body: str) -> int:
    """Sends to every subscription, drops the gone ones, never raises. Returns how many were delivered to the push service."""
    try:
        if not available():
            return 0
        box = settings(ctx)
        subs = list(box["subscriptions"])
        if not subs:
            return 0
        payload = json.dumps({"title": title, "body": body})
        sent, gone = 0, []
        for sub in subs:
            result = _send_one(sub, payload, box)
            if result:
                sent += 1
            elif result is False:
                gone.append(sub["endpoint"])
        if gone:
            with _lock:
                box["subscriptions"] = [s for s in box["subscriptions"] if s["endpoint"] not in gone]
                ctx.cfg.save()
        return sent
    except Exception:
        log.exception("push sending failed")
        return 0


def on_robot(ctx, sn) -> None:
    if not available():
        return

    def listener(kind: str, data: Any) -> None:
        allows = getattr(sn, "_gate_allows", None)
        if allows is not None and kind == "event" and isinstance(data, dict) and not allows(data):
            return                                      # same quiet hours and event switches as the other channels
        if kind == "event" and isinstance(data, dict) and data.get("notify") and ctx.cfg.feature("push", defaults())["subscriptions"]:
            _pool.submit(send_all, ctx, "Dustboard", str(data.get("text", "")))

    sn.subscribe(listener)


def routes(ctx):
    async def status(request: web.Request) -> web.Response:
        if not available():
            return _json({"available": False, "reason": unavailable_reason()})
        box = settings(ctx)
        return _json({"available": True, "https": is_https(request), "subscribed_count": len(box["subscriptions"]),
                      "public_key": box["vapid_public"]})

    async def subscribe(request: web.Request) -> web.Response:
        if not available():
            return _problem(503, unavailable_reason())
        try:
            sub = clean_subscription(await request.json())
        except Exception:
            sub = None
        if sub is None:
            return _problem(400, "That is not a valid push subscription.")
        box = settings(ctx)
        with _lock:
            others = [s for s in box["subscriptions"] if s["endpoint"] != sub["endpoint"]]
            if len(others) >= MAX_SUBSCRIPTIONS:
                return _problem(409, f"At most {MAX_SUBSCRIPTIONS} devices can get push. Remove one first.")
            box["subscriptions"] = others + [sub]
            ctx.cfg.save()
        return _json({"ok": True, "subscribed_count": len(box["subscriptions"])})

    async def unsubscribe(request: web.Request) -> web.Response:
        if not available():
            return _problem(503, unavailable_reason())
        try:
            body = await request.json()
            endpoint = body.get("endpoint")
        except Exception:
            endpoint = None
        if not isinstance(endpoint, str):
            return _problem(400, "Say which device to remove.")
        box = settings(ctx)
        with _lock:
            box["subscriptions"] = [s for s in box["subscriptions"] if s["endpoint"] != endpoint]
            ctx.cfg.save()
        return _json({"ok": True, "subscribed_count": len(box["subscriptions"])})

    async def test(request: web.Request) -> web.Response:
        if not available():
            return _problem(503, unavailable_reason())
        if not settings(ctx)["subscriptions"]:
            return _problem(409, "No device is subscribed yet.")
        sent = await asyncio.get_running_loop().run_in_executor(_pool, send_all, ctx, "Dustboard", "Test notification. Push works.")
        return _json({"ok": True, "sent": sent})

    return [("GET", "/api/push/status", status), ("POST", "/api/push/subscribe", subscribe),
            ("POST", "/api/push/unsubscribe", unsubscribe), ("POST", "/api/push/test", test)]
