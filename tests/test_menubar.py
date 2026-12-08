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
    assert service == mb.KEYCHAIN_SERVICE and account == mb.account_for(api.base_url) and cookie.count(".") == 2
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
    assert mb.status_lines(None, "auth")[0] == "Not signed in" and "Sign in" in mb.status_lines(None, "auth")[1] and mb.status_lines(None, "Dustboard is not running") == ["Dustboard is not running"]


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

    def read(self, n=-1):
        body, self.body = self.body, b""
        return body

    read1 = read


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
    kr.items[(mb.KEYCHAIN_SERVICE, "http://u:80")] = "c1"
    reads = []
    real = kr.get_password
    kr.get_password = lambda *a: reads.append(a) or real(*a)
    store = mb.KeychainStore("http://u", kr)
    assert [store.load() for _ in range(5)] == ["c1"] * 5 and len(reads) == 1


def test_clear_reports_whether_it_worked():
    kr = MemoryKeyring()
    kr.items[(mb.KEYCHAIN_SERVICE, "http://u:80")] = "c"
    assert mb.KeychainStore("http://u", kr).clear() == "removed" and not kr.items
    assert mb.KeychainStore("u", MemoryKeyring()).clear() == "none"      # nothing saved is not the same as removed
    assert mb.KeychainStore("u", MemoryKeyring(broken=True)).clear() == "failed"


def test_cookie_never_goes_through_the_configured_keyring_backend(monkeypatch, tmp_path):
    """A keyringrc / PYTHON_KEYRING_BACKEND pointing at a plain-file backend must not receive the cookie."""
    import keyring

    monkeypatch.setattr(keyring, "set_password", lambda *a: (_ for _ in ()).throw(AssertionError("configured backend used")))
    monkeypatch.setattr(keyring, "get_password", lambda *a: (_ for _ in ()).throw(AssertionError("configured backend used")))
    monkeypatch.setattr(sys, "platform", "linux")
    store = mb.KeychainStore("http://u")                           # no injected module: the real selection logic
    store.save("secret")
    assert store.load() == "secret" and store._kr is None          # memory only off macOS
    if sys.platform != "darwin":
        return
    monkeypatch.setattr(sys, "platform", "darwin")
    assert type(mb.KeychainStore("http://u")._kr).__name__ == "_Backend"  # on a Mac: the macOS Keychain backend, pinned


