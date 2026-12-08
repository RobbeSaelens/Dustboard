"""The web layer, with no robot and no network: login, setup wizard, settings, cross-site protection."""

import pytest
from aiohttp.test_utils import TestClient, TestServer

import dustboard.server as server
from dustboard import auth
from dustboard.config import load_config
from dustboard.creds import get_password


async def make_client(cfg=None):
    cfg = cfg if cfg is not None else load_config()
    ctx = server.Context(cfg)

    async def no_robot():
        ctx.sn = None

    ctx.start_robot = no_robot                          # the cloud connection is not under test here
    client = TestClient(TestServer(server.make_app(ctx)))
    await client.start_server()
    return client, ctx


async def test_unconfigured_everything_goes_to_setup():
    client, _ = await make_client()
    r = await client.get("/", allow_redirects=False)
    assert r.status == 302 and r.headers["Location"] == "/setup"
    assert (await client.get("/api/state")).status == 503
    assert (await client.get("/setup")).status == 200
    assert (await client.get("/login", allow_redirects=False)).status == 302
    await client.close()


async def test_setup_needs_the_code_and_is_rate_limited():
    client, ctx = await make_client()
    r = await client.post("/api/setup/login", json={"email": "a@b.co", "password": "x", "country": "BE"})
    assert r.status == 401                              # no code, no setup
    for _ in range(5):
        assert (await client.post("/api/setup/unlock", json={"code": "AAAA-BBBB"})).status == 401
    assert (await client.post("/api/setup/unlock", json={"code": ctx.setup_code})).status == 429
    await client.close()


class FakeAccount:
    robots = {"BLID1": type("E", (), {"sku": "Y351040", "name": "Robo"})(),
              "BLID2": type("E", (), {"sku": "R980020", "name": "Old classic"})()}


async def test_full_setup_flow(monkeypatch):
    async def fake_login(session, email, password, country):
        assert (email, password, country) == ("me@example.com", "pw", "BE")
        return FakeAccount()

    monkeypatch.setattr(server.CloudAccount, "login", staticmethod(fake_login))
    client, ctx = await make_client()
    assert (await client.post("/api/setup/unlock", json={"code": ctx.setup_code.lower()})).status == 200
    r = await client.post("/api/setup/login", json={"email": "me@example.com", "password": "pw", "country": "BE"})
    robots = (await r.json())["robots"]
    assert [x["supported"] for x in robots] == [True, False]

    bad = await client.post("/api/setup/finish", json={"blid": "BLID2", "access_code": "a decent code"})
    assert bad.status == 409                            # Classic robots are not supported yet
    weak = await client.post("/api/setup/finish", json={"blid": "BLID1", "access_code": "short"})
    assert weak.status == 400

    ok = await client.post("/api/setup/finish", json={"blid": "BLID1", "access_code": "a decent code", "ntfy_topic": "my-topic"})
    assert ok.status == 200
    assert get_password("me@example.com") == "pw"          # saved outside config.json
    saved = load_config()
    assert saved.configured and saved["blid"] == "BLID1" and saved["ntfy_topic"] == "my-topic"
    assert "pw" not in saved.path.read_text()

    assert (await client.get("/api/config")).status == 200         # the finish response logged us in
    assert (await client.get("/setup")).status == 404              # setup cannot be claimed twice
    await client.close()


async def test_login_cookie_and_logout(configured):
    client, _ = await make_client(configured)
    assert (await client.get("/api/config")).status == 401
    assert (await client.post("/api/login", json={"code": "nope"})).status == 401
    ok = await client.post("/api/login", json={"code": "correct horse"})
    assert ok.status == 200
    set_cookie = ok.headers["Set-Cookie"]
    assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie
    assert (await client.get("/api/config")).status == 200
    await client.post("/api/logout", json={})
    assert (await client.get("/api/config")).status == 401
    await client.close()


async def test_old_token_link_logs_in_once(configured):
    client, _ = await make_client(configured)
    r = await client.get("/?token=correct horse#x", allow_redirects=False)
    assert r.status == 302 and r.headers["Location"] == "/" and auth.COOKIE in r.headers["Set-Cookie"]
    client.session.cookie_jar.clear()
    bad = await client.get("/?token=wrong", allow_redirects=False)
    assert bad.headers["Location"] == "/login"
    await client.close()


