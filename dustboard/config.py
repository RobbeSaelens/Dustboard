"""Where Dustboard keeps its settings, and how they are read, checked and saved.

Everything lives in one folder, the "home": DUSTBOARD_HOME, default ~/.config/dustboard
(in Docker: /data). Inside it: config.json (mode 600), password (only when there is no
Keychain), backups/. config.json never leaves the machine and is never sent to the browser.
"""

from __future__ import annotations

import copy
import json
import os
import secrets
import tempfile
from pathlib import Path
from typing import Any

CONFIG_VERSION = 1

DEFAULTS: dict[str, Any] = {
    "version": CONFIG_VERSION,
    "email": "",
    "country": "",
    "blid": "",
    "robot_name": "",
    "robot_sku": "",
    # 127.0.0.1: only this computer. Docker and "reachable from my phone" set 0.0.0.0.
    "host": "127.0.0.1",
    "port": 8799,
    "access": None,            # {"salt": hex, "hash": hex}, see auth.py
    "session_secret": "",      # signs login cookies; changes when the access code changes
    "desktop_notifications": True,
    "ntfy_topic": "",
    "non_stop_min_battery": 25,   # non-stop clean lets the robot go home to charge below this percentage
    "empty_bin_room": None,    # {"map": name, "room": name}, chosen in Settings
    # One sub-dict per feature (presets, hooks, notify, mqtt, push ...). A feature owns its own key and
    # is the only thing that decides what the browser may see of it. Secrets live in here too.
    "features": {},
}

# Settings the browser may change through PATCH /api/config, with the type each must have.
EDITABLE: dict[str, type | tuple] = {
    "desktop_notifications": bool,
    "non_stop_min_battery": int,
    "ntfy_topic": str,
    "empty_bin_room": (dict, type(None)),
}

ENV_OVERRIDES = {"DUSTBOARD_HOST": ("host", str), "DUSTBOARD_PORT": ("port", int)}


def home() -> Path:
    path = Path(os.environ.get("DUSTBOARD_HOME") or Path.home() / ".config" / "dustboard").expanduser()
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


class Config(dict):
    """A dict with a save() that writes atomically and keeps the file private."""

    def __init__(self, path: Path, data: dict[str, Any] | None = None):
        super().__init__(data or {})
        self.path = path
        self._mtime = self._stat()

    def _stat(self) -> int:
        try:
            return self.path.stat().st_mtime_ns
        except OSError:
            return 0

    def refresh_access(self) -> None:
        """Picks up what `dustboard reset-code` wrote while the server runs: access code, session secret, webhook token."""
        now = self._stat()
        if now == self._mtime:
            return
        try:
            fresh = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        self._mtime = now
        for key in ("access", "session_secret"):
            if key in fresh:
                self[key] = fresh[key]
        features = fresh.get("features")
        hooks = features.get("hooks") if isinstance(features, dict) else None
        if isinstance(hooks, dict) and "token" in hooks:
            self.feature("hooks")["token"] = hooks["token"]

    @property
    def configured(self) -> bool:
        return bool(self.get("email") and self.get("blid") and self.get("access"))

    def save(self) -> None:
        self.refresh_access()  # never write a stale access code or webhook token over a reset-code from the command line
        data = {k: v for k, v in self.items() if k in DEFAULTS}
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".config-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(data, f, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
            self._mtime = self._stat()
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def feature(self, name: str, defaults: dict[str, Any] | None = None) -> dict[str, Any]:
        """The saved settings of one feature, created with its defaults on first use. Edit it, then call save()."""
        store = self.setdefault("features", {})
        box = store.setdefault(name, {})
        for key, value in (defaults or {}).items():
            box.setdefault(key, value)
        return box

    def public(self) -> dict[str, Any]:
        """What the Settings page may see: no secrets, no hashes."""
        return {
            "email": self.get("email"), "country": self.get("country"),
            "robot_name": self.get("robot_name"), "robot_sku": self.get("robot_sku"),
            "host": self.get("host"), "port": self.get("port"),
            "lan_access": self.get("host") not in ("127.0.0.1", "localhost", "::1"),
            "desktop_notifications": self.get("desktop_notifications"),
            "ntfy_topic": self.get("ntfy_topic"), "non_stop_min_battery": self.get("non_stop_min_battery", 25),
            "empty_bin_room": self.get("empty_bin_room"),
        }

    def update_editable(self, changes: dict[str, Any]) -> None:
        """Applies a PATCH from the browser. Unknown keys or wrong types raise ValueError."""
        for key, value in changes.items():
            if key not in EDITABLE:
                raise ValueError(f"cannot change {key!r}")
            if EDITABLE[key] is bool and type(value) is not bool:
                raise ValueError(f"{key} must be true or false")
            if not isinstance(value, EDITABLE[key]):
                raise ValueError(f"{key} has the wrong type")
        level = changes.get("non_stop_min_battery")
        if level is not None and (type(level) is not int or not 10 <= level <= 50):
            raise ValueError("non_stop_min_battery must be a whole number from 10 to 50")
        room = changes.get("empty_bin_room")
        if room is not None and not (isinstance(room.get("map"), str) and isinstance(room.get("room"), str)):
            raise ValueError("empty_bin_room needs a map name and a room name")
        topic = changes.get("ntfy_topic")
        if topic is not None and (len(topic) > 100 or not all(c.isalnum() or c in "-_" for c in topic)):
            raise ValueError("ntfy topic: letters, digits, - and _ only")
        self.update(changes)
        self.save()


