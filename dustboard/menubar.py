"""Logic of the optional macOS menu-bar helper (`dustboard menubar`): no GUI code in here.

The helper talks to a Dustboard that is already running, over its normal HTTP API. It signs in
once with the access code; the signed session cookie it gets back is kept in the macOS Keychain
(never in a file). The window code lives in `menubar_app.py` and needs the `rumps` package
(`pip install "dustboard[menubar]"`); this module imports only the standard library and keyring,
so Dustboard itself never loads any menu-bar code unless you start the helper.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import os
import plistlib
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Protocol

from .auth import COOKIE
from .config import DEFAULTS, home

KEYCHAIN_SERVICE = "dustboard-menubar"
LOGIN_LABEL = "io.github.robbesaelens.dustboard.menubar"
COMMANDS = ("start", "pause", "resume", "dock", "find")   # the only things the helper can ever send
DEFAULT_URL = f"http://127.0.0.1:{DEFAULTS['port']}"
TIMEOUT = 8.0


class AuthRequired(Exception):
    """No session yet, or Dustboard no longer accepts it (new access code, 30 days passed)."""


class LoginRefused(Exception):
    """The access code was wrong, or too many wrong tries."""


class Unreachable(Exception):
    """Dustboard is not running there, or answered with something unexpected."""


# ---------------- where the Dustboard lives ----------------
def default_url() -> str:
    """DUSTBOARD_URL, else host and port from the settings file (read only, never written) and the
    DUSTBOARD_HOST / DUSTBOARD_PORT overrides, else http://127.0.0.1:8799."""
    if os.environ.get("DUSTBOARD_URL"):
        return os.environ["DUSTBOARD_URL"].rstrip("/")
    host, port = DEFAULTS["host"], DEFAULTS["port"]
    try:
        saved = json.loads((home() / "config.json").read_text())
        host, port = saved.get("host") or host, saved.get("port") or port
    except (OSError, ValueError, AttributeError):
        pass
    host = os.environ.get("DUSTBOARD_HOST") or host
    port = os.environ.get("DUSTBOARD_PORT") or port
    if host in ("0.0.0.0", "", "::"):
        host = "127.0.0.1"
    return f"http://{f'[{host}]' if ':' in host else host}:{port}"


def check_url(url: str, allow_http: bool = False) -> str:
    """The address the access code and session cookie are sent to. Only http(s) with a host and no user:password;
    plain http only to this computer (127.0.0.0/8, ::1, localhost) unless allow_http. Returns it without a trailing slash."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise ValueError(f"{url!r} is not a valid address") from None
    if parts.scheme not in ("http", "https") or not host:
        raise ValueError(f"{url!r} is not an http:// or https:// address with a host name")
    if parts.username or parts.password:
        raise ValueError("Leave the user name and password out of the address")
    if parts.scheme == "http" and not allow_http and not _is_loopback(host):
        raise ValueError(
            f"Refusing to send your access code over plain http to {host}: anyone on the network could read it. "
            "Use Dustboard's https address (for example Tailscale serve), or pass --allow-http if you trust the network.")
    return url.strip().rstrip("/")


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost" or host.lower().endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# ---------------- session storage ----------------
class SessionStore(Protocol):
    def load(self) -> str | None: ...
    def save(self, cookie: str) -> None: ...
    def clear(self) -> None: ...


class KeychainStore:
    """The session cookie in the macOS Keychain, one entry per Dustboard address. The macOS backend is used
    explicitly, whatever keyring is configured to do, so the cookie can never end up in a plain file. Anywhere else
    (and when the Keychain refuses) it lives in memory only: you sign in again next start. The Keychain is read once and
    then served from memory, so a running helper never asks it again; a sign-out from another process applies at next start."""

    def __init__(self, base_url: str, keyring_module: Any = None):
        self.account = base_url
        if keyring_module is None and sys.platform == "darwin":
            try:
                from keyring.backends.macOS import Keyring as MacKeyring

                keyring_module = _Backend(MacKeyring())
            except Exception:
                keyring_module = None
        self._kr = keyring_module
        self._cache: str | None = None
        self._loaded = False

    def load(self) -> str | None:
        if not self._loaded:
            self._loaded = True
            try:
                self._cache = (self._kr.get_password(KEYCHAIN_SERVICE, self.account) if self._kr else None) or None
            except Exception:
                self._cache = None
        return self._cache

    def save(self, cookie: str) -> None:
        self._loaded, self._cache = True, cookie
        try:
            if self._kr:
                self._kr.set_password(KEYCHAIN_SERVICE, self.account, cookie)
        except Exception:
            pass

    def clear(self) -> bool:
        """True when nothing is left in the Keychain for this address (also when there was nothing)."""
        self._loaded, self._cache = True, None
        if not self._kr:
            return True
        try:
            if self._kr.get_password(KEYCHAIN_SERVICE, self.account) is None:
                return True
            self._kr.delete_password(KEYCHAIN_SERVICE, self.account)
            return self._kr.get_password(KEYCHAIN_SERVICE, self.account) is None
        except Exception:
            return False


class _Backend:
    """keyring's module-level functions call the configured backend; this calls one backend directly."""

    def __init__(self, backend):
        self._b = backend

    def get_password(self, service, account):
        return self._b.get_password(service, account)

    def set_password(self, service, account, value):
        self._b.set_password(service, account, value)

    def delete_password(self, service, account):
        self._b.delete_password(service, account)


