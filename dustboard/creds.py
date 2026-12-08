"""Where the iRobot password lives.

Mac: the Keychain. A headless Linux box such as a Raspberry Pi has no keychain,
so there the password goes in a private file (mode 600) outside the project folder.
DUSTBOARD_PASSWORD in the environment overrides both.
"""

import os
import sys
from pathlib import Path

import keyring

from .config import home

SERVICE = "dustboard-irobot"
OLD_SERVICE = "snuffer-irobot"  # earlier name, still read so existing installs keep working
OLD_FALLBACKS = (Path.home() / ".config" / "dustboard" / "password", Path.home() / ".config" / "snuffer" / "password")


def fallback_path() -> Path:
    """Inside the Dustboard home, so a Docker volume keeps it. Older installs used ~/.config."""
    return home() / "password"


def _kr():
    """On a Mac always the real Keychain: a keyringrc file or PYTHON_KEYRING_BACKEND must not be able to send the iRobot
    password to a plain-text file backend. Elsewhere the configured backend (a failure falls back to the private file)."""
    if sys.platform == "darwin":
        try:
            from keyring.backends import macOS

            return macOS.Keyring()
        except Exception:
            return keyring
    return keyring


def get_password(email: str) -> str | None:
    env = os.environ.get("DUSTBOARD_PASSWORD") or os.environ.get("SNUFFER_PASSWORD")
    if env:
        return env
    try:
        for service in (SERVICE, OLD_SERVICE):
            pw = _kr().get_password(service, email)
            if pw:
                return pw
    except Exception:
        pass  # no keychain on this machine
    for path in (fallback_path(), *OLD_FALLBACKS):
        try:
            pw = path.read_text().strip()
            if pw:
                return pw
        except OSError:
            pass
    return None


def set_password(email: str, password: str) -> str:
    """Stores the password, returns where it went."""
    try:
        kr = _kr()
        kr.set_password(SERVICE, email, password)
        if kr.get_password(SERVICE, email) == password:
            return "keychain"
    except Exception:
        pass
    path = fallback_path()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(password)
    return f"private file {path}"


def forget_password(email: str) -> None:
    """Removes the saved password from the Keychain and from the private file."""
    for service in (SERVICE, OLD_SERVICE):
        try:
            keyring.delete_password(service, email)
        except Exception:
            pass
    for path in (fallback_path(), *OLD_FALLBACKS):
        try:
            path.unlink()
        except OSError:
            pass
