"""Install-as-app files and Web Push, with no robot, no network and a fake pywebpush."""

import json
import time

import pytest

from dustboard import server
from dustboard.features import push
from tests.test_server import make_client

SUB = {"endpoint": "https://fcm.googleapis.com/abc", "keys": {"p256dh": "BPkey", "auth": "authkey"}}
PRIVATE = "SECRET-VAPID-PRIVATE-KEY"


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


class FakeWebPushException(Exception):
    def __init__(self, status):
        super().__init__("push failed")
        self.response = FakeResponse(status)


@pytest.fixture
def fake_push(monkeypatch):
    calls = []
    outcomes = {}

    def fake_webpush(subscription_info, data, vapid_private_key, vapid_claims, ttl, timeout=None):
        calls.append({"sub": subscription_info, "data": json.loads(data), "key": vapid_private_key, "claims": vapid_claims, "timeout": timeout})
        status = outcomes.get(subscription_info["endpoint"])
        if status:
            raise FakeWebPushException(status)

    monkeypatch.setattr(push, "webpush", fake_webpush)
    monkeypatch.setattr(push, "WebPushException", FakeWebPushException)
    monkeypatch.setattr(push, "_generate_keys", lambda: (PRIVATE, "PUBLIC-KEY"))
    fake_webpush.calls, fake_webpush.outcomes = calls, outcomes
    return fake_webpush


async def logged_in(configured):
    client, ctx = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    return client, ctx


async def test_pwa_files_load_before_login(configured):
    client, _ = await make_client(configured)
    m = await client.get("/manifest.webmanifest")
    assert m.status == 200 and "manifest+json" in m.headers["Content-Type"]
    manifest = await m.json(content_type=None)
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    assert {i["purpose"] for i in manifest["icons"]} == {"any", "maskable"}

    sw = await client.get("/sw.js")
    assert sw.status == 200 and sw.headers["Service-Worker-Allowed"] == "/" and "no-cache" in sw.headers["Cache-Control"]
    assert "javascript" in sw.headers["Content-Type"]

    for name in ("icon-192.png", "icon-512.png", "maskable-512.png", "apple-touch-icon.png"):
        r = await client.get(f"/icons/{name}")
        assert r.status == 200 and (await r.read()).startswith(b"\x89PNG"), name
    assert (await client.get("/icons/nope.png")).status == 404
    assert (await client.get("/icons/..%2Findex.html")).status in (404, 400)
    await client.close()


async def test_service_worker_never_touches_the_api(configured):
    client, _ = await make_client(configured)
    source = await (await client.get("/sw.js")).text()
    assert 'startsWith("/api/")) return' in source                      # /api/* is left to the network, untouched
    shell = source.split("const SHELL = ")[1].split(";")[0]
    assert "/api" not in shell and "index" not in shell
    await client.close()


async def test_pwa_js_is_served_with_the_other_features(configured):
    client, _ = await logged_in(configured)
    body = await (await client.get("/features.js")).text()
    assert "addSettingsSection" in body and "isSecureContext" in body and "beforeinstallprompt" in body
    await client.close()


async def test_status_without_pywebpush(configured, monkeypatch):
    monkeypatch.setattr(push, "webpush", None)
    client, _ = await logged_in(configured)
    assert (await client.get("/api/push/status")).status == 200
    body = await (await client.get("/api/push/status")).json()
    assert body["available"] is False and "pywebpush" in body["reason"] and set(body) == {"available", "reason"}
    assert (await client.post("/api/push/subscribe", json=SUB)).status == 503
    assert configured.feature("push").get("vapid_private") in (None, "")     # nothing was generated
    await client.close()


async def test_push_routes_need_the_login(configured, fake_push):
    client, _ = await make_client(configured)
    assert (await client.get("/api/push/status")).status == 401
    assert (await client.post("/api/push/subscribe", json=SUB)).status == 401
    await client.close()


