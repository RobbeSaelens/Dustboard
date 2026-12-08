"""Dustboard: a small, fast, unofficial control app for iRobot Roomba robots (V4 / cloud robots).

This module is the robot side: the cloud connection, state, commands and notifications.
The web side (login, setup wizard, settings, routes) is in server.py.

Talks to the robot through iRobot's cloud with the roombapy-prime library,
because newer firmware has local control switched off.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import tarfile
import time
from collections import deque
from typing import Any

import aiohttp
from aiohttp import web
from roombapy_prime import CloudAccount
from roombapy_prime.vendor_errors import vendor_error

from .config import Config, home
from .creds import get_password

log = logging.getLogger("dustboard")

# Commands the UI may send, mapped to the wire value the robot expects.
COMMANDS = {
    "start": "start",
    "pause": "pause",
    "resume": "resume",
    "stop": "stop",
    "dock": "dock",
    "find": "find",
    "spot": "spot",          # small spot clean around the robot
    "evac": "evac",          # empty the bin now (robot must be on the dock)
    "stopevac": "stopevac",  # cancel an emptying cycle
}

PHASE_TEXT = {
    "charge": "Charging / on dock",
    "run": "Cleaning",
    "stop": "Paused / stopped",
    "stuck": "Stuck",
    "evac": "Emptying bin",
    "hmMidMsn": "Going home mid-mission",
    "hmPostMsn": "Going home (finished)",
    "hmUsrDock": "Going home (you asked)",
    "hmUsrChrg": "Going home to charge",
    "chargingerror": "Charging error",
    "chgerr": "Charging error",
    "mapupd": "Updating map",
    "padWash": "Washing pad",
    "padDry": "Drying pad",
    "refill": "Refilling",
}

# Phases that prove the robot is sitting on a dock.
ON_DOCK_PHASES = {"charge", "evac"}

# Non-stop clean guard tuning (internal name: upstairs).
UPSTAIRS_MIN_BATTERY = 25          # below this a mid-mission "go home" is left alone (it needs charge)
UPSTAIRS_MAX_INTERVENTIONS = 6     # per mission
UPSTAIRS_EXPIRY_S = 4 * 3600       # non-stop clean switches itself off after 4 hours
POLL_INTERVAL_S = 60
POLL_FAILS_BEFORE_RECONNECT = 3


def reported(payload: Any) -> dict[str, Any]:
    """Only ever the robot's *reported* state - never desired values."""
    if isinstance(payload, dict):
        state = payload.get("state")
        if isinstance(state, dict):
            rep = state.get("reported")
            if isinstance(rep, dict):
                return rep
    return {}


def shadow_name(topic: str) -> str | None:
    """$aws/things/<blid>/shadow/name/<name>/update/accepted -> <name>."""
    parts = topic.split("/")
    if "name" in parts:
        i = parts.index("name")
        if i + 1 < len(parts):
            return parts[i + 1]
    return None


def deep_merge(dst: dict, src: dict) -> None:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_merge(dst[k], v)
        else:
            dst[k] = v


def desktop_notifier() -> str | None:
    """Which native notification tool this computer has: "macos", "linux", or None (Docker, Pi without a desktop)."""
    if sys.platform == "darwin" and shutil.which("osascript"):
        return "macos"
    if sys.platform.startswith("linux") and shutil.which("notify-send"):
        return "linux"
    return None


def desktop_notify(text: str) -> None:
    kind = desktop_notifier()
    safe = text.replace("\\", "").replace('"', "'")
    if kind == "macos":
        cmd = ["osascript", "-e", f'display notification "{safe}" with title "Dustboard"']
    elif kind == "linux":
        cmd = ["notify-send", "Dustboard", safe]
    else:
        return
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


GENERIC_TIPS = [
    "Check that the bin and filter are seated all the way in.",
    "Clear hair and threads from the wheels and brushes.",
    "Move the robot to a flat, open spot and press Clean.",
    "If it keeps happening, hold the Clean button for 20 seconds to restart it.",
]


def finished_event(area: float | None, mins: int | None) -> tuple[str, str, dict[str, Any] | None]:
    """Text, key and args of the "Cleaning finished" log entry, for whichever of area and minutes are known."""
    parts = [(k, v) for k, v in (("area", area), ("min", mins)) if v]
    shown = [f"{v} m²" if k == "area" else f"{v} min" for k, v in parts]
    return ("Cleaning finished" + (f": {', '.join(shown)}" if shown else ""),
            "cleaning_finished" + "".join("_" + k for k, _ in parts), dict(parts) or None)


# What "@val" (the robot's name) becomes in iRobot's texts, per language: (inside a sentence, at its start), and the
# article words in front of it that the replacement already carries.
ROBOT_WORD = {"en": ("the robot", "The robot", "the"), "nl": ("de robot", "De robot", "de|het")}


def with_robot(text: str, lang: str) -> str:
    """Fill in iRobot's @val placeholder so case and article fit the language ("De robot is..." / "...van de robot")."""
    text = text.replace("\xa0", " ")
    word, first, articles = ROBOT_WORD.get(lang, ("Roomba", "Roomba", ""))
    pattern = rf"(?i:\b(?:{articles})\s+)?@val" if articles else "@val"

    def pick(m: re.Match) -> str:
        before = m.string[:m.start()]
        return first if not before.strip() or re.search(r"[.!?:]\s*$", before) else word
    return re.sub(pattern, pick, text)


def error_help(code: Any, phase: str | None, lang: str = "en") -> dict[str, Any] | None:
    """What went wrong and what to try, in short steps. iRobot's own text first; plain tips when it has none.
    The English text is what notifications and logs use. `kind` lets the browser say the generic parts in its own
    language: vendor (iRobot's title and steps), vendor_tips (iRobot's title, our tips: `tips` index GENERIC_TIPS),
    generic (a code iRobot does not know) and stuck. `lang` picks iRobot's own translation."""
    lang = (lang or "en").lower().split("-")[0]
    info = vendor_error(code, lang) if code else None
    all_tips = list(range(len(GENERIC_TIPS)))
    if info and info.get("title"):
        text = re.sub(r"\s*\(\d+\)\s*$", "", with_robot(str(info.get("content") or ""), lang)).strip()
        steps = [x.strip().rstrip(".") + "." for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]
        title = with_robot(str(info["title"]), lang)
        if steps:
            return {"title": title, "steps": steps, "code": code, "kind": "vendor"}
        return {"title": title, "steps": GENERIC_TIPS, "code": code, "kind": "vendor_tips", "tips": all_tips}
    if code:
        return {"title": f"Error {code}", "steps": GENERIC_TIPS, "code": code, "kind": "generic", "tips": all_tips}
    if phase == "stuck":
        return {"title": "The robot is stuck", "steps": GENERIC_TIPS[1:3], "code": None, "kind": "stuck", "tips": [1, 2]}
    return None