async def test_cross_site_writes_are_refused(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    evil = await client.patch("/api/config", json={"ntfy_topic": "x"}, headers={"Origin": "http://evil.example"})
    assert evil.status == 403
    same = await client.patch("/api/config", json={"ntfy_topic": "x"}, headers={"Origin": f"http://{client.host}:{client.port}"})
    assert same.status == 200
    await client.close()


async def test_changing_the_code_signs_everyone_out(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    other = TestClient(TestServer(client.server.app))
    await other.start_server()
    await other.post("/api/login", json={"code": "correct horse"})
    r = await client.post("/api/access", json={"current": "correct horse", "new": "a brand new code"})
    assert r.status == 200
    assert (await client.get("/api/config")).status == 200          # this device stays signed in
    assert (await other.get("/api/config")).status == 401            # the other one is out
    assert (await client.post("/api/access", json={"current": "correct horse", "new": "another new code"})).status == 401
    await other.close()
    await client.close()


async def test_config_patch_rules(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.patch("/api/config", json={"token": "x"})).status == 400
    r = await client.patch("/api/config", json={"lan_access": True})
    body = await r.json()
    assert r.status == 200 and body["restart_required"] is True and body["config"]["lan_access"] is True
    cfg = (await (await client.get("/api/config")).json())["config"]
    assert "access" not in cfg and "session_secret" not in cfg
    await client.close()


async def test_forget_resets_to_setup(configured):
    client, ctx = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.post("/api/connection/forget", json={"code": "wrong"})).status == 401
    assert (await client.post("/api/connection/forget", json={"code": "correct horse"})).status == 200
    assert not load_config().configured and ctx.setup_code
    assert (await client.get("/", allow_redirects=False)).headers["Location"] == "/setup"
    await client.close()


@pytest.mark.parametrize("path", ["/logo.svg", "/theme.css", "/login"])
async def test_public_assets_need_no_login(configured, path):
    client, _ = await make_client(configured)
    assert (await client.get(path, allow_redirects=False)).status == 200
    await client.close()


async def test_code_reset_from_the_command_line_applies_to_a_running_server(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.get("/api/config")).status == 200

    import io
    from contextlib import redirect_stdout

    buf = io.StringIO()
    with redirect_stdout(buf):
        server.reset_code(generate=True)
    new_code = buf.getvalue().split("New access code: ")[1].split()[0]

    assert (await client.get("/api/config")).status == 401                      # old session is gone
    assert (await client.post("/api/login", json={"code": "correct horse"})).status == 401
    assert (await client.post("/api/login", json={"code": new_code})).status == 200
    await client.close()


async def test_proxy_header_only_counts_from_a_local_proxy_and_redirects_stay_local():
    from types import SimpleNamespace

    ask = lambda peer, xff: SimpleNamespace(remote=peer, headers={"X-Forwarded-For": xff})  # noqa: E731
    assert server._client_key(ask("127.0.0.1", "6.6.6.6, 100.64.0.9")) == "100.64.0.9"     # behind tailscale serve or Caddy: the proxy's own entry, not the caller's
    assert server._client_key(ask("192.168.0.50", "6.6.6.6")) == "192.168.0.50"            # a LAN device cannot pick its own identity
    out = server._clean_url(SimpleNamespace(path="//evil.example/x", query={"token": "a", "k": "v"}))
    assert out == "/evil.example/x?k=v" and not out.startswith("//")                         # never a protocol-relative redirect


async def test_reset_code_also_replaces_the_webhook_token_in_a_running_server(configured):
    configured.feature("hooks")["token"] = "OLD-TOKEN"
    configured.save()
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    import io
    from contextlib import redirect_stdout

    with redirect_stdout(io.StringIO()):
        server.reset_code(generate=True)
    on_disk = load_config().feature("hooks")["token"]
    assert on_disk != "OLD-TOKEN"
    assert (await client.get("/api/config")).status == 401                      # loads the reset into the running server
    assert configured.feature("hooks")["token"] == on_disk                      # the old webhook address stopped working
    configured["robot_name"] = "Renamed"
    configured.save()                                                           # a later save must not undo the reset
    assert load_config().feature("hooks")["token"] == on_disk
    await client.close()


async def test_a_background_save_cannot_restore_a_reset_access_code(configured):
    import io
    from contextlib import redirect_stdout

    client, _ = await make_client(configured)
    old_hash = configured["access"]
    with redirect_stdout(io.StringIO()):
        server.reset_code(generate=True)
    configured["robot_name"] = "Renamed"                                        # e.g. the robot was renamed in the iRobot app
    configured.save()                                                           # no request in between
    assert load_config()["access"] != old_hash
    await client.close()


async def test_forget_checks_the_code_with_the_same_lockout_as_login(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    codes = [(await client.post("/api/connection/forget", json={"code": f"wrong {i}"})).status for i in range(8)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429] * 3
    assert load_config().configured                                             # nothing was wiped
    await client.close()


async def test_open_event_streams_end_when_the_code_changes(configured):
    import asyncio

    class FakeRobot:
        listeners: set = set()

        def snapshot(self):
            return {"phase": "idle"}

        async def stop(self):
            pass

    robot = FakeRobot()
    robot.listeners = set()
    client, ctx = await make_client(configured)
    ctx.sn = robot
    await client.post("/api/login", json={"code": "correct horse"})
    cookie = client.session.cookie_jar.filter_cookies(client.make_url("/"))["dustboard_session"].value
    stream = await client.get("/api/events", headers={"Cookie": f"dustboard_session={cookie}"})
    await stream.content.readline()                                             # the first state frame
    assert (await client.post("/api/access", json={"current": "correct horse", "new": "another long code"})).status == 200
    for q in list(robot.listeners):
        q.put_nowait({"type": "event", "text": "LATE-PRIVATE-EVENT"})
    rest = await asyncio.wait_for(stream.content.read(), timeout=5)            # the server ends the stream
    assert b"LATE-PRIVATE-EVENT" not in rest
    await client.close()