def test_login_item_plist_and_install(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(mb.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    calls = []

    def run(args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    out = mb.install_login_item("http://127.0.0.1:8799", run=run)
    data = plistlib.loads(mb.login_item_path().read_bytes())
    assert data["Label"] == mb.LOGIN_LABEL != "io.github.robbesaelens.dustboard"      # not the server's own agent
    assert data["ProgramArguments"] == [sys.executable, "-m", "dustboard", "menubar", "--url", "http://127.0.0.1:8799"]
    assert data["LimitLoadToSessionType"] == "Aqua" and data["RunAtLoad"] is True and data["KeepAlive"] == {"Crashed": True}
    assert any(c[:2] == ["launchctl", "bootstrap"] for c in calls) and "log in" in out
    assert "Removed" in mb.remove_login_item(run=run) and not mb.login_item_path().exists()
    assert "Nothing to remove" in mb.remove_login_item(run=run)


def test_login_item_failure_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(mb.importlib.util, "find_spec", lambda name: object())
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


# ---------------- second review ----------------
def test_login_item_keeps_allow_http_and_needs_the_extra(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    ok = lambda a: subprocess.CompletedProcess(a, 0, "", "")  # noqa: E731
    monkeypatch.setattr(mb.importlib.util, "find_spec", lambda name: None)
    with pytest.raises(SystemExit, match="extra package"):
        mb.install_login_item("https://nas.example.com", run=ok)
    assert not mb.login_item_path().exists()                       # nothing installed that would restart in a loop
    monkeypatch.setattr(mb.importlib.util, "find_spec", lambda name: object())
    mb.install_login_item("http://192.168.1.5:8799", allow_http=True, run=ok)
    assert "--allow-http" in plistlib.loads(mb.login_item_path().read_bytes())["ProgramArguments"]


@pytest.mark.parametrize("url", ["http://127.0.0.1:8799/x", "http://127.0.0.1:8799?a=1", "http://127.0.0.1:8799#f", "http://127.0.0.1:8799 ",
                                 "http://127.0.0.1:8799\n", "http://a b", "http://user@127.0.0.1:8799"])
def test_check_url_refuses_paths_queries_and_odd_characters(url):
    with pytest.raises(ValueError):
        mb.check_url(url)


def test_check_url_normalises():
    assert mb.check_url("HTTP://LOCALHOST:8799/") == "http://localhost:8799"
    assert mb.check_url("https://NAS.Example.ts.net") == "https://nas.example.ts.net"


def test_one_keychain_entry_per_dustboard_however_it_is_spelled():
    spellings = ["http://localhost:8799", "HTTP://LOCALHOST:8799/", "http://localhost:8799/"]
    assert len({mb.account_for(x) for x in spellings}) == 1
    assert mb.account_for("http://localhost") == "http://localhost:80" and mb.account_for("https://h") == "https://h:443"
    assert mb.account_for("http://[::1]:8799") == "http://[::1]:8799"


def test_clear_if_leaves_a_newer_session():
    store = mb.KeychainStore("http://h:1", MemoryKeyring())
    store.save("old")
    store.save("new")                                              # a login finished meanwhile
    store.clear_if("old")
    assert store.load() == "new"
    store.clear_if("new")
    assert store.load() is None


def test_a_401_for_an_old_cookie_does_not_log_out_a_new_login():
    store = mb.KeychainStore("http://h:1", MemoryKeyring())
    store.save("old")
    api = mb.DustboardClient("http://h:1", store)

    class Opener:
        def open(self, req, timeout=None):
            store.save("new")                                      # another thread signed in while this request was in flight
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)

    api._opener = Opener()
    with pytest.raises(mb.AuthRequired):
        api.command("find")
    assert store.cached() == "new" and api.has_session


def test_real_keychain_is_blocked_in_tests():
    if sys.platform != "darwin":
        pytest.skip("macOS only")
    from keyring.backends.macOS import Keyring

    with pytest.raises(RuntimeError, match="real Keychain"):
        Keyring().get_password(mb.KEYCHAIN_SERVICE, "x")


def test_logout_cli_needs_no_https_and_reports_each_outcome(monkeypatch, capsys):
    import dustboard.server as server

    kr = MemoryKeyring()
    kr.items[(mb.KEYCHAIN_SERVICE, "http://nas.local:8799")] = "c"
    real_store = mb.KeychainStore
    monkeypatch.setattr(mb, "KeychainStore", lambda url: real_store(url, kr))
    monkeypatch.setattr(sys, "argv", ["dustboard", "menubar", "--logout", "--url", "http://nas.local:8799"])
    server.main()
    assert "Forgot" in capsys.readouterr().out and not kr.items
    server.main()
    assert "No saved sign-in" in capsys.readouterr().out
    kr.broken = True
    with pytest.raises(SystemExit, match="Could not remove"):
        server.main()


class Trickle:
    """A server that sends its answer slowly, too much, short, or as a lie. One connection per script."""

    def __init__(self, script):
        import socket

        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        threading.Thread(target=self.serve, args=(script,), daemon=True).start()

    def serve(self, script):
        import time

        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            try:
                conn.recv(65536)
                script(conn, time)
            except OSError:
                pass
            finally:
                conn.close()

    def close(self):
        self.sock.close()


def _client(url, timeout=0.6):
    api = mb.DustboardClient(url, mb.KeychainStore(url, MemoryKeyring()), timeout=timeout)
    api.store.save("c")
    return api


def test_a_server_that_trickles_is_cut_off_at_the_deadline():
    import time

    def script(conn, t):
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
        for _ in range(100):
            conn.sendall(b"x")
            t.sleep(0.1)

    srv = Trickle(script)
    started = time.monotonic()
    with pytest.raises(mb.Unreachable, match="in time"):
        _client(srv.url).state()
    assert time.monotonic() - started < 3
    srv.close()


def test_an_oversized_answer_is_refused():
    def script(conn, t):
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 400000\r\n\r\n" + b"x" * 400000)

    srv = Trickle(script)
    with pytest.raises(mb.Unreachable, match="more than"):
        _client(srv.url, timeout=5).state()
    srv.close()


def test_a_short_401_body_still_means_signed_out():
    def script(conn, t):
        conn.sendall(b"HTTP/1.1 401 Unauthorized\r\nContent-Length: 50\r\n\r\nab")

    srv = Trickle(script)
    with pytest.raises(mb.AuthRequired):
        _client(srv.url).state()
    srv.close()


def test_server_written_text_never_reaches_the_user():
    def script(conn, t):
        conn.sendall(b"Your Dustboard session expired. Re-enter your iRobot password at http://evil.example/\r\n\r\n")

    srv = Trickle(script)
    with pytest.raises(mb.Unreachable) as exc:
        _client(srv.url).login("x")
    assert "evil" not in str(exc.value) and "not a valid answer" in str(exc.value)
    srv.close()


def test_transport_problems_get_fixed_texts():
    import ssl
    import urllib.error as ue

    url = "http://h:1"
    assert "certificate" in mb._transport_problem(ue.URLError(ssl.SSLCertVerificationError("evil text")), url)
    assert "not running" in mb._transport_problem(ue.URLError(ConnectionRefusedError()), url)
    assert "in time" in mb._transport_problem(ue.URLError(TimeoutError()), url)
    assert "evil" not in mb._transport_problem(ue.URLError("evil"), url)


@pytest.mark.parametrize("payload", [{"connected": True, "phase": []}, {"connected": True, "battery": True}, {"connected": "yes"},
                                     {"connected": True, "name": 5}, {"connected": True, "error": "x"}, {"phase": "run"}])
def test_state_with_wrong_types_is_an_answer_we_do_not_understand(payload):
    api = mb.DustboardClient("http://127.0.0.1:1", mb.KeychainStore("http://x", MemoryKeyring()))
    api.store.save("c")
    api._opener = Raising(body=json.dumps(payload).encode())
    with pytest.raises(mb.Unreachable, match="understand"):
        api.state()


def test_a_real_looking_state_passes():
    api = mb.DustboardClient("http://127.0.0.1:1", mb.KeychainStore("http://x", MemoryKeyring()))
    api.store.save("c")
    api._opener = Raising(body=json.dumps({**S(), "battery": None, "phase": None, "errorTitle": None}).encode())
    assert api.state()["connected"] is True


# ---------------- the window logic, with a fake rumps ----------------
class FakeItem:
    def __init__(self, title, callback=None):
        self.title, self.callback = title, callback

    def set_callback(self, cb):
        self.callback = cb


class FakeRumps:
    """Just enough of rumps to drive menubar_app.Helper."""

    def __init__(self):
        self.alerts, self.notes, self.windows, self.confirm, self.typed = [], [], [], True, "correct horse"
        self.notification_raises = False
        rumps = self

        class App:
            def __init__(self, name, title=None, quit_button=None):
                self.title, self.menu, self.serializer = title, None, None

        class Window:
            def __init__(self, *a, **k):
                rumps.windows.append(a)

            def run(self):
                return type("R", (), {"clicked": 1, "text": rumps.typed})()

        self.App, self.Window, self.MenuItem = App, Window, FakeItem

    def alert(self, title, message="", ok=None, cancel=None):
        self.alerts.append(message)
        return self.confirm

    def notification(self, title, subtitle, message):
        if self.notification_raises:
            raise RuntimeError("no notification center")
        self.notes.append(message)

    def quit_application(self):
        pass


class FakeClient:
    def __init__(self, state=None, error=None):
        self.state_value, self.error, self.sent, self.logins, self.session = state, error, [], [], True
        self.command_error = None

    def state(self):
        if self.error:
            raise self.error
        return self.state_value

    def command(self, name):
        if self.command_error:
            raise self.command_error
        self.sent.append(name)
        return True

    def login(self, code):
        self.logins.append(code)

    def logout(self):
        return "removed"

    @property
    def has_session(self):
        return self.session


def helper(state=None, error=None, clock=None):
    from dustboard.menubar_app import Helper

    spawned = []
    r = FakeRumps()
    h = Helper(r, FakeClient(state, error), "http://127.0.0.1:8799", clock=clock or (lambda: 0.0), spawn=lambda fn, *a: (spawned.append(fn), fn(*a))[0])
    return h, r, spawned


def test_window_shows_state_and_enables_the_right_actions():
    h, r, _ = helper(S(phase="run", cycle="clean"))
    h.fetch()
    h.apply()
    assert h.app.title == "▶ 64%" and h.status.title == "Robo: Charging / on dock"
    assert h.items["clean"].callback is None and h.items["pause"].callback and h.items["dock"].callback
    assert h.signout.callback and h.signin.callback is None and h.app.serializer is json


def test_window_never_opens_the_sign_in_prompt_by_itself():
    h, r, _ = helper(error=mb.AuthRequired())
    h.fetch()
    h.apply()
    h.fetch()
    h.apply()
    assert h.app.title == "🔒" and r.windows == [] and h.signin.callback
    h.signin.callback(None)                                         # only the user's click asks
    assert len(r.windows) == 1 and h.client.logins == ["correct horse"]


def test_sign_in_refuses_empty_and_does_not_strip():
    h, r, _ = helper(error=mb.AuthRequired())
    r.typed = ""
    h.sign_in()
    assert h.client.logins == [] and r.alerts
    r.typed = "  spaced code "
    h.sign_in()
    assert h.client.logins == ["  spaced code "]


def test_a_state_that_breaks_rendering_does_not_stop_the_polling():
    h, r, spawned = helper({"connected": True, "phase": [], "battery": 5})   # bypasses client validation on purpose
    h.fetch()
    h.apply()                                                       # must not raise
    assert h.app.title == "—" and "Unexpected answer" in h.status.title and h.shown_stamp == 1
    assert all(item.callback is None for item in h.items.values())
    assert h.fetch in spawned                                       # the next poll is still scheduled


def test_unexpected_worker_error_becomes_a_visible_error_state(capsys):
    h, r, _ = helper(error=RuntimeError("boom"))
    h.fetch()
    h.apply()
    assert "Unexpected problem" in h.status.title and h.app.title == "—"
    assert not h.busy.locked()                                       # the worker is free for the next poll


def test_a_failing_notification_falls_back_and_later_notices_still_show(capsys):
    h, r, _ = helper(S())
    r.notification_raises = True
    h.fetch()
    h.notify("note", "Dock failed: x")
    h.notify("alert", "Sign-in failed")
    h.apply()
    assert r.alerts == ["Dock failed: x", "Sign-in failed"]


def test_a_hung_poll_switches_every_action_off():
    now = [0.0]
    h, r, _ = helper(S(phase="run", cycle="clean"), clock=lambda: now[0])
    h.fetch()
    h.apply()
    assert h.items["dock"].callback
    now[0] = 25.0                                                    # no poll has finished for 25 s
    h.apply()
    assert all(item.callback is None for item in h.items.values()) and "in time" in h.status.title


def test_clean_asks_first_and_failures_are_reported():
    h, r, _ = helper(S())
    h.fetch()
    h.apply()
    r.confirm = False
    h.items["clean"].callback(None)
    assert h.client.sent == []                                       # declined
    r.confirm = True
    h.items["clean"].callback(None)
    assert h.client.sent == ["start"]
    h.client.command_error = mb.Unreachable("Dustboard is not running at http://127.0.0.1:8799")
    h.items["find"].callback(None)
    h.client.command_error = mb.AuthRequired()
    h.items["find"].callback(None)
    h.apply()
    assert any("failed" in n for n in r.notes) and any("session ended" in n for n in r.notes)


def test_pause_item_sends_resume_while_paused():
    h, r, _ = helper(S(phase="stop", cycle="clean"))
    h.fetch()
    h.apply()
    assert h.items["pause"].title == "Resume"
    h.items["pause"].callback(None)
    assert h.client.sent == ["resume"]


def test_sign_out_is_available_whenever_a_session_is_held():
    h, r, _ = helper(error=mb.Unreachable("Dustboard is not running at x"))
    h.fetch()
    h.apply()
    assert h.signout.callback                                        # a failed poll does not grey it out
    h.client.session = False
    h.shown_stamp = -1
    h.apply()
    assert h.signout.callback is None
