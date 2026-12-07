"""Home Assistant / MQTT bridge with HA MQTT discovery.

Settings live in cfg.feature("mqtt"). While `enabled` is false, or no host is set, or the robot is not set up,
nothing connects. The password is write-only: no endpoint, log line or error text ever contains it.

Threads: paho runs its own network thread (loop_start). Its callbacks never touch Dustboard state; they hand
over to the asyncio loop with call_soon_threadsafe / run_coroutine_threadsafe.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import secrets
import threading
import time
from typing import Any

import paho.mqtt.client as mqtt
from aiohttp import web

from ..app import COMMANDS

log = logging.getLogger("dustboard")

DEFAULTS: dict[str, Any] = {
    "enabled": False, "host": "", "port": 1883, "username": "", "password": "", "tls": False,
    "prefix": "dustboard", "discovery_prefix": "homeassistant",
}
HOST_RE = re.compile(r"^[A-Za-z0-9.:-]{1,253}$")                # hostnames, IPv4 and IPv6; no wildcards, no slashes
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$")    # letters digits - _ and single inner slashes
MIN_PUBLISH_GAP_S = 1.0
TEST_TIMEOUT_S = 8.0

# What Home Assistant sends (payload_* in the discovery config) -> a name in dustboard.app.COMMANDS.
# Nothing with free-form input (no clean_rooms, no send_command) is reachable over MQTT.
VACUUM_COMMANDS = {"start": "start", "pause": "pause", "stop": "stop", "return_to_base": "dock", "locate": "find"}

# Robot phase -> Home Assistant vacuum state. Assumptions:
#  - hmPostMsn ("going home, finished") is mapped to docked as specified, although the robot is still driving.
#  - hmUsrDock (you pressed Dock) is mapped to paused as specified.
#  - "stop" is idle, except in the middle of a mission (cycle is not "none"): then it is a pause, so HA offers resume.
#  - an error code on the robot always wins over the phase.
#  - base-station work (pad wash, drying, refill, map update) is docked; an unknown phase is idle.
PHASE_STATE = {
    "run": "cleaning", "charge": "docked", "evac": "docked", "hmPostMsn": "docked",
    "padWash": "docked", "padDry": "docked", "refill": "docked", "mapupd": "docked",
    "pause": "paused", "hmUsrDock": "paused", "hmMidMsn": "returning", "hmUsrChrg": "returning",
    "stuck": "error", "chargingerror": "error", "chgerr": "error", "stop": "idle",
}


def vacuum_state(snap: dict[str, Any]) -> str:
    if snap.get("error"):
        return "error"
    phase = snap.get("phase")
    if phase == "stop" and snap.get("cycle") not in (None, "none"):
        return "paused"
    return PHASE_STATE.get(phase, "idle")


def robot_hash(robot_id: str) -> str:
    return hashlib.sha256(robot_id.encode()).hexdigest()[:10]


def new_client(client_id: str) -> mqtt.Client:
    return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)


# ---------------- settings ----------------
def validated(body: dict[str, Any], saved: dict[str, Any], need_host: bool) -> dict[str, Any]:
    """Saved settings overlaid with the request, checked. Raises ValueError with a message for the browser."""
    new = {k: saved.get(k, d) for k, d in DEFAULTS.items()}
    new["password"] = ""                             # only what the request carries; keep_password() decides about the saved one
    for key, value in body.items():
        if key in ("has_password", "status"):
            continue
        if key not in DEFAULTS:
            raise ValueError(f"unknown setting {key!r}")
        new[key] = value
    for key in ("enabled", "tls"):
        if type(new[key]) is not bool:
            raise ValueError(f"{key} must be true or false")
    for key in ("host", "username", "password", "prefix", "discovery_prefix"):
        if not isinstance(new[key], str):
            raise ValueError(f"{key} must be text")
    new["host"] = new["host"].strip()
    if new["host"] and not HOST_RE.match(new["host"]):
        raise ValueError("Host: letters, digits, . - and : only (a name or an IP address)")
    if (need_host or new["enabled"]) and not new["host"]:
        raise ValueError("Enter the broker's host name or IP address")
    if type(new["port"]) is not int or not 1 <= new["port"] <= 65535:
        raise ValueError("Port must be a number from 1 to 65535")
    if len(new["username"]) > 256 or len(new["password"]) > 256 or any(ord(c) < 32 for c in new["username"] + new["password"]):
        raise ValueError("Username and password: at most 256 characters, no control characters")
    for key, label in (("prefix", "Topic prefix"), ("discovery_prefix", "Discovery prefix")):
        if len(new[key]) > 100 or not TOPIC_RE.match(new[key]):
            raise ValueError(f"{label}: letters, digits, - _ and / only (no # or +, no leading or trailing /)")
    return new


def keep_password(new: dict[str, Any], saved: dict[str, Any]) -> dict[str, Any]:
    """An empty password means "keep the saved one", but only while it still goes to the same place.

    Otherwise someone could point the bridge at a host they run and collect the saved password.
    """
    if new["password"]:
        return new
    same = all(new[k] == saved.get(k, DEFAULTS[k]) for k in ("host", "port", "username"))
    new["password"] = saved.get("password", "") if same and (new["tls"] or not saved.get("tls", False)) else ""
    return new


def public_view(box: dict[str, Any], status: dict[str, Any]) -> dict[str, Any]:
    out = {k: box.get(k, d) for k, d in DEFAULTS.items() if k != "password"}
    out["has_password"] = bool(box.get("password"))
    out["status"] = dict(status)
    return out


def scrub(text: str, password: str) -> str:
    return text.replace(password, "***") if password else text


def failed(reason_code: Any) -> bool:
    return bool(getattr(reason_code, "is_failure", reason_code not in (0, None)))


def probe(conf: dict[str, Any]) -> dict[str, Any]:
    """Blocking: connects once with `conf`, then hangs up. Runs in a worker thread."""
    client = new_client(f"dustboard-test-{secrets.token_hex(4)}")
    done = threading.Event()
    result: dict[str, Any] = {"ok": False, "error": "No answer from the broker"}

    def on_connect(_c, _u, _f, reason_code, _p=None):
        bad = failed(reason_code)
        result.update(ok=not bad, error=str(reason_code) if bad else None)
        done.set()

    client.on_connect = on_connect
    if conf["username"]:
        client.username_pw_set(conf["username"], conf["password"] or None)
    if conf["tls"]:
        client.tls_set()
    try:
        client.connect(conf["host"], conf["port"], keepalive=10)
        client.loop_start()
        done.wait(TEST_TIMEOUT_S)
    except (OSError, ValueError) as exc:
        result.update(ok=False, error=f"Could not reach {conf['host']}:{conf['port']} ({exc})")
    finally:
        with contextlib.suppress(Exception):
            client.disconnect()
        with contextlib.suppress(Exception):
            client.loop_stop()
    if result["error"]:
        result["error"] = scrub(str(result["error"]), conf["password"])
    return result


# ---------------- the bridge ----------------
class Bridge:
    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx
        self.sn: Any = None
        self.client: Any = None
        self.conf: dict[str, Any] = {}
        self.rid = ""
        self.connected = False
        self.error: str | None = None
        self.settled: asyncio.Event | None = None
        self.last: dict[str, str] = {}
        self.last_at = 0.0
        self.timer: asyncio.TimerHandle | None = None
        self.loop: asyncio.AbstractEventLoop | None = None

    @property
    def box(self) -> dict[str, Any]:
        return self.ctx.cfg.feature("mqtt", DEFAULTS)

    def status(self) -> dict[str, Any]:
        return {"running": self.client is not None, "connected": self.connected, "error": self.error}

    # topics
    def base(self) -> str:
        return f"{self.conf['prefix']}/{self.rid}"

    def availability_topic(self) -> str:
        return f"{self.base()}/availability"

    def command_topic(self) -> str:
        return f"{self.base()}/vacuum/set"

    # lifecycle (the non-blocking parts run on the asyncio loop thread)
    def attach(self, sn: Any) -> None:
        self.loop = asyncio.get_running_loop()
        self.sn = sn
        sn.subscribe(self.on_change)
        self.start()

    def detach(self) -> None:
        if self.sn is not None:
            with contextlib.suppress(ValueError):
                self.sn.subscribers.remove(self.on_change)
        self.sn = None
        self.teardown(self.release())

    def release(self) -> tuple[Any, str, bool] | None:
        """Forgets the current client and hands it back for teardown(). Never blocks."""
        client, self.client = self.client, None
        old = (client, self.availability_topic(), self.connected) if client is not None else None
        self.connected = False
        if self.timer:
            self.timer.cancel()
            self.timer = None
        return old

    @staticmethod
    def teardown(old: tuple[Any, str, bool] | None) -> None:
        """Says goodbye and stops paho's thread. May block for about a second."""
        if old is None:
            return
        client, availability, was_connected = old
        if was_connected:
            with contextlib.suppress(Exception):
                client.publish(availability, "offline", qos=1, retain=True).wait_for_publish(1)
        with contextlib.suppress(Exception):
            client.disconnect()
        with contextlib.suppress(Exception):
            client.loop_stop()

    def start(self) -> None:
        box = self.box
        robot_id = str(self.ctx.cfg.get("blid") or "")
        if not (box["enabled"] and box["host"] and robot_id and self.sn is not None):
            return                                   # nothing configured: no connection attempt at all
        self.conf = {k: box[k] for k in DEFAULTS}
        self.rid = robot_hash(robot_id)
        self.settled = asyncio.Event()
        client = new_client(f"dustboard-{self.rid}")
        if self.conf["username"]:
            client.username_pw_set(self.conf["username"], self.conf["password"] or None)
        if self.conf["tls"]:
            client.tls_set()
        client.will_set(self.availability_topic(), "offline", qos=1, retain=True)
        client.reconnect_delay_set(min_delay=1, max_delay=60)   # paho backs off between retries
        client.on_connect = lambda c, u, f, rc, p=None: self.to_loop(self.handle_connect, c, rc)
        client.on_connect_fail = lambda c, u: self.to_loop(self.handle_fail, c)
        client.on_disconnect = lambda c, u, f, rc, p=None: self.to_loop(self.handle_disconnect, c, rc)
        client.on_message = self.on_message
        self.client = client
        self.error = None
        client.connect_async(self.conf["host"], self.conf["port"], keepalive=60)
        client.loop_start()
        log.info("mqtt bridge connecting to %s:%s", self.conf["host"], self.conf["port"])

    async def reconfigure(self) -> None:
        """Applies saved settings: starts, restarts or stops the connection, and waits briefly for the first answer."""
        self.loop = asyncio.get_running_loop()
        await self.loop.run_in_executor(None, self.teardown, self.release())
        self.error = None
        self.start()
        if self.client is not None and self.settled is not None:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.settled.wait(), 4)

    # paho thread -> loop
    def to_loop(self, fn: Any, *args: Any) -> None:
        if self.loop is not None:
            with contextlib.suppress(RuntimeError):      # loop already closed during shutdown
                self.loop.call_soon_threadsafe(fn, *args)

    def on_message(self, _client: Any, _userdata: Any, msg: Any) -> None:
        if msg.retain or msg.topic != self.command_topic() or self.loop is None:
            return                                       # a retained command would fire again on every reconnect
        name = VACUUM_COMMANDS.get(msg.payload.decode("utf-8", "replace").strip())
        if name:
            with contextlib.suppress(RuntimeError):
                asyncio.run_coroutine_threadsafe(self.run_command(name), self.loop)

    async def run_command(self, name: str) -> None:
        sn = self.sn
        if sn is None:
            return
        if name == "start":                              # HA "start" on a paused robot should resume, not begin anew
            snap = sn.snapshot()
            if snap.get("phase") == "stop" and snap.get("cycle") not in (None, "none"):
                name = "resume"
        if name not in COMMANDS:
            return
        try:
            await sn.command(name, "localApp")
        except Exception as exc:
            log.warning("mqtt command %s failed: %s", name, getattr(exc, "text", None) or type(exc).__name__)

    # loop-thread handlers
    def handle_connect(self, client: Any, reason_code: Any) -> None:
        if client is not self.client:
            return
        if failed(reason_code):
            self.connected = False
            self.error = scrub(f"Broker refused the connection: {reason_code}", self.conf["password"])
        else:
            self.connected = True
            self.error = None
            log.info("mqtt bridge connected")
            client.subscribe(self.command_topic(), qos=1)
            self.publish_discovery()
            self.pub(self.availability_topic(), "online")
            self.last = {}
            self.publish_state()
        if self.settled:
            self.settled.set()

    def handle_fail(self, client: Any) -> None:
        if client is self.client:
            self.connected = False
            self.error = f"Could not reach {self.conf['host']}:{self.conf['port']}, will keep trying"
            if self.settled:
                self.settled.set()

    def handle_disconnect(self, client: Any, reason_code: Any) -> None:
        if client is self.client:
            if self.connected and failed(reason_code):   # a refused login already set a clearer error
                self.error = scrub(f"Connection lost: {reason_code}", self.conf["password"])
            self.connected = False

    def pub(self, topic: str, payload: str) -> None:
        if self.client is not None:
            self.client.publish(topic, payload, qos=1, retain=True)

    # state: at most one publish per second, only what changed
    def on_change(self, kind: str, _data: Any = None) -> None:
        if kind == "position" or self.client is None or not self.connected or self.timer is not None or self.loop is None:
            return
        delay = max(0.0, self.last_at + MIN_PUBLISH_GAP_S - time.monotonic())
        self.timer = self.loop.call_later(delay, self.publish_state)

    def desired_state(self) -> dict[str, str]:
        snap = self.sn.snapshot()
        b = self.base()
        error = snap.get("errorTitle") or (f"Error {snap['error']}" if snap.get("error") else "No error")
        out = {f"{b}/vacuum/state": json.dumps({"state": vacuum_state(snap)}),
               f"{b}/error": error,
               f"{b}/last_area": str(snap.get("sqm") or 0)}
        if snap.get("battery") is not None:
            out[f"{b}/battery"] = str(snap["battery"])
        for key, field in (("bin", "binPresent"), ("online", "robotOnline")):
            if snap.get(field) is not None:
                out[f"{b}/{key}"] = "ON" if snap[field] else "OFF"
        return out

    def publish_state(self) -> None:
        self.timer = None
        if self.client is None or not self.connected or self.sn is None:
            return
        self.last_at = time.monotonic()
        for topic, payload in self.desired_state().items():
            if self.last.get(topic) != payload:
                self.last[topic] = payload
                self.pub(topic, payload)

    def publish_discovery(self) -> None:
        b, disc = self.base(), self.conf["discovery_prefix"]
        node = f"dustboard_{self.rid}"      # unique ids carry a short hash of the robot id, never the id itself
        common = {
            "availability_topic": self.availability_topic(),
            "device": {"identifiers": [node], "name": self.ctx.cfg.get("robot_name") or "Roomba",
                       "manufacturer": "iRobot", "model": self.ctx.cfg.get("robot_sku") or "Roomba"},
            "origin": {"name": "Dustboard"},
        }
        entities: dict[tuple[str, str], dict[str, Any]] = {
            ("vacuum", "vacuum"): {
                "name": None, "command_topic": self.command_topic(), "state_topic": f"{b}/vacuum/state",
                "supported_features": ["start", "pause", "stop", "return_home", "status", "locate"],
                "payload_start": "start", "payload_pause": "pause", "payload_stop": "stop",
                "payload_return_to_base": "return_to_base", "payload_locate": "locate",
            },
            ("sensor", "battery"): {"name": "Battery", "state_topic": f"{b}/battery", "device_class": "battery",
                                    "unit_of_measurement": "%", "state_class": "measurement"},
            ("sensor", "error"): {"name": "Last error", "state_topic": f"{b}/error", "icon": "mdi:alert-circle-outline",
                                  "entity_category": "diagnostic"},
            ("sensor", "last_area"): {"name": "Last clean area", "state_topic": f"{b}/last_area", "device_class": "area",
                                      "unit_of_measurement": "m²", "state_class": "measurement"},
            ("binary_sensor", "bin"): {"name": "Bin present", "state_topic": f"{b}/bin", "icon": "mdi:delete-variant"},
            ("binary_sensor", "online"): {"name": "Robot online", "state_topic": f"{b}/online",
                                          "device_class": "connectivity", "entity_category": "diagnostic"},
        }
        for (component, key), body in entities.items():
            payload = {**common, **body, "unique_id": f"{node}_{key}"}
            self.pub(f"{disc}/{component}/{node}/{key}/config", json.dumps(payload))


