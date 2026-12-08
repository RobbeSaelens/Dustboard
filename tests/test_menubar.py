"""The menu-bar helper's logic: API client against a real (robot-less) Dustboard app, Keychain storage, titles.
No window code and no real Keychain is used."""

import asyncio
import http.client
import json
import plistlib
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from dustboard import menubar as mb
from tests.test_server import make_client


class MemoryKeyring:
    def __init__(self, broken=False):
        self.items, self.broken = {}, broken

    def _check(self):
        if self.broken:
            raise RuntimeError("no keychain")

    def get_password(self, service, account):
        self._check()
        return self.items.get((service, account))

    def set_password(self, service, account, value):
        self._check()
        self.items[(service, account)] = value

    def delete_password(self, service, account):
        self._check()
        self.items.pop((service, account), None)


class FakeSn:
    connected = True

    def __init__(self):
        self.sent = []

    def snapshot(self):
        return {"connected": True, "name": "Robo", "battery": 87, "phase": "run", "phaseText": "Cleaning", "cycle": "clean", "error": 0}

    async def stop(self):
        pass

    async def command(self, name, initiator="localApp"):
        self.sent.append(name)
        return True


async def served(configured):
    client, ctx = await make_client(configured)
    ctx.sn = FakeSn()
    url = f"http://127.0.0.1:{client.server.port}"
    kr = MemoryKeyring()
    return client, ctx, mb.DustboardClient(url, mb.KeychainStore(url, kr)), kr


async def test_login_stores_cookie_in_keychain_and_state_and_commands_work(configured):
    client, ctx, api, kr = await served(configured)
    def run(fn, *a):
        return asyncio.to_thread(fn, *a)                           # the client is blocking; the test server lives on this loop

    with pytest.raises(mb.AuthRequired):
        await run(api.state)                                       # nothing saved yet
    with pytest.raises(mb.LoginRefused):
        await run(api.login, "wrong code")
    await run(api.login, "correct horse")
    (service, account), cookie = next(iter(kr.items.items()))
    assert service == mb.KEYCHAIN_SERVICE and account == api.base_url and cookie.count(".") == 2
    assert (await run(api.state))["battery"] == 87
    assert await run(api.command, "find") and await run(api.command, "dock")
    assert ctx.sn.sent == ["find", "dock"]
    with pytest.raises(ValueError):
        await run(api.command, "evac")                             # only start/pause/resume/dock/find can ever be sent
    await client.close()


async def test_an_expired_session_is_forgotten(configured):
    client, ctx, api, kr = await served(configured)
    await asyncio.to_thread(api.login, "correct horse")
    configured["session_secret"] = "rotated"                       # a new access code logs every device out
    with pytest.raises(mb.AuthRequired):
        await asyncio.to_thread(api.state)
    assert not kr.items and not api.signed_in
    await client.close()


async def test_dustboard_not_running_is_unreachable():
    api = mb.DustboardClient("http://127.0.0.1:9", mb.KeychainStore("x", MemoryKeyring()), timeout=1)
    api.store.save("c")
    with pytest.raises(mb.Unreachable):
        await asyncio.to_thread(api.state)


def test_keychain_failure_keeps_session_in_memory_only():
    store = mb.KeychainStore("http://h", MemoryKeyring(broken=True))
    store.save("abc")
    assert store.load() == "abc"
    store.clear()
    assert store.load() is None


def test_no_cookie_is_ever_written_to_a_file(tmp_path, monkeypatch):
    monkeypatch.setenv("DUSTBOARD_HOME", str(tmp_path))
    mb.KeychainStore("http://h", MemoryKeyring(broken=True)).save("secret-cookie")
    assert not any("secret-cookie" in p.read_text() for p in tmp_path.rglob("*") if p.is_file())


def test_default_url(tmp_path, monkeypatch):
    for var in ("DUSTBOARD_URL", "DUSTBOARD_HOST", "DUSTBOARD_PORT"):
        monkeypatch.delenv(var, raising=False)
    assert mb.default_url() == "http://127.0.0.1:8799"             # no settings file
    (tmp_path / "home").mkdir(exist_ok=True)
    (tmp_path / "home" / "config.json").write_text(json.dumps({"host": "0.0.0.0", "port": 8123}))
    assert mb.default_url() == "http://127.0.0.1:8123"             # listen-everywhere is reached through loopback
    monkeypatch.setenv("DUSTBOARD_PORT", "9000")
    assert mb.default_url() == "http://127.0.0.1:9000"
    monkeypatch.setenv("DUSTBOARD_URL", "http://nas.local:8799/")
    assert mb.default_url() == "http://nas.local:8799"


def S(**kw):
    return {"connected": True, "battery": 64, "phase": "charge", "phaseText": "Charging / on dock", "cycle": "none", "error": 0, "name": "Robo", **kw}


