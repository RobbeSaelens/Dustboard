"""The MQTT / Home Assistant bridge, with a fake paho client and a fake robot: no network, no broker."""

import asyncio
import json
import logging

import pytest

from dustboard.features import mqtt_bridge as mb
from tests.test_server import make_client

PASSWORD = "SECRET-BROKER-PASSWORD"
BLID = "ABC123"


class RC:
    def __init__(self, failure=False, text="Success"):
        self.is_failure, self.text = failure, text

    def __str__(self):
        return self.text


class FakeClient:
    instances: list = []
    connack = RC()
    connect_error: Exception | None = None

    def __init__(self, client_id):
        self.client_id = client_id
        self.published: list[tuple[str, str, bool]] = []
        self.subscribed: list[str] = []
        self.will = None
        self.auth = None
        self.tls = False
        self.disconnected = False
        self.loop_running = False
        FakeClient.instances.append(self)

    def username_pw_set(self, user, password=None):
        self.auth = (user, password)

    def tls_set(self):
        self.tls = True

    def will_set(self, topic, payload, qos=0, retain=False):
        self.will = (topic, payload, retain)

    def reconnect_delay_set(self, min_delay, max_delay):
        pass

    def connect(self, host, port, keepalive=60):
        self.host = (host, port)
        if self.connect_error:
            raise self.connect_error

    def connect_async(self, host, port, keepalive=60):
        self.host = (host, port)

    def loop_start(self):
        self.loop_running = True
        self.on_connect(self, None, None, self.connack, None)    # the "broker" answers at once

    def loop_stop(self):
        self.loop_running = False

    def disconnect(self):
        self.disconnected = True

    def subscribe(self, topic, qos=0):
        self.subscribed.append(topic)

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, retain))
        return type("Info", (), {"wait_for_publish": lambda self, timeout=None: None})()

    def last(self, topic):
        return [p for t, p, _ in self.published if t == topic][-1]


class FakeRobot:
    def __init__(self):
        self.subscribers = []
        self.commands = []
        self.snap = {"phase": "charge", "cycle": "none", "error": 0, "errorTitle": None, "battery": 80, "sqm": 12.5,
                     "binPresent": True, "robotOnline": True}

    def subscribe(self, fn):
        if fn not in self.subscribers:
            self.subscribers.append(fn)

    def snapshot(self):
        return dict(self.snap)

    def emit(self, kind, data=None):
        for fn in list(self.subscribers):
            fn(kind, data)

    async def command(self, name, initiator="localApp"):
        self.commands.append(name)
        return True


class Msg:
    def __init__(self, topic, payload, retain=False):
        self.topic, self.payload, self.retain = topic, payload.encode(), retain


@pytest.fixture(autouse=True)
def fake_paho(monkeypatch):
    FakeClient.instances = []
    FakeClient.connack = RC()
    FakeClient.connect_error = None
    monkeypatch.setattr(mb, "new_client", FakeClient)


@pytest.fixture(autouse=True)
def own_features(configured):
    """conftest copies DEFAULTS shallowly, so the "features" dict would be shared between tests."""
    configured["features"] = {}


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


async def running(configured, **settings):
    """A logged-in test client plus a connected bridge on a fake robot."""
    box = configured.feature("mqtt", mb.DEFAULTS)
    box.update({"enabled": True, "host": "broker.local", "password": PASSWORD, **settings})
    client, ctx = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    robot = FakeRobot()
    mb.on_robot(ctx, robot)
    await settle()
    return client, ctx, robot


# ---------------- settings and validation ----------------
@pytest.mark.parametrize("change", [
    {"host": "bad host!"}, {"host": "a/b"}, {"host": ""}, {"port": 0}, {"port": 70000}, {"port": "1883"}, {"port": True},
    {"prefix": "a#b"}, {"prefix": "a/+/b"}, {"prefix": ""}, {"prefix": "/lead"}, {"prefix": "trail/"}, {"prefix": "a//b"},
    {"discovery_prefix": "home assistant"}, {"discovery_prefix": "#"}, {"enabled": "yes"}, {"tls": 1}, {"nope": 1},
])
async def test_put_rejects_bad_settings(configured, change):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    body = {"enabled": True, "host": "broker.local", **change}
    r = await client.put("/api/mqtt", json=body)
    assert r.status == 400 and "error" in await r.json()
    assert configured.feature("mqtt", mb.DEFAULTS)["host"] == ""               # nothing was saved
    await client.close()


async def test_routes_need_the_login(configured):
    client, _ = await make_client(configured)
    assert (await client.get("/api/mqtt")).status == 401
    assert (await client.put("/api/mqtt", json={})).status == 401
    assert (await client.post("/api/mqtt/test", json={})).status == 401
    await client.close()


async def test_nothing_connects_while_disabled_or_hostless(configured):
    client, ctx = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    mb.on_robot(ctx, FakeRobot())
    assert FakeClient.instances == []
    await client.put("/api/mqtt", json={"enabled": False, "host": "broker.local"})
    await client.put("/api/mqtt", json={"enabled": False, "host": ""})
    assert FakeClient.instances == []
    await client.close()