async def test_status_makes_keys_once_and_hides_the_private_one(configured, fake_push):
    client, _ = await logged_in(configured)
    body = await (await client.get("/api/push/status")).json()
    assert body == {"available": True, "https": False, "subscribed_count": 0, "public_key": "PUBLIC-KEY"}
    assert PRIVATE not in json.dumps(body)
    assert configured.feature("push")["vapid_private"] == PRIVATE
    assert PRIVATE in (configured.path.read_text())                         # saved, so the keys survive a restart
    https = await (await client.get("/api/push/status", headers={"X-Forwarded-Proto": "https"})).json()
    assert https["https"] is True
    await client.close()


@pytest.mark.parametrize("bad", [
    {}, [], "x", {"endpoint": "http://push.example.net/a", "keys": {"p256dh": "a", "auth": "b"}},
    {"endpoint": "https://fcm.googleapis.com/a"}, {"endpoint": "https://fcm.googleapis.com/a", "keys": {"p256dh": "a"}},
    {"endpoint": "https://fcm.googleapis.com/a", "keys": {"p256dh": 1, "auth": "b"}},
    {"endpoint": "https://127.0.0.1/a", "keys": {"p256dh": "a", "auth": "b"}},
    {"endpoint": "https://localhost/a", "keys": {"p256dh": "a", "auth": "b"}},
])
async def test_subscribe_validates(configured, fake_push, bad):
    client, _ = await logged_in(configured)
    assert (await client.post("/api/push/subscribe", json=bad)).status == 400
    assert (await (await client.get("/api/push/status")).json())["subscribed_count"] == 0
    await client.close()


async def test_subscribe_unsubscribe_and_cap(configured, fake_push):
    client, _ = await logged_in(configured)
    assert (await client.post("/api/push/subscribe", json=SUB)).status == 200
    assert (await client.post("/api/push/subscribe", json=SUB)).status == 200       # same device again: still one
    assert (await (await client.get("/api/push/status")).json())["subscribed_count"] == 1
    for i in range(19):
        sub = {"endpoint": f"https://fcm.googleapis.com/{i}", "keys": {"p256dh": "k", "auth": "a"}}
        assert (await client.post("/api/push/subscribe", json=sub)).status == 200
    extra = {"endpoint": "https://fcm.googleapis.com/extra", "keys": {"p256dh": "k", "auth": "a"}}
    assert (await client.post("/api/push/subscribe", json=extra)).status == 409
    assert (await client.post("/api/push/subscribe", json=SUB)).status == 200       # re-subscribing is allowed at the cap
    assert (await client.post("/api/push/unsubscribe", json={"endpoint": SUB["endpoint"]})).status == 200
    assert (await (await client.get("/api/push/status")).json())["subscribed_count"] == 19
    await client.close()


async def test_test_push_sends_and_drops_gone_subscriptions(configured, fake_push):
    client, _ = await logged_in(configured)
    assert (await client.post("/api/push/test")).status == 409                      # nobody subscribed
    other = {"endpoint": "https://fcm.googleapis.com/gone", "keys": {"p256dh": "k", "auth": "a"}}
    await client.post("/api/push/subscribe", json=SUB)
    await client.post("/api/push/subscribe", json=other)
    fake_push.outcomes[other["endpoint"]] = 410
    r = await client.post("/api/push/test")
    assert r.status == 200 and (await r.json())["sent"] == 1
    assert {c["sub"]["endpoint"] for c in fake_push.calls} == {SUB["endpoint"], other["endpoint"]}
    assert fake_push.calls[0]["key"] == PRIVATE and fake_push.calls[0]["claims"]["sub"].startswith("mailto:")
    assert (await (await client.get("/api/push/status")).json())["subscribed_count"] == 1
    assert "gone" not in configured.path.read_text()                                # the drop was saved
    await client.close()


async def test_other_errors_keep_the_subscription_and_never_raise(configured, fake_push, caplog):
    client, _ = await logged_in(configured)
    await client.post("/api/push/subscribe", json=SUB)
    fake_push.outcomes[SUB["endpoint"]] = 500
    r = await client.post("/api/push/test")
    assert r.status == 200
    assert (await (await client.get("/api/push/status")).json())["subscribed_count"] == 1
    assert PRIVATE not in caplog.text
    await client.close()