def test_titles():
    assert mb.title_for(S()) == "⚡ 64%"
    assert mb.title_for(S(phase="run")) == "▶ 64%"
    assert mb.title_for(S(phase="hmPostMsn")) == "⌂ 64%"
    assert mb.title_for(S(phase="stuck")) == "⚠ 64%"
    assert mb.title_for(S(phase="run", error=17)) == "⚠ 64%"
    assert mb.title_for(S(battery=None)) == "⚡"
    assert mb.title_for(S(connected=False)) == "⦸"
    assert mb.title_for(None) == "—" and mb.title_for(None, "auth") == "🔒"


def test_status_lines():
    assert mb.status_lines(S(phase="run", phaseText="Cleaning")) == ["Robo: Cleaning", "Battery 64%"]
    assert mb.status_lines(S(error=17, errorTitle="Stuck")) [-1] == "Error: Stuck"
    assert "no cloud connection" in mb.status_lines(S(connected=False))[0]
    assert mb.status_lines(None, "auth") == ["Not signed in"] and mb.status_lines(None, "Dustboard is not running") == ["Dustboard is not running"]


def test_available_actions():
    assert mb.available(S()) == {"clean": True, "pause": False, "dock": False, "find": True}
    assert mb.available(S(phase="run", cycle="clean")) == {"clean": False, "pause": True, "dock": True, "find": True}
    paused = S(phase="stop", cycle="clean")
    assert mb.pause_command(paused) == "resume" and mb.available(paused)["pause"] and not mb.available(paused)["clean"]
    assert mb.pause_command(S(phase="run", cycle="clean")) == "pause"
    assert set(mb.available(None).values()) == {False}
    assert set(mb.available(S(connected=False)).values()) == {False}


# ---------------- review fixes ----------------
async def test_no_proxy_is_ever_used(configured, monkeypatch):
    seen = []
    import socket

    trap = socket.socket()
    trap.bind(("127.0.0.1", 0))
    trap.listen(5)

    def watch():
        try:
            seen.append(trap.accept())
        except OSError:
            pass                                                   # closed at the end of the test

    threading.Thread(target=watch, daemon=True).start()
    proxy = f"http://127.0.0.1:{trap.getsockname()[1]}"
    for var in ("http_proxy", "HTTP_PROXY"):
        monkeypatch.setenv(var, proxy)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    client, ctx, api, kr = await served(configured)
    await asyncio.to_thread(api.login, "correct horse")            # would go to the trap (and fail) if a proxy were used
    assert (await asyncio.to_thread(api.state))["battery"] == 87 and not seen
    assert not any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in api._opener.handlers)
    trap.close()
    await client.close()


@pytest.mark.parametrize("url", ["http://127.0.0.1:8799", "http://localhost:8799/", "http://[::1]:8799", "http://127.5.5.5:1", "https://nas.example.ts.net"])
def test_check_url_accepts(url):
    assert mb.check_url(url) == url.rstrip("/")


@pytest.mark.parametrize("url", ["http://192.168.1.5:8799", "http://nas.local:8799", "file:///etc/passwd", "ftp://127.0.0.1/", "127.0.0.1:8799",
                                 "http://", "https://user:pw@nas.example.com", "http://127.0.0.1:notaport", ""])
def test_check_url_refuses(url):
    with pytest.raises(ValueError):
        mb.check_url(url)


def test_check_url_http_elsewhere_needs_the_flag_and_the_error_names_https():
    with pytest.raises(ValueError, match="https"):
        mb.check_url("http://192.168.1.5:8799")
    assert mb.check_url("http://192.168.1.5:8799", allow_http=True) == "http://192.168.1.5:8799"


def test_cli_refuses_a_bad_address_before_anything_is_sent(monkeypatch, capsys):
    import dustboard.server as server

    monkeypatch.setattr(sys, "argv", ["dustboard", "menubar", "--url", "http://nas.local:8799"])
    with pytest.raises(SystemExit) as exc:
        server.main()
    assert "https" in str(exc.value)
    monkeypatch.setenv("DUSTBOARD_URL", "file:///x")
    monkeypatch.setattr(sys, "argv", ["dustboard", "menubar"])
    with pytest.raises(SystemExit):
        server.main()


class Raising:
    def __init__(self, exc=None, body=b"[1]"):
        self.exc, self.body = exc, body
        self.headers = {}
        self.status = 200

    def open(self, req, timeout=None):
        if self.exc:
            raise self.exc
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def read(self):
        return self.body


@pytest.mark.parametrize("fault", [Raising(http.client.IncompleteRead(b"x")), Raising(http.client.BadStatusLine("")), Raising(body=b"[1,2]"), Raising(body=b"null")])
def test_transport_faults_and_odd_payloads_are_unreachable(fault):
    api = mb.DustboardClient("http://127.0.0.1:1", mb.KeychainStore("x", MemoryKeyring()))
    api.store.save("c")
    api._opener = fault
    with pytest.raises(mb.Unreachable):
        api.state()