class RawJson:
    """The library wants objects with to_json(); this sends a dict as it is."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data

    def to_json(self) -> dict[str, Any]:
        return self.data


MAX_SCHEDULES = 20
DEFAULT_REGION_PARAMS = {"carpetBoost": False, "operatingMode": 2, "padWetness": {"padPlate": 1},
                         "suctionLevel": 3, "swScrub": 0, "twoPass": False}


def parse_clock(value: Any) -> tuple[int, int]:
    try:
        hh, mm = str(value).split(":")
        hour, minute = int(hh), int(mm)
    except ValueError:
        raise web.HTTPBadRequest(text="time must be HH:MM")
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise web.HTTPBadRequest(text="time must be HH:MM")
    return hour, minute


def clean_days(days: Any) -> list[int]:
    ok = isinstance(days, list) and days and all(isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6 for d in days)
    if not ok:
        raise web.HTTPBadRequest(text="days must be a list of 0 (Sunday) to 6 (Saturday)")
    return sorted(set(days))


def build_schedule_options(*, name: str, blid: str, map_id: str, map_version: str | None, room_ids: list[str],
                           days: list[int], hour: int, minute: int, enabled: bool, params: dict[str, Any]) -> dict[str, Any]:
    """A weekly room schedule in the shape iRobot's own app stores (copied from a real schedule on this account)."""
    command: dict[str, Any] = {"command": "start", "p2map_id": map_id, "params": {},
                               "regions": [{"params": dict(params), "region_id": str(r), "type": "rid"} for r in room_ids]}
    if map_version:
        command["user_p2mapv_id"] = map_version
    return {"name": name, "enabled": enabled, "frequency": "WEEKLY", "robot_id": blid,
            "start": {"day": days, "hour": hour, "min": minute}, "is_smart_clean_fav": False,
            "commands": [{"command": command}]}


