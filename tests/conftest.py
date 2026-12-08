import copy

import pytest

from dustboard import auth
from dustboard.config import DEFAULTS, Config


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own empty Dustboard home and never touches the real Keychain."""
    monkeypatch.setenv("DUSTBOARD_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DUSTBOARD_NO_MIGRATE", "1")
    monkeypatch.delenv("DUSTBOARD_HOST", raising=False)
    monkeypatch.delenv("DUSTBOARD_PORT", raising=False)
    import dustboard.creds as creds

    monkeypatch.setattr(creds.keyring, "get_password", lambda *a, **k: None)
    monkeypatch.setattr(creds.keyring, "set_password", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no keychain")))
    monkeypatch.setattr(creds.keyring, "delete_password", lambda *a, **k: None)
    monkeypatch.setattr(creds, "OLD_FALLBACKS", ())
    try:                                                # the menu-bar helper pins this backend: never let a test reach the real Keychain
        from keyring.backends import macOS

        def blocked(*a, **k):
            raise RuntimeError("real Keychain in a test")

        for name in ("get_password", "set_password", "delete_password"):
            monkeypatch.setattr(macOS.Keyring, name, blocked)
    except Exception:
        pass


@pytest.fixture
def configured(tmp_path):
    from dustboard.config import home

    cfg = Config(home() / "config.json", copy.deepcopy(DEFAULTS))
    cfg.update({"email": "me@example.com", "country": "BE", "blid": "ABC123", "robot_name": "Robo",
                "robot_sku": "Y351040", "access": auth.hash_code("correct horse"), "session_secret": auth.new_secret()})
    cfg.save()
    return cfg