async def test_password_is_write_only(configured, caplog):
    caplog.set_level(logging.DEBUG)
    client, ctx = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    mb.on_robot(ctx, FakeRobot())
    r = await client.put("/api/mqtt", json={"enabled": True, "host": "broker.local", "username": "ha", "password": PASSWORD})
    body = await r.json()
    assert r.status == 200 and body["has_password"] is True and "password" not in body
    # empty password on a later save keeps the saved one
    r2 = await client.put("/api/mqtt", json={"enabled": True, "host": "broker.local", "username": "ha", "password": "", "prefix": "other"})
    assert (await r2.json())["has_password"] is True
    assert configured.feature("mqtt")["password"] == PASSWORD
    assert FakeClient.instances[-1].auth == ("ha", PASSWORD)                    # and it was really used
    texts = [await (await client.get(p)).text() for p in ("/api/mqtt", "/api/config", "/api/about")]
    texts += [await r.text(), await r2.text(), caplog.text]
    assert all(PASSWORD not in t for t in texts)
    await client.close()


async def test_saved_password_never_follows_a_changed_destination(configured):
    configured.feature("mqtt", mb.DEFAULTS).update({"host": "broker.local", "username": "ha", "password": PASSWORD})
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    r = await client.put("/api/mqtt", json={"host": "evil.example", "enabled": False})
    assert (await r.json())["has_password"] is False
    assert configured.feature("mqtt")["password"] == ""
    await client.close()


async def test_test_endpoint(configured, caplog):
    caplog.set_level(logging.DEBUG)
    configured.feature("mqtt", mb.DEFAULTS).update({"host": "broker.local", "username": "ha", "password": PASSWORD})
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})

    r = await client.post("/api/mqtt/test", json={})                           # saved settings, saved password
    assert await r.json() == {"ok": True, "error": None}
    probe = FakeClient.instances[-1]
    assert probe.auth == ("ha", PASSWORD) and probe.host == ("broker.local", 1883) and probe.disconnected

    await client.post("/api/mqtt/test", json={"host": "other.local"})          # another host: saved password not sent
    assert FakeClient.instances[-1].auth == ("ha", None)

    FakeClient.connack = RC(True, f"Not authorized {PASSWORD}")
    bad = await (await client.post("/api/mqtt/test", json={})).json()
    assert bad["ok"] is False and "Not authorized" in bad["error"] and PASSWORD not in bad["error"]

    FakeClient.connect_error = OSError("Connection refused")
    refused = await (await client.post("/api/mqtt/test", json={})).json()
    assert refused["ok"] is False and "broker.local:1883" in refused["error"]

    assert (await client.post("/api/mqtt/test", json={"host": ""})).status == 400
    assert PASSWORD not in caplog.text
    assert configured.feature("mqtt")["host"] == "broker.local"                # testing saves nothing
    await client.close()


# ---------------- discovery and state ----------------
async def test_connect_publishes_discovery_availability_and_state(configured):
    client, ctx, robot = await running(configured)
    fc = FakeClient.instances[0]
    h = mb.robot_hash(BLID)
    assert fc.will == (f"dustboard/{h}/availability", "offline", True)
    assert fc.subscribed == [f"dustboard/{h}/vacuum/set"]
    assert fc.last(f"dustboard/{h}/availability") == "online"
    assert (await (await client.get("/api/mqtt")).json())["status"]["connected"] is True

    configs = {t: json.loads(p) for t, p, retained in fc.published if t.startswith("homeassistant/")}
    assert all(retained for t, _, retained in fc.published if t.startswith("homeassistant/"))
    assert sorted(t.split("/")[1] + ":" + t.split("/")[3] for t in configs) == [
        "binary_sensor:bin", "binary_sensor:online", "sensor:battery", "sensor:error", "sensor:last_area", "vacuum:vacuum"]
    ids = [c["unique_id"] for c in configs.values()]
    assert len(set(ids)) == 6 and all(h in i for i in ids)
    assert BLID not in json.dumps(fc.published)                                # never the raw robot id, anywhere
    vac = configs[f"homeassistant/vacuum/dustboard_{h}/vacuum/config"]
    assert vac["command_topic"] == f"dustboard/{h}/vacuum/set" and vac["state_topic"] == f"dustboard/{h}/vacuum/state"
    assert vac["payload_return_to_base"] == "return_to_base"
    assert json.loads(fc.last(f"dustboard/{h}/vacuum/state")) == {"state": "docked"}
    assert fc.last(f"dustboard/{h}/battery") == "80" and fc.last(f"dustboard/{h}/bin") == "ON"
    assert fc.last(f"dustboard/{h}/last_area") == "12.5" and fc.last(f"dustboard/{h}/error") == "No error"
    await client.close()
    mb.on_stop(ctx)


async def test_custom_prefixes(configured):
    client, ctx, _ = await running(configured, prefix="my/robots", discovery_prefix="ha")
    topics = [t for t, _, _ in FakeClient.instances[0].published]
    assert any(t.startswith("ha/vacuum/") for t in topics) and any(t.startswith("my/robots/") for t in topics)
    await client.close()
    mb.on_stop(ctx)