def _legacy_candidates() -> list[Path]:
    """Where the pre-package version kept config.json: the project folder it was run from."""
    return [Path.cwd() / "config.json", Path(__file__).resolve().parent.parent / "config.json"]


def migrate_legacy(cfg: Config) -> bool:
    """Copies an old single-file config.json into the new home. The original is left alone.

    Keeps everything that made the old install work: its address (host/port), its token
    (now the access code, so existing bookmarks keep logging in), the empty-bin room it
    relied on as a built-in default, and the old mac_notifications switch.
    """
    from .auth import hash_code  # local import: auth imports config

    for old in _legacy_candidates():
        if not old.exists() or old.resolve() == cfg.path.resolve():
            continue
        try:
            legacy = json.loads(old.read_text())
        except (OSError, ValueError):
            continue
        if not (legacy.get("email") and legacy.get("blid")):
            continue
        cfg.update({k: legacy[k] for k in ("email", "country", "blid", "host", "port", "ntfy_topic") if k in legacy})
        cfg["desktop_notifications"] = bool(legacy.get("mac_notifications", True))
        cfg["empty_bin_room"] = legacy.get("empty_bin_room") or {"map": "Huis", "room": "Inkom"}
        token = legacy.get("token")
        cfg["access"] = hash_code(token) if token else None
        cfg["session_secret"] = secrets.token_hex(32)
        cfg.save()
        return True
    return False


def load_config() -> Config:
    path = home() / "config.json"
    cfg = Config(path, copy.deepcopy(DEFAULTS))
    if path.exists():
        try:
            cfg.update(json.loads(path.read_text()))
        except ValueError as exc:
            raise SystemExit(f"{path} is not valid JSON ({exc}). Fix it or delete it to run setup again.")
    elif not os.environ.get("DUSTBOARD_NO_MIGRATE") and migrate_legacy(cfg):
        print(f"Moved your settings from an older config.json to {path}", flush=True)
    for key, default in DEFAULTS.items():
        cfg.setdefault(key, copy.deepcopy(default))
    # The assistant feature was removed. Forget anything it saved: it could hold an API key.
    if isinstance(cfg.get("features"), dict) and cfg["features"].pop("assistant", None) is not None:
        cfg.save()
    for env, (key, cast) in ENV_OVERRIDES.items():
        if os.environ.get(env):
            try:
                cfg[key] = cast(os.environ[env])
            except ValueError:
                raise SystemExit(f"{env} must be a {cast.__name__}")
    return cfg