def test_http_errors_get_a_useful_message():
    assert "not set up" in mb._http_problem(503) and "--url" in mb._http_problem(404) and "proxy" in mb._http_problem(502)
    assert "HTTP 418" in mb._http_problem(418)


@pytest.mark.parametrize("body,want", [('{"error": "That code is not right."}', "That code is not right."), ("<html>boom</html>", "Code refused"),
                                       ('{"error": 5}', "Code refused"), ("", "Code refused"), ({"error": "x" * 500}, "x" * 200)])
def test_login_errors_show_only_the_error_field(body, want):
    assert mb._error_text(body) == want


def test_command_surface_is_fixed():
    assert mb.COMMANDS == ("start", "pause", "resume", "dock", "find")
    app_source = (Path(mb.__file__).parent / "menubar_app.py").read_text()
    import re

    assert set(re.findall(r'send\("(\w+)"', app_source)) <= set(mb.COMMANDS)
    assert {mb.pause_command(S(phase="run")), mb.pause_command(S(phase="stop", cycle="clean"))} <= set(mb.COMMANDS)


def test_keychain_is_read_once_and_cached():
    kr = MemoryKeyring()
    kr.items[(mb.KEYCHAIN_SERVICE, "u")] = "c1"
    reads = []
    real = kr.get_password
    kr.get_password = lambda *a: reads.append(a) or real(*a)
    store = mb.KeychainStore("u", kr)
    assert [store.load() for _ in range(5)] == ["c1"] * 5 and len(reads) == 1


def test_clear_reports_whether_it_worked():
    kr = MemoryKeyring()
    kr.items[(mb.KEYCHAIN_SERVICE, "u")] = "c"
    assert mb.KeychainStore("u", kr).clear() is True and not kr.items
    assert mb.KeychainStore("u", MemoryKeyring()).clear() is True        # nothing saved is fine
    assert mb.KeychainStore("u", MemoryKeyring(broken=True)).clear() is False


def test_cookie_never_goes_through_the_configured_keyring_backend(monkeypatch, tmp_path):
    """A keyringrc / PYTHON_KEYRING_BACKEND pointing at a plain-file backend must not receive the cookie."""
    import keyring

    monkeypatch.setattr(keyring, "set_password", lambda *a: (_ for _ in ()).throw(AssertionError("configured backend used")))
    monkeypatch.setattr(keyring, "get_password", lambda *a: (_ for _ in ()).throw(AssertionError("configured backend used")))
    monkeypatch.setattr(sys, "platform", "linux")
    store = mb.KeychainStore("u")                                  # no injected module: the real selection logic
    store.save("secret")
    assert store.load() == "secret" and store._kr is None          # memory only off macOS
    if sys.platform != "darwin":
        return
    monkeypatch.setattr(sys, "platform", "darwin")
    assert type(mb.KeychainStore("u")._kr).__name__ == "_Backend"  # on a Mac: the macOS Keychain backend, pinned


def test_login_item_plist_and_install(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    calls = []

    def run(args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    out = mb.install_login_item("http://127.0.0.1:8799", run=run)
    data = plistlib.loads(mb.login_item_path().read_bytes())
    assert data["Label"] == mb.LOGIN_LABEL != "io.github.robbesaelens.dustboard"      # not the server's own agent
    assert data["ProgramArguments"] == [sys.executable, "-m", "dustboard", "menubar", "--url", "http://127.0.0.1:8799"]
    assert data["LimitLoadToSessionType"] == "Aqua" and data["RunAtLoad"] is True and data["KeepAlive"] == {"SuccessfulExit": False}
    assert any(c[:2] == ["launchctl", "bootstrap"] for c in calls) and "log in" in out
    assert "Removed" in mb.remove_login_item(run=run) and not mb.login_item_path().exists()
    assert "Nothing to remove" in mb.remove_login_item(run=run)


def test_login_item_failure_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    with pytest.raises(SystemExit, match="boom"):
        mb.install_login_item("http://127.0.0.1:8799", run=lambda a: subprocess.CompletedProcess(a, 5 if a[1] == "bootstrap" else 0, "", "boom"))


def test_titles_for_server_side_problems():
    assert mb.title_for(None, "Dustboard is not set up yet, or not ready (HTTP 503)") == "—"


def test_core_never_loads_menu_bar_code():
    """dustboard.server and the features must work with no rumps / pyobjc / menubar window code imported."""
    code = ("import sys, dustboard.server as s\nfrom dustboard.features import load_features\nload_features()\n"
            "bad = [m for m in sys.modules if m.split('.')[0] in ('rumps', 'objc', 'AppKit', 'Foundation') or m == 'dustboard.menubar_app']\n"
            "assert not bad, bad")
    root = Path(__file__).resolve().parent.parent
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=root, timeout=60)
    assert done.returncode == 0, done.stderr