@pytest.mark.parametrize("snap, expected", [
    ({"phase": "run"}, "cleaning"), ({"phase": "charge"}, "docked"), ({"phase": "evac"}, "docked"),
    ({"phase": "hmPostMsn"}, "docked"), ({"phase": "hmUsrDock"}, "paused"), ({"phase": "hmMidMsn"}, "returning"),
    ({"phase": "stuck"}, "error"), ({"phase": "stop", "cycle": "none"}, "idle"), ({"phase": "stop", "cycle": "quick"}, "paused"),
    ({"phase": "run", "error": 17}, "error"), ({"phase": None}, "idle"), ({"phase": "somethingNew"}, "idle"),
])
def test_phase_mapping(snap, expected):
    assert mb.vacuum_state(snap) == expected


async def test_state_is_debounced_and_only_changes_are_published(configured, monkeypatch):
    monkeypatch.setattr(mb, "MIN_PUBLISH_GAP_S", 0.05)
    client, ctx, robot = await running(configured)
    fc = FakeClient.instances[0]
    h = mb.robot_hash(BLID)
    before = len(fc.published)

    robot.emit("state")                                                         # nothing changed: nothing published
    await asyncio.sleep(0.1)
    assert len(fc.published) == before

    robot.snap.update(phase="run", battery=79)
    for kind in ("phase", "state", "event", "state", "state"):                  # a burst of notifications
        robot.emit(kind)
    robot.emit("position", {"x": 1})
    await asyncio.sleep(0.15)
    new = fc.published[before:]
    assert sorted(t.rsplit("/", 1)[-1] for t, _, _ in new) == ["battery", "state"]    # only the two that changed, once each
    assert json.loads(fc.last(f"dustboard/{h}/vacuum/state")) == {"state": "cleaning"}
    await client.close()
    mb.on_stop(ctx)


# ---------------- incoming commands ----------------
@pytest.mark.parametrize("payload, expected", [
    ("start", "start"), ("pause", "pause"), ("stop", "stop"), ("return_to_base", "dock"), ("locate", "find"),
])
async def test_commands_map_to_known_robot_commands(configured, payload, expected):
    from dustboard.app import COMMANDS

    client, ctx, robot = await running(configured)
    ctx.mqtt_bridge.on_message(None, None, Msg(ctx.mqtt_bridge.command_topic(), payload))
    await settle()
    assert robot.commands == [expected] and expected in COMMANDS
    await client.close()
    mb.on_stop(ctx)


async def test_start_resumes_a_paused_mission(configured):
    client, ctx, robot = await running(configured)
    robot.snap.update(phase="stop", cycle="quick")
    ctx.mqtt_bridge.on_message(None, None, Msg(ctx.mqtt_bridge.command_topic(), "start"))
    await settle()
    assert robot.commands == ["resume"]
    await client.close()
    mb.on_stop(ctx)


@pytest.mark.parametrize("payload", ["clean_rooms", "evac", "spot", "resume", "dock", "START ", '{"command": "start"}', "", "rm -rf /"])
async def test_everything_else_is_ignored(configured, payload):
    client, ctx, robot = await running(configured)
    bridge = ctx.mqtt_bridge
    if payload != "START ":
        bridge.on_message(None, None, Msg(bridge.command_topic(), payload))
    bridge.on_message(None, None, Msg("dustboard/other/vacuum/set", "start"))             # wrong topic
    bridge.on_message(None, None, Msg(bridge.command_topic(), "start", retain=True))      # retained: never replayed
    await settle()
    assert robot.commands == []
    await client.close()
    mb.on_stop(ctx)


# ---------------- lifecycle ----------------
async def test_reconfigure_and_stop_close_the_connection(configured):
    client, ctx, robot = await running(configured)
    first = FakeClient.instances[0]
    r = await client.put("/api/mqtt", json={"enabled": True, "host": "broker.local", "port": 1884})
    assert (await r.json())["status"]["connected"] is True
    second = FakeClient.instances[-1]
    assert first is not second and first.disconnected and not first.loop_running and second.host == ("broker.local", 1884)
    assert ("dustboard/%s/availability" % mb.robot_hash(BLID), "offline", True) in first.published    # a clean goodbye

    await client.put("/api/mqtt", json={"enabled": False})
    assert second.disconnected and ctx.mqtt_bridge.client is None
    assert len(FakeClient.instances) == 2                                       # switching off made no new connection

    await client.put("/api/mqtt", json={"enabled": True})
    mb.on_stop(ctx)
    assert FakeClient.instances[-1].disconnected and robot.subscribers == []
    await client.close()


async def test_failed_login_is_reported_not_retried_forever(configured):
    FakeClient.connack = RC(True, "Not authorized")
    client, ctx, _ = await running(configured)
    status = (await (await client.get("/api/mqtt")).json())["status"]
    assert status["connected"] is False and "Not authorized" in status["error"] and PASSWORD not in status["error"]
    assert FakeClient.instances[0].subscribed == []
    await client.close()
    mb.on_stop(ctx)
