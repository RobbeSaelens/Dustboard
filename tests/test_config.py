import json
import stat

import pytest

from dustboard import auth
from dustboard.config import home, load_config


def test_fresh_install_is_unconfigured_and_local_only():
    cfg = load_config()
    assert not cfg.configured
    assert cfg["host"] == "127.0.0.1"
    assert cfg["empty_bin_room"] is None


def test_save_is_private_and_atomic(configured):
    mode = stat.S_IMODE(configured.path.stat().st_mode)
    assert mode == 0o600
    assert not list(configured.path.parent.glob(".config-*"))


def test_public_view_has_no_secrets(configured):
    public = configured.public()
    blob = json.dumps(public)
    assert "access" not in public and "session_secret" not in public and "blid" not in public
    for secret in ("salt", "hash", "ABC123"):
        assert secret not in blob


def test_update_editable_validates(configured):
    configured.update_editable({"ntfy_topic": "my-topic_1", "desktop_notifications": False})
    assert configured["ntfy_topic"] == "my-topic_1"
    assert json.loads(configured.path.read_text())["desktop_notifications"] is False
    for bad in ({"token": "x"}, {"desktop_notifications": "yes"}, {"ntfy_topic": "has space"},
                {"ntfy_topic": 5}, {"empty_bin_room": {"map": "A"}}, {"access": {}}):
        with pytest.raises(ValueError):
            configured.update_editable(bad)


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("DUSTBOARD_HOST", "0.0.0.0")
    monkeypatch.setenv("DUSTBOARD_PORT", "9000")
    cfg = load_config()
    assert (cfg["host"], cfg["port"]) == ("0.0.0.0", 9000)


def test_bad_json_is_a_clear_error():
    (home() / "config.json").write_text("{nope")
    with pytest.raises(SystemExit):
        load_config()


def test_legacy_migration_keeps_everything(tmp_path, monkeypatch):
    legacy = tmp_path / "old"
    legacy.mkdir()
    (legacy / "config.json").write_text(json.dumps({
        "email": "me@example.com", "country": "BE", "blid": "ABC", "host": "0.0.0.0", "port": 8799,
        "token": "old-token-123", "mac_notifications": False, "ntfy_topic": "t"}))
    monkeypatch.delenv("DUSTBOARD_NO_MIGRATE")
    monkeypatch.chdir(legacy)
    cfg = load_config()
    assert cfg.configured
    assert cfg["host"] == "0.0.0.0"                      # an existing LAN install keeps working
    assert cfg["desktop_notifications"] is False
    assert cfg["empty_bin_room"] == {"map": "Huis", "room": "Inkom"}   # the old built-in default is kept
    assert auth.verify_code("old-token-123", cfg["access"])             # old bookmarks still log in
    assert (legacy / "config.json").exists()                            # original left alone


def test_a_saved_assistant_key_is_forgotten_after_the_feature_was_removed():
    cfg = load_config()
    cfg["features"]["assistant"] = {"provider": "anthropic", "api_key": "sk-OLD-SECRET"}
    cfg["features"]["presets"] = {"items": []}
    cfg.save()
    again = load_config()
    assert "assistant" not in again["features"] and "presets" in again["features"]
    assert "sk-OLD-SECRET" not in again.path.read_text()


def test_the_irobot_password_never_goes_through_a_configured_keyring_backend_on_a_mac(monkeypatch):
    """A keyringrc / PYTHON_KEYRING_BACKEND pointing at a plain-file backend must not receive the iRobot password."""
    import sys

    import keyring
    from keyring.backends import macOS

    from dustboard import creds

    store = {}
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(keyring, "set_password", lambda *a: (_ for _ in ()).throw(AssertionError("configured backend used")))
    monkeypatch.setattr(keyring, "get_password", lambda *a: (_ for _ in ()).throw(AssertionError("configured backend used")))
    monkeypatch.setattr(macOS.Keyring, "set_password", lambda self, s, u, p: store.__setitem__((s, u), p))
    monkeypatch.setattr(macOS.Keyring, "get_password", lambda self, s, u: store.get((s, u)))
    assert creds.set_password("me@example.com", "pw-123") == "keychain"
    assert creds.get_password("me@example.com") == "pw-123"
