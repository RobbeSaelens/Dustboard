"""Access control: one access code, a signed login cookie, and a login rate limit.

The access code is stored only as a scrypt hash. A successful login sets a signed,
HttpOnly, SameSite=Strict cookie, so no secret sits in the URL. The cookie is signed
with config["session_secret"]; changing the access code makes a new secret, which logs
every device out.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import deque

from aiohttp import web

COOKIE = "dustboard_session"
SESSION_SECONDS = 30 * 24 * 3600
MIN_CODE_LENGTH = 8
LOGIN_FAILS = 5          # per address, per window
LOGIN_WINDOW = 60

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_code(code: str) -> dict[str, str]:
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "hash": hashlib.scrypt(code.encode(), salt=salt, **_SCRYPT).hex()}


def verify_code(code: str, stored: dict | None) -> bool:
    if not code or not stored:
        return False
    try:
        salt = bytes.fromhex(stored["salt"])
        want = bytes.fromhex(stored["hash"])
    except (KeyError, ValueError, TypeError):
        return False
    got = hashlib.scrypt(code.encode(), salt=salt, **_SCRYPT)
    return hmac.compare_digest(got, want)


def code_problem(code: str) -> tuple[str, str, dict[str, int] | None] | None:
    """What is wrong with a new access code as (English message, stable error code, message args), or None."""
    if len(code) < MIN_CODE_LENGTH:
        return f"Use at least {MIN_CODE_LENGTH} characters.", "code_too_short", {"min": MIN_CODE_LENGTH}
    if len(set(code)) < 4:
        return "Use a code with more variety.", "code_low_variety", None
    return None


def check_code_strength(code: str) -> str | None:
    problem = code_problem(code)
    return problem[0] if problem else None


def rotate_hook_token(cfg) -> bool:
    """A changed access code also replaces the webhook token (if one is set), so whoever copied the old address loses it."""
    box = cfg.get("features", {}).get("hooks")
    if isinstance(box, dict) and box.get("token"):
        box["token"] = secrets.token_urlsafe(24)
        return True
    return False


def new_secret() -> str:
    return secrets.token_hex(32)


def _sign(secret: str, payload: str) -> str:
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_cookie(secret: str, now: float | None = None) -> str:
    payload = f"{int(now or time.time())}.{secrets.token_hex(8)}"
    return f"{payload}.{_sign(secret, payload)}"


def cookie_valid(secret: str, value: str | None, now: float | None = None) -> bool:
    if not secret or not value:
        return False
    try:
        issued, nonce, sig = value.split(".")
        issued_at = int(issued)
    except ValueError:
        return False
    if not hmac.compare_digest(sig, _sign(secret, f"{issued}.{nonce}")):
        return False
    return 0 <= (now or time.time()) - issued_at < SESSION_SECONDS


def set_login_cookie(request: web.Request, response: web.StreamResponse, secret: str) -> None:
    https = request.secure or request.headers.get("X-Forwarded-Proto") == "https"
    response.set_cookie(COOKIE, make_cookie(secret), max_age=SESSION_SECONDS, httponly=True,
                        samesite="Strict", secure=https, path="/")


class RateLimiter:
    """Counts failed attempts per key (an IP address) inside a sliding window."""

    def __init__(self, limit: int = LOGIN_FAILS, window: float = LOGIN_WINDOW, total_limit: int | None = None):
        self.limit, self.window = limit, window
        # Across all keys: a local process can rotate the (forwarded) address it claims, so one bucket per address
        # alone would not slow it down. Normal use never comes near this.
        self.total_limit = total_limit if total_limit is not None else limit * 6
        self._fails: dict[str, deque] = {}
        self._all: deque = deque()

    def _prune(self, key: str, now: float) -> deque:
        q = self._fails.get(key)
        if q is None:
            return deque()                 # asking about an unknown key must not store it
        while q and now - q[0] > self.window:
            q.popleft()
        if not q:
            del self._fails[key]
            return deque()
        return q

    def blocked(self, key: str, now: float | None = None) -> bool:
        now = now or time.time()
        while self._all and now - self._all[0] > self.window:
            self._all.popleft()
        return len(self._prune(key, now)) >= self.limit or len(self._all) >= self.total_limit

    def fail(self, key: str, now: float | None = None) -> None:
        now = now or time.time()
        self._fails.setdefault(key, deque()).append(now)
        self._prune(key, now)
        self._all.append(now)

    def reset(self, key: str) -> None:
        self._fails.pop(key, None)


def same_origin(request: web.Request) -> bool:
    """Cross-site writes carry another site's Origin. Requests with no Origin (curl, scripts) pass
    here but still need a valid cookie."""
    origin = request.headers.get("Origin")
    if not origin:
        return True
    host = origin.split("://", 1)[-1].rstrip("/")
    return host == request.host