class Dustboard:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.state: dict[str, Any] = {}       # merged ro-* shadows (reported only)
        self.settings: dict[str, Any] = {}    # rw-settings (reported only)
        self.maps: list[dict[str, Any]] = []
        self._hist: list[dict[str, Any]] = []
        self._hist_long: tuple[Any, float, list[dict[str, Any]]] | None = None  # raw missions, see history_long
        self._geo: dict[str, dict[str, Any]] = {}      # map id -> room polygons and dock
        self.position: dict[str, Any] | None = None   # live robot position while a mission runs
        self._pos_task: asyncio.Task | None = None
        self._hh: str | None = None                   # iRobot household id (schedules)
        self._hist_t = 0.0
        self.connected = False                # our app <-> iRobot cloud
        self.robot_online: bool | None = None # robot <-> iRobot cloud (rw-constatus)
        self.last_update = 0.0
        self.events: deque[dict[str, Any]] = deque(maxlen=50)
        self.listeners: set[asyncio.Queue] = set()
        self.notify_gate: Any = None          # a feature may veto the built-in desktop/ntfy channels: fn(event) -> bool
        self._run_started: float | None = None
        self.subscribers: list[Any] = []      # features: fn(kind, data); kinds: event, phase, mission_end, position, state

        self.upstairs = False
        self.upstairs_since = 0.0
        self.upstairs_interventions = 0
        self._mission_id: str | None = None

        self._prev_phase: str | None = None
        self._prev_error: int | None = None
        self._prev_bin_present: bool | None = None
        self._low_batt_warned = False
        self._seen_first_state = False
        self._cur_version = -1                # ro-currentstate shadow version last applied

        self._session: aiohttp.ClientSession | None = None
        self.account: CloudAccount | None = None
        self.robot = None
        self._tasks: list[asyncio.Task] = []
        self._bg: set[asyncio.Task] = set()   # fire-and-forget tasks, kept so they aren't GC'd
        self._reconnect = asyncio.Event()

    # ---------- task helper ----------
    def spawn(self, coro) -> None:
        t = asyncio.get_running_loop().create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    # ---------- connection ----------
    async def start(self) -> None:
        self._session = aiohttp.ClientSession()
        self._tasks.append(asyncio.create_task(self._supervisor()))

    async def stop(self) -> None:
        for t in [*self._tasks, *self._bg]:
            t.cancel()
        await asyncio.gather(*self._tasks, *self._bg, return_exceptions=True)
        await self._disconnect_robot()
        if self._session:
            await self._session.close()

    async def _disconnect_robot(self) -> None:
        if self.robot:
            try:
                await self.robot.disconnect()
            except Exception:
                pass
            self.robot = None

    async def _supervisor(self) -> None:
        backoff = 5
        while True:
            try:
                await self._connect()
                backoff = 5
                await self._run_watchers()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("connection problem")
                self.event("warn", f"Cloud connection lost ({type(exc).__name__}); retrying in {backoff}s", notify=False,
                           key="cloud_lost", args={"error": type(exc).__name__, "seconds": backoff})
            self.connected = False
            await self._disconnect_robot()
            self.broadcast()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 300)

    async def _connect(self) -> None:
        email, country, blid = self.cfg["email"], self.cfg["country"], self.cfg["blid"]
        password = get_password(email)
        if not password:
            raise SystemExit("No saved password - run setup_login.py again.")
        self.account = await CloudAccount.login(self._session, email, password, country)
        await self._disconnect_robot()
        self._reconnect.clear()
        entry = self.account.robots.get(blid)
        if entry is not None and (self.cfg.get("robot_name"), self.cfg.get("robot_sku")) != (entry.name or "", entry.sku or ""):
            self.cfg.update({"robot_name": entry.name or "", "robot_sku": entry.sku or ""})
            self.cfg.save()
        self.robot = await self.account.prime_robot(blid, auto_refresh=True)
        if hasattr(self.robot, "set_topic_prefix_changed_callback"):
            # Library asks consumers to rebuild the robot when its deployment moves.
            self.robot.set_topic_prefix_changed_callback(lambda *_: self._reconnect.set())
        await self.robot.connect()
        self._cur_version = -1
        if not await self.refresh():
            raise RuntimeError("could not read robot state after connecting")
        self.connected = True
        await self._load_maps()
        self.event("info", "Connected to your robot via iRobot cloud", notify=False, key="cloud_connected")
        self.broadcast()
        if not self.settings:       # the first settings read can race the MQTT connection; try again soon
            self.spawn(self._retry_settings())

    async def _retry_settings(self) -> None:
        for _ in range(5):
            await asyncio.sleep(4)
            if self.robot is None or self.settings:
                return
            try:
                rep = reported((await self.robot.get_settings()).payload)
            except Exception as exc:
                log.debug("settings retry failed: %s", exc)
                continue
            if rep:
                self.settings = rep
                self.broadcast()
                return

    async def refresh(self) -> bool:
        """Re-reads current state + settings. True when the main state read worked."""
        if self.robot is None:
            return False
        ok = False
        try:
            resp = await self.robot.get_named_shadow("ro-currentstate")
            payload = resp.payload if isinstance(resp.payload, dict) else {}
            version = payload.get("version")
            # Ignore a poll answer older than an update we already applied.
            if not isinstance(version, int) or version >= self._cur_version:
                if isinstance(version, int):
                    self._cur_version = version
                self._apply(reported(payload))
            ok = True
        except Exception as exc:
            log.warning("state read failed: %s", exc)
        try:
            rep = reported((await self.robot.get_settings()).payload)
            if rep:
                self.settings = rep
        except Exception as exc:
            log.warning("settings read failed: %s", exc)
        try:
            # rw-constatus.connected = is the robot itself connected to iRobot's cloud.
            self._apply_constatus(reported((await self.robot.get_named_shadow("rw-constatus")).payload))
        except Exception as exc:
            log.warning("connection-status read failed: %s", exc)
        self.broadcast()
        return ok

    def _apply_constatus(self, rep: dict[str, Any]) -> None:
        if not rep or "connected" not in rep:
            return
        online = bool(rep.get("connected"))
        if self.robot_online is not None and online != self.robot_online:
            if online:
                self.event("good", "The robot is back online", kind="online", key="robot_online")
            else:
                self.event("warn", "The robot went offline (no Wi-Fi/cloud connection)", kind="offline", key="robot_offline")
        self.robot_online = online

    async def _load_maps(self) -> None:
        maps = []
        rest = self.account.prime_rest()
        for m in self.state.get("p2maps") or []:
            mid = m.get("p2map_id") if isinstance(m, dict) else None
            if not mid:
                continue
            name, rooms, ver = None, [], m.get("p2mapv_id")
            try:
                meta = await rest.get_map_metadata(mid)
                name = getattr(meta, "name", None)
                ver = m.get("p2mapv_id") or getattr(meta, "active_p2mapv_id", None)
                details = (await rest.get_map_version(mid, ver)).get("geojson_details") or {}
                rooms = [{"id": str(r["id"]), "name": r.get("name") or f"Room {r['id']}", "area": round(r.get("area") or 0, 1)}
                         for r in details.get("regions") or [] if isinstance(r, dict) and r.get("id") is not None]
            except Exception as exc:
                log.info("map lookup failed for %s: %s", mid, exc)
            has_dock = None
            try:
                has_dock = (await self._fetch_geometry(mid, ver, rooms))["dock"] is not None
            except Exception as exc:
                log.info("map geometry failed for %s: %s", mid, exc)
            maps.append({"id": mid, "name": name or mid.rsplit("-", 1)[-1], "rooms": rooms, "hasDock": has_dock})
        self.maps = maps

    async def _run_watchers(self) -> None:
        async def watch_named():
            async for resp in self.robot.watch_named_shadows_updates():
                rep = reported(resp.payload)
                if not rep:
                    continue
                name = shadow_name(resp.topic)
                if name == "rw-settings":
                    deep_merge(self.settings, rep)
                elif name == "rw-constatus":
                    self._apply_constatus(rep)
                elif name and name.startswith("ro-"):
                    if name == "ro-currentstate" and isinstance(resp.payload, dict):
                        v = resp.payload.get("version")
                        if isinstance(v, int):
                            self._cur_version = max(self._cur_version, v)
                    self._apply(rep)
                self.broadcast()

        async def poll():
            fails = 0
            while True:
                await asyncio.sleep(POLL_INTERVAL_S)
                if await self.refresh():
                    fails = 0
                    if not self.connected:
                        self.connected = True
                        self.broadcast()
                else:
                    fails += 1
                    if fails >= POLL_FAILS_BEFORE_RECONNECT:
                        raise RuntimeError(f"{fails} state reads failed in a row")
                    self.connected = False
                    self.broadcast()
                self._expire_upstairs()

        async def wait_reconnect():
            await self._reconnect.wait()
            raise RuntimeError("robot deployment moved; reconnecting")

        async def watch_diag(make_gen, label):
            """Extra robot reports (rejected commands, bin emptying, dock).
            Best effort: a failure here is logged, never a reconnect."""
            try:
                async for resp in make_gen():
                    text = json.dumps(resp.payload)[:400] if not isinstance(resp.payload, str) else resp.payload[:400]
                    log.info("%s on %s: %s", label, resp.topic, text)
                    if label == "rejected":
                        self.event("bad", f"Robot rejected a command: {text}", key="command_rejected", args={"text": text})
                    elif label == "evac":
                        self.event("info", f"Bin emptying report: {text}", notify=False, key="evac_report", args={"text": text})
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("%s watcher stopped: %s", label, exc)

        prefix = getattr(self.robot, "_irbt_topic_prefix", None)
        diag = [watch_diag(self.robot.watch_rejected_commands, "rejected"),
                watch_diag(self.robot.watch_dock_reports, "dock")]
        if prefix:
            evac_topic = f"{prefix}/things/{self.robot.blid}/evac/report"
            diag.append(watch_diag(lambda: self.robot.watch_raw_topic(evac_topic), "evac"))
        self._diag_tasks = [asyncio.create_task(c) for c in diag]
        tasks = [asyncio.create_task(c) for c in (watch_named(), poll(), wait_reconnect())]
        try:
            # Only the core watchers decide about reconnecting; diagnostics may end quietly.
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                t.result()  # re-raise so the supervisor reconnects
            raise RuntimeError("watcher stopped")
        finally:
            everything = tasks + self._diag_tasks
            for t in everything:
                t.cancel()
            await asyncio.gather(*everything, return_exceptions=True)

    # ---------- state + events ----------
    def _apply(self, rep: dict[str, Any]) -> None:
        if not rep:
            return
        deep_merge(self.state, rep)
        self.last_update = time.time()
        if "p2maps" in rep and self.maps:
            ids = sorted(m.get("p2map_id", "") for m in self.state.get("p2maps") or [] if isinstance(m, dict))
            if ids != sorted(m["id"] for m in self.maps):
                self.spawn(self._reload_maps())  # maps were redone in iRobot's app
        self._detect_changes()

    async def _reload_maps(self) -> None:
        await self._load_maps()
        self.broadcast()

    def _detect_changes(self) -> None:
        mission = self.state.get("cleanMissionStatus") or {}
        phase = mission.get("phase")
        error = mission.get("error")
        bat = self.state.get("batPct")
        bin_present = (self.state.get("bin") or {}).get("present")
        mission_id = mission.get("missionId")
        self._manage_position(phase)

        if mission_id and mission_id != self._mission_id:
            if self._mission_id is not None:
                self.upstairs_interventions = 0  # new mission -> fresh intervention budget
            self._mission_id = mission_id

        if self._seen_first_state and phase != self._prev_phase:
            prev = self._prev_phase
            self.emit("phase", {"prev": prev, "phase": phase, "mission": dict(mission)})
            if prev == "run" and phase in ("hmPostMsn", "charge", "stuck", "stop", "hmMidMsn"):
                self.emit("mission_end", {"phase": phase, "mission": dict(mission)})
            if phase == "run" and prev in ("charge", "evac", None):
                self._run_started = time.time()
                self.event("info", "Cleaning started" + (" (non-stop clean)" if self.upstairs else ""), kind="started",
                           key="cleaning_started_nonstop" if self.upstairs else "cleaning_started")
            elif phase == "hmPostMsn" or (prev == "run" and phase == "charge"):
                sqft = mission.get("sqft")
                mins = round((time.time() - self._run_started) / 60) if self._run_started else None
                area = round(sqft * 0.0929, 1) if sqft else None
                self._run_started = None
                text, key, args = finished_event(area, mins)
                self.event("good", text, kind="done", key=key, args=args)
            elif phase == "stuck":
                where = self.room_at(self.position)
                self.event("bad", "The robot is stuck" + (f" in {where}" if where else "") + " and needs help", kind="stuck",
                           key="robot_stuck_in" if where else "robot_stuck", args={"where": where} if where else None)
            elif phase == "evac":
                self.event("info", "Emptying the bin", notify=False, key="bin_emptying")
            elif prev == "evac":
                self.event("good", "Bin emptied", notify=False, key="bin_emptied")
            if phase in ("chargingerror", "chgerr"):
                self.event("bad", "Charging error - check the dock contacts", kind="error", key="charging_error")

            if phase in ON_DOCK_PHASES and self.upstairs:
                # Being on a dock contradicts "upstairs, no dock": stand down.
                self.upstairs = False
                self.event("info", "The robot is on a dock - non-stop clean switched off", notify=False, key="nonstop_off_on_dock")
            elif self.upstairs and prev == "run" and phase == "hmMidMsn":
                self.spawn(self._upstairs_guard())

        if self._seen_first_state and error != self._prev_error and error:
            info = vendor_error(error, "en") or {}
            if info.get("title"):
                title = with_robot(str(info["title"]), "en")
                self.event("bad", f"{title} (error {error})", kind="error", key="robot_error", args={"title": title, "error": error})
            else:                                     # a code iRobot does not document
                self.event("bad", f"Error {error}", kind="error", key="robot_error_unknown", args={"error": error})

        if bin_present is False and self._prev_bin_present is True:
            self.event("bad", "Bin is missing - put it back", kind="bin", key="bin_missing")

        if isinstance(bat, (int, float)):
            if bat <= 15 and not self._low_batt_warned and phase not in ON_DOCK_PHASES:
                self._low_batt_warned = True
                self.event("warn", f"Battery low ({bat}%)", kind="battery", key="battery_low", args={"pct": bat})
            elif bat > 30:
                self._low_batt_warned = False

        self._prev_phase = phase
        self._prev_error = error
        self._prev_bin_present = bin_present
        if mission:
            self._seen_first_state = True

    def _phase(self) -> str | None:
        return (self.state.get("cleanMissionStatus") or {}).get("phase")

    def _expire_upstairs(self) -> None:
        if self.upstairs and time.time() - self.upstairs_since > UPSTAIRS_EXPIRY_S:
            self.upstairs = False
            self.event("info", "Non-stop clean expired after 4 hours", notify=False, key="nonstop_expired")
            self.broadcast()

    async def _upstairs_guard(self) -> None:
        """Robot went from cleaning to 'going home' mid-mission while upstairs.
        With enough battery that means it wants to empty its bin at a dock
        that isn't there, so send it back to cleaning."""
        bat = self.state.get("batPct") or 0
        floor = int(self.cfg.get("non_stop_min_battery") or UPSTAIRS_MIN_BATTERY)
        if bat < floor:
            self.event("warn", f"Non-stop clean: going home with {bat}% battery - not interfering (it needs charge)",
                       key="nonstop_low_battery", args={"pct": bat})
            return
        if self.upstairs_interventions >= UPSTAIRS_MAX_INTERVENTIONS:
            self.event("bad", "Non-stop clean: the robot keeps trying to go home - stopped interfering, please check it",
                       key="nonstop_gave_up")
            return
        self.upstairs_interventions += 1
        await asyncio.sleep(1.5)
        # Re-check: the user may have pressed Dock / turned the mode off, or the phase moved on.
        if not self.upstairs or self._phase() != "hmMidMsn" or self.robot is None:
            return
        try:
            ok = await self.robot.send_simple_command("resume")
        except Exception as exc:
            self.event("bad", f"Non-stop clean could not send resume: {exc}", key="nonstop_resume_failed", args={"error": str(exc)})
            return
        if ok:
            self.event("warn", f"Non-stop clean: the robot tried to go home - sent it back to cleaning ({self.upstairs_interventions}x)",
                       key="nonstop_resumed", args={"count": self.upstairs_interventions})
        else:
            self.event("bad", "Non-stop clean: resume was not acknowledged by the cloud", key="nonstop_resume_unacked")
        self.broadcast()
        # Did it take? Look again shortly after.
        await asyncio.sleep(20)
        if self.upstairs and self._phase() == "hmMidMsn":
            self.event("warn", "Non-stop clean: the robot is still heading home - resume may not have worked", notify=False,
                       key="nonstop_still_home")

    def _gate_allows(self, ev: dict[str, Any]) -> bool:
        """A broken notification setting must never stop the robot loop: on any error the notification goes out."""
        if self.notify_gate is None:
            return True
        try:
            return bool(self.notify_gate(ev))
        except Exception:
            log.exception("notification settings failed, sending anyway")
            return True

    def subscribe(self, fn: Any) -> None:
        if fn not in self.subscribers:
            self.subscribers.append(fn)

    def emit(self, kind: str, data: Any = None) -> None:
        """Tells every feature what just happened. A feature that fails never breaks the robot loop."""
        for fn in list(self.subscribers):
            try:
                fn(kind, data)
            except Exception:
                log.exception("feature subscriber failed on %s", kind)

    def event(self, level: str, text: str, notify: bool = True, kind: str = "info",
              key: str | None = None, args: dict[str, Any] | None = None) -> None:
        """kind groups events for the notification settings: done, stuck, error, bin, battery, offline, online, info, test.
        text is the English message (notifications, logs, MQTT); key + args let the browser show it as t("ev."+key, args)."""
        ev = {"t": time.time(), "level": level, "text": text, "notify": notify, "kind": kind}
        if key:
            ev["key"] = key
            ev["args"] = args or {}
        self.events.appendleft(ev)
        log.info("[%s] %s", level, text)
        if notify and self._gate_allows(ev):
            self._notify(text, level)
        self._push({"type": "event", "event": ev})
        self.emit("event", ev)

    def _notify(self, text: str, level: str) -> None:
        if self.cfg.get("desktop_notifications"):
            desktop_notify(text)
        topic = self.cfg.get("ntfy_topic")
        if topic and self._session:
            prio = {"bad": "high", "warn": "default"}.get(level, "low")
            self.spawn(self._ntfy(topic, text, prio))

    async def _ntfy(self, topic: str, text: str, prio: str) -> None:
        try:
            await self._session.post(
                f"https://ntfy.sh/{topic}", data=text.encode(),
                headers={"Title": "Dustboard", "Priority": prio},
                timeout=aiohttp.ClientTimeout(total=10),
            )
        except Exception as exc:
            log.warning("ntfy failed: %s", exc)

    def snapshot(self) -> dict[str, Any]:
        s = self.state
        mission = s.get("cleanMissionStatus") or {}
        err = mission.get("error") or 0
        err_info = vendor_error(err, "en") if err else None
        return {
            "connected": self.connected,
            "lastUpdate": self.last_update,
            "name": self.settings.get("name") or "Robot",
            "battery": s.get("batPct"),
            "phase": mission.get("phase"),
            "phaseText": PHASE_TEXT.get(mission.get("phase"), mission.get("phase") or "Unknown"),
            "cycle": mission.get("cycle"),
            "error": err,
            "errorTitle": (err_info or {}).get("title"),
            "errorText": ((err_info or {}).get("content") or "").replace("@val", "your robot").replace("\xa0", " "),
            "help": error_help(err, mission.get("phase")),
            "sqm": round((mission.get("sqft") or 0) * 0.0929, 1),
            "missions": mission.get("nMssn"),
            "binPresent": (s.get("bin") or {}).get("present"),
            "robotOnline": self.robot_online,
            "runtimeHours": (s.get("runtimeStats") or {}).get("hr"),
            "upstairs": self.upstairs,
            "upstairsInterventions": self.upstairs_interventions,
            "maps": self.maps,
            "position": self.position,
            "settings": {k: self.settings.get(k) for k in ("suctionLevel", "carpetBoost", "twoPass", "childLock", "ecoCharge")},
            "events": list(self.events)[:20],
        }

    def _push(self, msg: dict[str, Any]) -> None:
        for q in list(self.listeners):
            if q.full():  # slow client: drop its oldest message
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(msg)

    def broadcast(self) -> None:
        self._push({"type": "state", "state": self.snapshot()})
        self.emit("state", None)

    async def command(self, name: str, initiator: str = "localApp") -> bool:
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        try:
            ok = await self.robot.send_simple_command(COMMANDS[name], initiator=initiator)
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Command failed: {exc}")
        by = initiator != "localApp"
        self.event("info", f"Sent '{name}'" + (f" as {initiator}" if by else "") + ("" if ok else " (not acknowledged)"), notify=False,
                   key="command_sent" + ("_by" if by else "") + ("" if ok else "_unacked"), args={"name": name, "initiator": initiator})
        return ok

    # ---------- map geometry and live position ----------
    async def _fetch_geometry(self, map_id: str, version: str | None, rooms: list[dict[str, Any]]) -> dict[str, Any]:
        key = f"{map_id}@{version}"
        if key in self._geo:
            return self._geo[key]
        rest = self.account.prime_rest()
        link = await rest.get_map_geojson_link(map_id, version)
        async with self._session.get(link["map_url"]) as resp:
            raw = await resp.read()
        ids = {r["name"]: r["id"] for r in rooms}
        with tarfile.open(fileobj=io.BytesIO(raw)) as tf:  # read in memory only, nothing is extracted
            names = tf.getnames()
            feats = json.load(tf.extractfile("rooms.geojson")).get("features", [])
            dock = None
            if "dockPose.geojson" in names:
                d = (json.load(tf.extractfile("dockPose.geojson")).get("features") or [None])[0]
                if d:
                    x, y = d["geometry"]["coordinates"][:2]
                    dock = {"x": x, "y": y, "a": (d.get("properties") or {}).get("orientation", 0)}
        geo = {"rooms": [{"id": ids.get((f.get("properties") or {}).get("name")),
                          "name": (f.get("properties") or {}).get("name"),
                          "poly": [[round(px, 2), round(py, 2)] for px, py in f["geometry"]["coordinates"][0]]}
                         for f in feats if f.get("geometry")],
               "dock": dock}
        self._geo = {k: v for k, v in self._geo.items() if not k.startswith(map_id + "@")}
        self._geo[key] = geo
        return geo

    def map_geometry(self, map_id: str) -> dict[str, Any] | None:
        return next((v for k, v in self._geo.items() if k.startswith(map_id + "@")), None)

    def room_at(self, pos: dict[str, Any] | None) -> str | None:
        """Name of the room a position is in, from the floor plans. Prefers maps with a base unless non-stop clean is
        on (that is the floor without one). Two floors can share coordinates, so this is a best guess."""
        if not pos or pos.get("x") is None:
            return None
        order = sorted(self.maps, key=lambda m: (m.get("hasDock") is not False) == self.upstairs)
        for m in order:
            geo = self.map_geometry(m["id"])
            for room in (geo or {}).get("rooms") or []:
                poly = room.get("poly") or []
                inside = False
                j = len(poly) - 1
                for i in range(len(poly)):
                    xi, yi, xj, yj = poly[i][0], poly[i][1], poly[j][0], poly[j][1]
                    if (yi > pos["y"]) != (yj > pos["y"]) and pos["x"] < (xj - xi) * (pos["y"] - yi) / (yj - yi) + xi:
                        inside = not inside
                    j = i
                if inside:
                    return room.get("name")
        return None

    def _manage_position(self, phase: str | None) -> None:
        """The live-map stream keeps a REST keep-alive running, so it only runs while a mission does."""
        moving = phase in ("run", "hmMidMsn", "hmPostMsn", "hmUsrDock", "stuck")
        running = self._pos_task is not None and not self._pos_task.done()
        if moving and not running and self.robot is not None:
            self._pos_task = asyncio.get_running_loop().create_task(self._watch_position())
        elif not moving and (running or self.position is not None):
            if running:
                self._pos_task.cancel()
            self.position = None
            self._push({"type": "pos", "pos": None})

    async def _watch_position(self) -> None:
        last_log = 0.0
        try:
            async for msg in self.robot.watch_live_map(keep_alive_interval=30.0):
                samples = getattr(msg, "updates", None)
                if not samples:
                    continue
                sm = samples[-1]
                self.position = {"x": sm.point[0], "y": sm.point[1], "a": sm.orientation, "t": time.time()}
                self._push({"type": "pos", "pos": self.position})
                self.emit("position", self.position)
                if time.time() - last_log > 15:
                    last_log = time.time()
                    log.info("live position x=%.2f y=%.2f a=%.2f", sm.point[0], sm.point[1], sm.orientation)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.info("live map stopped: %s", exc)

    # ---------- cleaning options ----------
    async def change_setting(self, key: str, value: Any) -> bool:
        ok_value = ((key == "suctionLevel" and isinstance(value, int) and not isinstance(value, bool) and value in (1, 2, 3, 4))
                    or (key == "carpetBoost" and isinstance(value, bool)))
        if not ok_value:
            raise web.HTTPBadRequest(text="Unsupported setting or value")
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        try:
            await self.robot.set_setting(key, value)
            rep = reported((await self.robot.get_settings()).payload)
            if rep:
                self.settings = rep
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Could not change {key}: {exc}")
        self.event("info", f"{key} set to {value}", notify=False, key="setting_changed", args={"key": key, "value": value})
        self.broadcast()
        return self.settings.get(key) == value

    # ---------- schedules ----------
    async def _household_id(self) -> str:
        if not self._hh:
            self._hh = await self.robot.get_household_id()
        if not self._hh:
            raise web.HTTPServiceUnavailable(text="No household found for this robot")
        return self._hh

    def _summarize_schedules(self, raw: dict[str, Any]) -> list[dict[str, Any]]:
        out = []
        for hs in raw.get("household_schedules") or []:
            for sc in hs.get("schedules") or []:
                o = sc.get("options") or {}
                start = o.get("start") or {}
                rooms: list[str] = []
                for c in o.get("commands") or []:
                    cmd = c.get("command", c) if isinstance(c, dict) else {}
                    m = next((m for m in self.maps if m["id"] == cmd.get("p2map_id")), None)
                    ids = [str(r.get("region_id")) for r in cmd.get("regions") or [] if isinstance(r, dict)]
                    rooms += [r["name"] for r in (m or {}).get("rooms", []) if r["id"] in ids]
                    if m is None and ids:
                        rooms.append(f"{len(ids)} rooms (old map)")
                out.append({"id": sc.get("schedule_id"), "name": o.get("name") or "Schedule", "enabled": bool(o.get("enabled")),
                            "days": sorted(start.get("day") or []), "hour": start.get("hour"), "min": start.get("min"),
                            "rooms": rooms or ["Whole house"]})
        return out

    async def schedules(self) -> list[dict[str, Any]]:
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        raw = await self.account.prime_rest().get_schedules_raw(await self._household_id())
        return self._summarize_schedules(raw)

    async def update_schedule(self, schedule_id: str, enabled: Any, days: Any, time_str: Any) -> list[dict[str, Any]]:
        """Edit enabled / days / start time of one schedule. Everything else in it is sent back unchanged,
        and the schedules as they were are saved to backups/ first."""
        if enabled is not None and not isinstance(enabled, bool):
            raise web.HTTPBadRequest(text="enabled must be true or false")
        days = clean_days(days) if days is not None else None
        hour = minute = None
        if time_str is not None:
            hour, minute = parse_clock(time_str)
        rest = self.account.prime_rest()
        hh_id = await self._household_id()
        raw = await rest.get_schedules_raw(hh_id)
        found = next(((hs, sc) for hs in raw.get("household_schedules") or [] for sc in hs.get("schedules") or []
                      if sc.get("schedule_id") == schedule_id), None)
        if found is None:
            raise web.HTTPNotFound(text="Unknown schedule")
        self._backup_schedules(raw)
        hs, sc = found
        o = sc["options"]
        if enabled is not None:
            o["enabled"] = enabled
        if days is not None:
            o.setdefault("start", {})["day"] = sorted(set(days))
        if hour is not None:
            o.setdefault("start", {})["hour"], o["start"]["min"] = hour, minute

        try:
            await rest.update_schedules(hh_id, hs["household_schedule_id"], [RawJson(x) for x in hs["schedules"]])
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Schedule not saved: {exc}")
        self.event("info", f"Schedule '{o.get('name')}' updated", notify=False, key="schedule_updated", args={"name": o.get("name")})
        return self._summarize_schedules(await rest.get_schedules_raw(hh_id))

    async def _start_regions(self, map_id: str, regions: list[dict[str, str]]) -> bool:
        """Start a clean of rooms/zones. Same shape iRobot's own app sends (copied from this robot's
        mission history): per-region params and the active map version are required, or the robot
        ignores it."""
        map_version = next((m.get("p2mapv_id") for m in self.state.get("p2maps") or []
                            if isinstance(m, dict) and m.get("p2map_id") == map_id), None)
        params = {"operatingMode": 2,  # vacuum only
                  "suctionLevel": self.settings.get("suctionLevel") or 3,
                  "twoPass": bool(self.settings.get("twoPass")),
                  "carpetBoost": bool(self.settings.get("carpetBoost"))}
        payload: dict[str, Any] = {
            "command": "start",
            "initiator": "rmtApp",
            "p2map_id": map_id,
            "regions": [{"params": params, **r} for r in regions],
        }
        if len(regions) > 1:
            payload["ordered"] = 1
        if map_version:
            payload["user_p2mapv_id"] = map_version
        prefix = getattr(self.robot, "_irbt_topic_prefix", None)
        mqtt = getattr(self.robot, "_mqtt", None)
        if not prefix or mqtt is None:
            raise web.HTTPServiceUnavailable(text="Robot command channel not ready")
        try:
            return await mqtt.publish_cmd_payload(prefix, payload)
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Command failed: {exc}")

    def _require_idle(self) -> None:
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        mission = self.state.get("cleanMissionStatus") or {}
        phase, cycle = mission.get("phase"), mission.get("cycle")
        if not (phase in (None, "charge") or (phase == "stop" and cycle in (None, "none"))):
            raise web.HTTPConflict(text="The robot is busy, stop or dock it first")

    async def clean_rooms(self, map_id: str, room_ids: list[Any]) -> bool:
        self._require_idle()
        m = next((m for m in self.maps if m["id"] == map_id), None)
        if m is None:
            raise web.HTTPNotFound(text="Unknown map")
        by_id = {r["id"]: r for r in m["rooms"]}
        chosen = [str(i) for i in room_ids if str(i) in by_id]
        if not chosen:
            raise web.HTTPBadRequest(text="Pick at least one room")
        ok = await self._start_regions(map_id, [{"region_id": i, "type": "rid"} for i in chosen])
        if ok and m.get("hasDock") is False and not self.upstairs:
            self.set_upstairs(True)  # no base on this floor: keep cleaning instead of heading home to empty
        names = ", ".join(by_id[i]["name"] for i in chosen)
        self.event("info", f"Cleaning {names} on {m['name']}" + ("" if ok else " (not acknowledged)"), notify=False,
                   key="cleaning_rooms" if ok else "cleaning_rooms_unacked", args={"rooms": names, "map": m["name"]})
        return ok

    def _backup_schedules(self, raw: Any) -> None:
        backups = home() / "backups"
        backups.mkdir(exist_ok=True)
        (backups / f"schedules-{int(time.time())}.json").write_text(json.dumps(raw, indent=1))

    async def create_schedule(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        """Adds one weekly room routine. The cloud only accepts one schedule per call, so this sends exactly one;
        the schedules as they were are saved to backups/ first."""
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        name = " ".join(str(body.get("name") or "").split())[:40]
        if not name:
            raise web.HTTPBadRequest(text="Give the routine a name")
        days = clean_days(body.get("days"))
        hour, minute = parse_clock(body.get("time"))
        enabled = body.get("enabled", True)
        if not isinstance(enabled, bool):
            raise web.HTTPBadRequest(text="enabled must be true or false")
        map_ = next((m for m in self.maps if m["id"] == body.get("map")), None)
        if map_ is None:
            raise web.HTTPBadRequest(text="Pick a map")
        wanted = [str(r) for r in body.get("rooms") or []]
        valid = {str(r["id"]) for r in map_["rooms"]}
        if not wanted or not set(wanted) <= valid:
            raise web.HTTPBadRequest(text="Pick at least one room from that map")
        rest = self.account.prime_rest()
        hh_id = await self._household_id()
        raw = await rest.get_schedules_raw(hh_id)
        existing = [sc for hs in raw.get("household_schedules") or [] for sc in hs.get("schedules") or []]
        if len(existing) >= MAX_SCHEDULES:
            raise web.HTTPConflict(text=f"There are already {MAX_SCHEDULES} routines. Delete one first.")
        params = dict(DEFAULT_REGION_PARAMS)
        params["suctionLevel"] = self.settings.get("suctionLevel") or params["suctionLevel"]
        params["carpetBoost"] = bool(self.settings.get("carpetBoost"))
        for sc in existing:  # same per-room settings the app uses on this robot, when there is a routine to copy from
            for c in (sc.get("options") or {}).get("commands") or []:
                regions = (c.get("command", c) if isinstance(c, dict) else {}).get("regions") or []
                if regions and isinstance(regions[0], dict) and isinstance(regions[0].get("params"), dict):
                    params = {**regions[0]["params"], "suctionLevel": params["suctionLevel"], "carpetBoost": params["carpetBoost"]}
                    break
            else:
                continue
            break
        version = next((m.get("p2mapv_id") for m in self.state.get("p2maps") or []
                        if isinstance(m, dict) and m.get("p2map_id") == map_["id"]), None)
        options = build_schedule_options(name=name, blid=self.cfg["blid"], map_id=map_["id"], map_version=version, room_ids=wanted,
                                         days=days, hour=hour, minute=minute, enabled=enabled, params=params)
        self._backup_schedules(raw)
        try:
            await rest.create_schedules(hh_id, [RawJson(options)])
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Routine not saved: {exc}")
        self.event("info", f"Routine '{name}' added", notify=False, key="routine_added", args={"name": name})
        return self._summarize_schedules(await rest.get_schedules_raw(hh_id))

    async def delete_schedule(self, schedule_id: str) -> list[dict[str, Any]]:
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        rest = self.account.prime_rest()
        hh_id = await self._household_id()
        raw = await rest.get_schedules_raw(hh_id)
        found = next(((hs, sc) for hs in raw.get("household_schedules") or [] for sc in hs.get("schedules") or []
                      if sc.get("schedule_id") == schedule_id), None)
        if found is None:
            raise web.HTTPNotFound(text="Unknown routine")
        if len(found[0].get("schedules") or []) != 1:
            raise web.HTTPConflict(text="This routine shares a group with others. Delete it in the iRobot app.")
        self._backup_schedules(raw)
        try:
            await rest.delete_schedule(hh_id, found[0]["household_schedule_id"])
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Routine not deleted: {exc}")
        gone = (found[1].get("options") or {}).get("name")
        self.event("info", f"Routine '{gone}' deleted", notify=False, key="routine_deleted", args={"name": gone})
        return self._summarize_schedules(await rest.get_schedules_raw(hh_id))

    def normalize_missions(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Mission history from the cloud as plain records. Room ids change on every remap, so rooms are only
        known for missions on a map that still exists; older ones keep a generic label and no room list."""
        results = {"ok": "Finished", "cncl": "Cancelled", "stuck": "Stuck"}
        by = {"rmtApp": "App", "localApp": "App", "cloud": "Schedule", "manual": "On the robot"}
        out = []
        for x in items:
            cmd = x.get("cmd") if isinstance(x.get("cmd"), dict) else {}
            train = cmd.get("command") == "train"
            m = next((m for m in self.maps if m["id"] == cmd.get("p2map_id")), None)
            regions = [r for r in cmd.get("regions") or [] if isinstance(r, dict)]
            ids = [str(r.get("region_id")) for r in regions]
            kinds = {r.get("type") for r in regions}
            names = [r["name"] for r in (m or {}).get("rooms", []) if r["id"] in ids]
            if train:
                what = "Mapping run"
            else:
                what = ", ".join(names) if names else ("Zone" if kinds & {"tid", "zid"} else "Rooms" if ids else "Whole house")
            done = x.get("done") or ""
            out.append({"t": x.get("startTime"), "min": x.get("durationM"), "sqm": round((x.get("sqft") or 0) * 0.0929, 1),
                        "result": results.get(done, done or "Unknown"), "ok": done == "ok", "done": done,
                        "what": what, "by": by.get(x.get("initiator"), x.get("initiator") or ""),
                        "train": train, "whole": not train and not ids and not (kinds & {"tid", "zid"}),
                        "map": (m or {}).get("name"), "rooms": names})
        return out

    async def history(self) -> list[dict[str, Any]]:
        """Recent cleans from iRobot's cloud (REST only, safe next to the live connection). The raw missions are cached
        for 20 seconds; room names are worked out on every call, since the maps may load after the first request."""
        if not (self._hist and time.time() - self._hist_t < 20):
            raw = await self.account.prime_rest().get_mission_history(self.cfg["blid"], max_reports=15)
            self._hist = raw if isinstance(raw, list) else (raw.get("missions") or [])
            self._hist_t = time.time()
        return self.normalize_missions(self._hist)

    async def history_long(self, days: int = 60) -> list[dict[str, Any]]:
        """Up to `days` of history. The cloud returns about 45 missions per request, so this pages backwards
        by start time. The raw missions are cached for five minutes; room names are worked out on every call,
        because the maps may not have been loaded yet when the raw data was fetched."""
        key = (days, self.cfg["blid"])
        cached = self._hist_long
        if not (cached and cached[0] == key and time.time() - cached[1] < 300):
            rest = self.account.prime_rest()
            cutoff = time.time() - days * 86400
            items: list[dict[str, Any]] = []
            before = None
            for _ in range(8):
                kwargs: dict[str, Any] = {"max_reports": 50}
                if before:
                    kwargs["exclusive_start_timestamp"] = before
                raw = await rest.get_mission_history(self.cfg["blid"], **kwargs)
                page = raw if isinstance(raw, list) else (raw.get("missions") or [])
                page = [x for x in page if x.get("startTime")]
                if not page:
                    break
                items += page
                oldest = min(x["startTime"] for x in page)
                if len(page) < 40 or oldest < cutoff or oldest == before:
                    break
                before = oldest
            seen, unique = set(), []
            for x in items:
                k = (x.get("startTime"), x.get("missionId"))
                if k not in seen:
                    seen.add(k)
                    unique.append(x)
            cached = self._hist_long = (key, time.time(), [x for x in unique if x["startTime"] >= cutoff])
        out = self.normalize_missions(cached[2])
        out.sort(key=lambda r: r["t"] or 0, reverse=True)
        return out

    async def _resolve_empty_bin_room(self) -> dict[str, str]:
        """Find the configured room or zone on the maps the robot has *now* (ids change on every remap).

        A saved zone drawn in iRobot's app (type "zid") wins over a room of the same name: a small zone
        next to the base is a much shorter job than a room.
        """
        want = self.cfg.get("empty_bin_room")
        if not want or not want.get("room"):
            raise web.HTTPConflict(text="Choose the Empty bin room first: Settings, Robot")
        want_map = str(want.get("map", "")).strip().lower()
        want_name = str(want.get("room", "")).strip().lower()
        rest = self.account.prime_rest()
        for m in self.state.get("p2maps") or []:
            mid = m.get("p2map_id") if isinstance(m, dict) else None
            ver = m.get("p2mapv_id") if isinstance(m, dict) else None
            if not mid:
                continue
            try:
                meta = await rest.get_map_metadata(mid)
                if want_map and str(getattr(meta, "name", "") or "").strip().lower() != want_map:
                    continue
                details = (await rest.get_map_version(mid, ver or meta.active_p2mapv_id)).get("geojson_details") or {}
            except Exception as exc:
                log.info("map lookup failed for %s: %s", mid, exc)
                continue
            for kind, key in (("zid", "zones"), ("rid", "regions")):
                for r in details.get(key) or []:
                    if isinstance(r, dict) and str(r.get("name") or "").strip().lower() == want_name and r.get("id") is not None:
                        return {"map_id": mid, "room_id": str(r["id"]), "name": r["name"], "type": kind}
        raise web.HTTPConflict(
            text=f"'{want.get('room')}' not found on map '{want.get('map')}' - pick another in Settings")

    async def empty_bin(self) -> bool:
        """Clean one small room next to the base so the job ends there and the base empties."""
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        if self._phase() not in ("charge", None):
            raise web.HTTPConflict(text="The robot must be on its base to empty the bin")
        room = await self._resolve_empty_bin_room()
        ok = await self._start_regions(room["map_id"], [{"region_id": str(room["room_id"]), "type": room.get("type", "rid")}])
        self.event("info", f"Empty bin: quick clean of {room['name']}, the base empties when the robot returns"
                   + ("" if ok else " (not acknowledged)"), notify=False,
                   key="empty_bin_started" if ok else "empty_bin_started_unacked", args={"room": room["name"]})
        return ok

    def set_upstairs(self, on: bool) -> None:
        self.upstairs = on
        self.upstairs_since = time.time()
        self.upstairs_interventions = 0
        self.event("info", f"Non-stop clean {'ON' if on else 'OFF'}", notify=False, key="nonstop_on" if on else "nonstop_off")