# ---------------- HTTP client ----------------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _error_text(payload: Any) -> str:
    """Only the server's own short `error` message is shown to the user, never a raw body."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return "Code refused"
    text = payload.get("error") if isinstance(payload, dict) else None
    return text.strip()[:200] if isinstance(text, str) and text.strip() else "Code refused"


def _http_problem(status: int) -> str:
    return {
        503: "Dustboard is not set up yet, or not ready (HTTP 503)",
        404: "That address is not a Dustboard (HTTP 404). Check --url",
        502: "A proxy in front of Dustboard cannot reach it (HTTP 502)",
        500: "Dustboard hit an error (HTTP 500). See its log",
    }.get(status, f"Dustboard answered HTTP {status}")


class DustboardClient:
    def __init__(self, base_url: str, store: SessionStore, timeout: float = TIMEOUT):
        self.base_url = base_url.rstrip("/")
        self.store = store
        self.timeout = timeout
        # No proxy, ever: urllib would otherwise send the access code and cookie to an http_proxy / system proxy, even for 127.0.0.1.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)

    def _call(self, method: str, path: str, body: dict | None = None, cookie: str | None = None) -> tuple[Any, Any]:
        data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        if cookie:
            req.add_header("Cookie", f"{COOKIE}={cookie}")
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, (json.loads(resp.read() or b"null"), resp.headers)
        except urllib.error.HTTPError as exc:
            return exc.code, (exc.read().decode("utf-8", "replace"), exc.headers)
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
            raise Unreachable(f"Dustboard does not answer at {self.base_url} ({exc})") from exc

    def _authed(self, method: str, path: str) -> Any:
        cookie = self.store.load()
        if not cookie:
            raise AuthRequired()
        status, (payload, _) = self._call(method, path, cookie=cookie)
        if status in (401, 302, 303):
            self.store.clear()
            raise AuthRequired()
        if status != 200:
            raise Unreachable(_http_problem(status))
        if not isinstance(payload, dict):
            raise Unreachable("Dustboard sent an answer the helper does not understand")
        return payload

    @property
    def signed_in(self) -> bool:
        return bool(self.store.load())

    def login(self, code: str) -> None:
        status, (payload, headers) = self._call("POST", "/api/login", {"code": code})
        if status in (401, 429):
            raise LoginRefused(_error_text(payload))
        if status != 200:
            raise Unreachable(_http_problem(status))
        jar = SimpleCookie()
        for line in headers.get_all("Set-Cookie") or []:
            jar.load(line)
        if COOKIE not in jar:
            raise Unreachable("Dustboard did not return a session")
        self.store.save(jar[COOKIE].value)

    def logout(self) -> bool:
        return self.store.clear()

    def state(self) -> dict[str, Any]:
        return self._authed("GET", "/api/state")

    def command(self, name: str) -> bool:
        if name not in COMMANDS:
            raise ValueError(f"unknown command {name!r}")
        return bool(self._authed("POST", f"/api/cmd/{name}").get("ok"))


# ---------------- state to menu ----------------
IDLE_PHASES = {"charge", "stop", None, ""}   # "stop" is paused or finished; Clean starts again from here
GOING_HOME = {"hmMidMsn", "hmPostMsn", "hmUsrDock", "hmUsrChrg"}
ICONS = {"run": "▶", "charge": "⚡", "evac": "⚡", "stuck": "⚠", "stop": "⏸", "chargingerror": "⚠", "chgerr": "⚠"}


def title_for(state: dict[str, Any] | None, error: str | None = None) -> str:
    """Short text beside the status-bar icon: phase symbol and battery, e.g. '▶ 87%'."""
    if error == "auth":
        return "🔒"
    if state is None or error:
        return "—"
    if not state.get("connected"):
        return "⦸"
    battery = state.get("battery")
    phase = state.get("phase")
    icon = "⚠" if state.get("error") else ICONS.get(phase, "⌂" if phase in GOING_HOME else "·")
    return f"{icon} {battery}%" if isinstance(battery, (int, float)) else icon


def status_lines(state: dict[str, Any] | None, error: str | None = None) -> list[str]:
    """Read-only lines at the top of the menu."""
    if error == "auth":
        return ["Not signed in"]
    if error:
        return [error]
    if state is None:
        return ["Waiting for Dustboard…"]
    if not state.get("connected"):
        return [f"{state.get('name') or 'Robot'}: no cloud connection"]
    lines = [f"{state.get('name') or 'Robot'}: {state.get('phaseText') or 'Unknown'}"]
    if isinstance(state.get("battery"), (int, float)):
        lines.append(f"Battery {state['battery']}%")
    if state.get("error") and state.get("errorTitle"):
        lines.append(f"Error: {state['errorTitle']}")
    return lines


def pause_command(state: dict[str, Any] | None) -> str:
    """The Pause menu item toggles, like the dashboard button: Resume while the robot is paused."""
    return "resume" if state and state.get("phase") == "stop" and state.get("cycle") not in (None, "none") else "pause"


def available(state: dict[str, Any] | None) -> dict[str, bool]:
    """Which of clean / pause / dock / find make sense now (all off when the robot cannot be reached)."""
    off = {"clean": False, "pause": False, "dock": False, "find": False}
    if not state or not state.get("connected"):
        return off
    phase = state.get("phase")
    paused = pause_command(state) == "resume"
    return {
        "clean": phase in IDLE_PHASES and not paused,
        "pause": phase == "run" or paused,
        "dock": phase in ("run", "stop", "stuck") or phase in GOING_HOME,
        "find": True,
    }


# ---------------- start at login ----------------
def login_item_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LOGIN_LABEL}.plist"


def render_login_item(argv: list[str], env: dict[str, str], log: Path) -> bytes:
    """A launchd agent for the helper. Login Items in System Settings cannot pass arguments, and a bare `dustboard`
    would start a whole second server that fights the real one for the one iRobot connection."""
    plist = {
        "Label": LOGIN_LABEL,
        "ProgramArguments": argv,
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},      # restart after a crash, stay gone after Quit
        "ThrottleInterval": 10,
        "LimitLoadToSessionType": "Aqua",            # only in a logged-in desktop session
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }
    if env:
        plist["EnvironmentVariables"] = env
    return plistlib.dumps(plist)


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, check=False)


def install_login_item(url: str, run=_run) -> str:
    if sys.platform != "darwin":
        raise SystemExit("The menu-bar helper only works on macOS.")
    argv = [sys.executable, "-m", "dustboard", "menubar", "--url", url]
    env = {"DUSTBOARD_HOME": os.environ["DUSTBOARD_HOME"]} if os.environ.get("DUSTBOARD_HOME") else {}
    path = login_item_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    home().mkdir(parents=True, exist_ok=True)
    path.write_bytes(render_login_item(argv, env, home() / "dustboard-menubar.log"))
    domain = f"gui/{os.getuid()}"
    run(["launchctl", "bootout", f"{domain}/{LOGIN_LABEL}"])        # replace an older copy; fine if none
    done = run(["launchctl", "bootstrap", domain, str(path)])
    if done.returncode:
        raise SystemExit(f"launchctl could not start it: {(done.stderr or done.stdout).strip()}")
    return f"Installed. The menu-bar helper now starts when you log in.\nService file: {path}\nLog: {home() / 'dustboard-menubar.log'}"


def remove_login_item(run=_run) -> str:
    if sys.platform != "darwin":
        raise SystemExit("The menu-bar helper only works on macOS.")
    path = login_item_path()
    run(["launchctl", "bootout", f"gui/{os.getuid()}/{LOGIN_LABEL}"])
    if not path.exists():
        return "Nothing to remove: the helper was not set to start at login."
    path.unlink()
    return "Removed. The menu-bar helper no longer starts at login."