def _bridge(ctx: Any) -> Bridge:
    if getattr(ctx, "mqtt_bridge", None) is None:
        ctx.mqtt_bridge = Bridge(ctx)
    return ctx.mqtt_bridge


# ---------------- feature hooks ----------------
def routes(ctx: Any) -> list[tuple[str, str, Any]]:
    bridge = _bridge(ctx)

    def bad(message: str) -> web.Response:
        raise web.HTTPBadRequest(text=json.dumps({"error": message}), content_type="application/json")

    async def body_of(request: web.Request) -> dict[str, Any]:
        try:
            body = await request.json()
        except Exception:
            bad("Expected JSON")
        if not isinstance(body, dict):
            bad("Expected a JSON object")
        return body

    def check(body: dict[str, Any], need_host: bool) -> dict[str, Any]:
        saved = bridge.box
        try:
            return keep_password(validated(body, saved, need_host), saved)
        except ValueError as exc:
            bad(str(exc))

    async def get_mqtt(_request):
        return web.json_response(public_view(bridge.box, bridge.status()))

    async def put_mqtt(request):
        new = check(await body_of(request), need_host=False)
        bridge.box.update(new)
        ctx.cfg.save()
        await bridge.reconfigure()
        return web.json_response(public_view(bridge.box, bridge.status()))

    async def post_test(request):
        conf = check(await body_of(request), need_host=True)
        result = await asyncio.get_running_loop().run_in_executor(None, probe, conf)
        return web.json_response({"ok": result["ok"], "error": result["error"]})

    return [("GET", "/api/mqtt", get_mqtt), ("PUT", "/api/mqtt", put_mqtt), ("POST", "/api/mqtt/test", post_test)]


def on_robot(ctx: Any, sn: Any) -> None:
    _bridge(ctx).attach(sn)


def on_stop(ctx: Any) -> None:
    _bridge(ctx).detach()
