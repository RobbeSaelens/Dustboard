"""Where the iRobot password lives.

Mac: the Keychain. A headless Linux box such as a Raspberry Pi has no keychain,
so there the password goes in a private file (mode 600) outside the project folder.
SNUFFER_PASSWORD in the environment overrides both.
"""

import os
from pathlib import Path

import keyring

SERVICE = "snuffer-irobot"
FALLBACK = Path.home() / ".config" / "snuffer" / "password"


def get_password(email: str) -> str | None:
    env = os.environ.get("SNUFFER_PASSWORD")
    if env:
        return env
    try:
        pw = keyring.get_password(SERVICE, email)
        if pw:
            return pw
    except Exception:
        pass  # no keychain on this machine
    try:
        return FALLBACK.read_text().strip() or None
    except OSError:
        return None


def set_password(email: str, password: str) -> str:
    """Stores the password, returns where it went."""
    try:
        keyring.set_password(SERVICE, email, password)
        if keyring.get_password(SERVICE, email) == password:
            return "keychain"
    except Exception:
        pass
    FALLBACK.parent.mkdir(parents=True, exist_ok=True)
    FALLBACK.parent.chmod(0o700)
    fd = os.open(FALLBACK, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(password)
    return f"private file {FALLBACK}"