class FakeRobot:
    def __init__(self):
        self.subscribers = []

    def subscribe(self, fn):
        self.subscribers.append(fn)

    def emit(self, kind, data=None):
        for fn in self.subscribers:
            fn(kind, data)


def wait_for(cond):
    for _ in range(100):
        if cond():
            return True
        time.sleep(0.02)
    return False


async def test_robot_events_with_notify_are_pushed(configured, fake_push):
    client, ctx = await logged_in(configured)
    await client.post("/api/push/subscribe", json=SUB)
    robot = FakeRobot()
    push.on_robot(ctx, robot)
    robot.emit("event", {"text": "quiet", "notify": False})
    robot.emit("phase", {"notify": True})
    robot.emit("event", {"text": "Robo is stuck", "notify": True})
    assert wait_for(lambda: len(fake_push.calls) == 1)
    time.sleep(0.1)
    assert len(fake_push.calls) == 1 and fake_push.calls[0]["data"]["body"] == "Robo is stuck"
    await client.close()


async def test_sending_never_raises_into_the_robot(configured, fake_push, monkeypatch):
    client, ctx = await logged_in(configured)
    await client.post("/api/push/subscribe", json=SUB)

    def boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(push, "webpush", boom)
    robot = FakeRobot()
    push.on_robot(ctx, robot)
    robot.emit("event", {"text": "x", "notify": True})                              # returns at once, raises nothing
    assert push.send_all(ctx, "t", "b") == 0
    await client.close()


def test_on_robot_does_nothing_without_pywebpush(monkeypatch):
    monkeypatch.setattr(push, "webpush", None)
    robot = FakeRobot()
    push.on_robot(None, robot)
    assert robot.subscribers == []


def test_load_features_includes_both():
    names = {f.__name__.rsplit(".", 1)[-1] for f in server.load_features()}
    assert {"pwa", "push"} <= names


def test_only_real_push_services_are_accepted():
    from dustboard.features.push import clean_subscription

    keys = {"p256dh": "k", "auth": "a"}
    ok = ["https://fcm.googleapis.com/fcm/send/abc", "https://updates.push.services.mozilla.com/wpush/v2/x",
          "https://web.push.apple.com/abc", "https://db5p.notify.windows.com/?token=x"]
    for endpoint in ok:
        assert clean_subscription({"endpoint": endpoint, "keys": keys}) is not None, endpoint
    for endpoint in ["https://127.1/", "https://2130706433/", "https://0x7f000001/", "https://10.1/", "https://0/", "https://localtest.me/",
                     "https://evil.example/fcm.googleapis.com", "https://fcm.googleapis.com.evil.example/x", "http://fcm.googleapis.com/x"]:
        assert clean_subscription({"endpoint": endpoint, "keys": keys}) is None, endpoint


def test_buy_links_must_be_https():
    from dustboard.features.insights import safe_url

    assert safe_url("https://shop.example/x") == "https://shop.example/x"
    for bad in ("javascript:alert(1)", "http://shop.example", "data:text/html,x", None, 5, "https://" + "a" * 600):
        assert safe_url(bad) is None


async def test_pushes_have_a_timeout_and_follow_the_quiet_hours(configured, fake_push):
    client, ctx = await logged_in(configured)
    await client.post("/api/push/subscribe", json=SUB)
    robot = FakeRobot()
    robot._gate_allows = lambda ev: ev.get("kind") != "started"       # what the notification settings decide
    push.on_robot(ctx, robot)
    robot.emit("event", {"text": "Cleaning started", "notify": True, "kind": "started"})
    robot.emit("event", {"text": "Finished", "notify": True, "kind": "done"})
    assert wait_for(lambda: len(fake_push.calls) == 1)
    assert fake_push.calls[0]["data"]["body"] == "Finished" and fake_push.calls[0]["timeout"] == 10
