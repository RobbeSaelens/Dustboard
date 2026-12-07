"""Dustboard: a small, fast, unofficial control app for iRobot Roomba robots (V4 / cloud robots).

Run:   .venv/bin/python app.py
Open:  the URL it prints (works on your phone too, same Wi-Fi).

Talks to the robot through iRobot's cloud with the roombapy-prime library,
because this robot's firmware has local control switched off.
Login comes from config.json + macOS Keychain (run setup_login.py once).
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import secrets
import socket
import subprocess
import tarfile
import time
from collections import deque
from pathlib import Path
from typing import Any

import aiohttp
from creds import get_password
from aiohttp import web
from roombapy_prime import CloudAccount
from roombapy_prime.vendor_errors import vendor_error

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
KEYCHAIN_SERVICE = "dustboard-irobot"
BACKUPS = Path(__file__).resolve().parent / "backups"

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

# Upstairs guard tuning.
UPSTAIRS_MIN_BATTERY = 25          # below this a mid-mission "go home" is left alone (it needs charge)
UPSTAIRS_MAX_INTERVENTIONS = 6     # per mission
UPSTAIRS_EXPIRY_S = 4 * 3600       # upstairs mode switches itself off after 4 hours
POLL_INTERVAL_S = 60
POLL_FAILS_BEFORE_RECONNECT = 3


def load_config() -> dict[str, Any]:
    if not CONFIG.exists():
        raise SystemExit("config.json missing - run: .venv/bin/python setup_login.py")
    cfg = json.loads(CONFIG.read_text())
    cfg.setdefault("host", "0.0.0.0")
    cfg.setdefault("port", 8799)
    cfg.setdefault("ntfy_topic", "")  # optional phone push via ntfy.sh, off by default
    cfg.setdefault("mac_notifications", True)
    # This robot can't empty on demand: its base only empties after a finished job.
    # So "Empty bin" cleans one small room next to the base; the base empties on return.
    # Looked up by name on every press, so remapping in iRobot's app doesn't break it.
    cfg.setdefault("empty_bin_room", {"map": "Huis", "room": "Inkom"})
    if not cfg.get("token"):
        cfg["token"] = secrets.token_urlsafe(16)
        CONFIG.write_text(json.dumps(cfg, indent=2))
    return cfg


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


class Dustboard:
    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg
        self.state: dict[str, Any] = {}       # merged ro-* shadows (reported only)
        self.settings: dict[str, Any] = {}    # rw-settings (reported only)
        self.maps: list[dict[str, Any]] = []
        self._hist: list[dict[str, Any]] = []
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
                self.event("warn", f"Cloud connection lost ({type(exc).__name__}); retrying in {backoff}s", notify=False)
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
        self.event("info", "Connected to your robot via iRobot cloud", notify=False)
        self.broadcast()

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
                self.event("good", "The robot is back online")
            else:
                self.event("warn", "The robot went offline (no Wi-Fi/cloud connection)")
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
                        self.event("bad", f"Robot rejected a command: {text}")
                    elif label == "evac":
                        self.event("info", f"Bin emptying report: {text}", notify=False)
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
            if phase == "run" and prev in ("charge", "evac", None):
                self.event("info", "Cleaning started" + (" (upstairs mode)" if self.upstairs else ""))
            elif phase == "hmPostMsn" or (prev == "run" and phase == "charge"):
                sqft = mission.get("sqft")
                self.event("good", "Cleaning finished" + (f" - {round(sqft * 0.0929)} m²" if sqft else ""))
            elif phase == "stuck":
                self.event("bad", "The robot is stuck and needs help")
            elif phase == "evac":
                self.event("info", "Emptying the bin", notify=False)
            elif prev == "evac":
                self.event("good", "Bin emptied", notify=False)
            if phase in ("chargingerror", "chgerr"):
                self.event("bad", "Charging error - check the dock contacts")

            if phase in ON_DOCK_PHASES and self.upstairs:
                # Being on a dock contradicts "upstairs, no dock": stand down.
                self.upstairs = False
                self.event("info", "The robot is on a dock - upstairs mode switched off", notify=False)
            elif self.upstairs and prev == "run" and phase == "hmMidMsn":
                self.spawn(self._upstairs_guard())

        if self._seen_first_state and error != self._prev_error and error:
            info = vendor_error(error, "en") or {}
            self.event("bad", f"{info.get('title') or 'Error'} (error {error})")

        if bin_present is False and self._prev_bin_present is True:
            self.event("bad", "Bin is missing - put it back")

        if isinstance(bat, (int, float)):
            if bat <= 15 and not self._low_batt_warned and phase not in ON_DOCK_PHASES:
                self._low_batt_warned = True
                self.event("warn", f"Battery low ({bat}%)")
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
            self.event("info", "Upstairs mode expired after 4 hours", notify=False)
            self.broadcast()

    async def _upstairs_guard(self) -> None:
        """Robot went from cleaning to 'going home' mid-mission while upstairs.
        With enough battery that means it wants to empty its bin at a dock
        that isn't there, so send it back to cleaning."""
        bat = self.state.get("batPct") or 0
        if bat < UPSTAIRS_MIN_BATTERY:
            self.event("warn", f"Upstairs mode: going home with {bat}% battery - not interfering (it needs charge)")
            return
        if self.upstairs_interventions >= UPSTAIRS_MAX_INTERVENTIONS:
            self.event("bad", "Upstairs mode: the robot keeps trying to go home - stopped interfering, please check it")
            return
        self.upstairs_interventions += 1
        await asyncio.sleep(1.5)
        # Re-check: the user may have pressed Dock / turned the mode off, or the phase moved on.
        if not self.upstairs or self._phase() != "hmMidMsn" or self.robot is None:
            return
        try:
            ok = await self.robot.send_simple_command("resume")
        except Exception as exc:
            self.event("bad", f"Upstairs mode could not send resume: {exc}")
            return
        if ok:
            self.event("warn", f"Upstairs mode: the robot tried to go home - sent it back to cleaning ({self.upstairs_interventions}x)")
        else:
            self.event("bad", "Upstairs mode: resume was not acknowledged by the cloud")
        self.broadcast()
        # Did it take? Look again shortly after.
        await asyncio.sleep(20)
        if self.upstairs and self._phase() == "hmMidMsn":
            self.event("warn", "Upstairs mode: the robot is still heading home - resume may not have worked", notify=False)

    def event(self, level: str, text: str, notify: bool = True) -> None:
        ev = {"t": time.time(), "level": level, "text": text, "notify": notify}
        self.events.appendleft(ev)
        log.info("[%s] %s", level, text)
        if notify:
            self._notify(text, level)
        self._push({"type": "event", "event": ev})

    def _notify(self, text: str, level: str) -> None:
        if self.cfg.get("mac_notifications"):
            safe = text.replace("\\", "").replace('"', "'")
            subprocess.Popen(
                ["osascript", "-e", f'display notification "{safe}" with title "Dustboard"'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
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

    async def command(self, name: str, initiator: str = "localApp") -> bool:
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        try:
            ok = await self.robot.send_simple_command(COMMANDS[name], initiator=initiator)
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Command failed: {exc}")
        self.event("info", f"Sent '{name}'" + ("" if initiator == "localApp" else f" as {initiator}")
                   + ("" if ok else " (not acknowledged)"), notify=False)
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
        self.event("info", f"{key} set to {value}", notify=False)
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
        if days is not None and not (isinstance(days, list) and days and all(isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6 for d in days)):
            raise web.HTTPBadRequest(text="days must be a list of 0 (Sunday) to 6 (Saturday)")
        hour = minute = None
        if time_str is not None:
            try:
                hh, mm = str(time_str).split(":")
                hour, minute = int(hh), int(mm)
                if not (0 <= hour <= 23 and 0 <= minute <= 59):
                    raise ValueError
            except ValueError:
                raise web.HTTPBadRequest(text="time must be HH:MM")
        rest = self.account.prime_rest()
        hh_id = await self._household_id()
        raw = await rest.get_schedules_raw(hh_id)
        found = next(((hs, sc) for hs in raw.get("household_schedules") or [] for sc in hs.get("schedules") or []
                      if sc.get("schedule_id") == schedule_id), None)
        if found is None:
            raise web.HTTPNotFound(text="Unknown schedule")
        BACKUPS.mkdir(exist_ok=True)
        (BACKUPS / f"schedules-{int(time.time())}.json").write_text(json.dumps(raw, indent=1))
        hs, sc = found
        o = sc["options"]
        if enabled is not None:
            o["enabled"] = enabled
        if days is not None:
            o.setdefault("start", {})["day"] = sorted(set(days))
        if hour is not None:
            o.setdefault("start", {})["hour"], o["start"]["min"] = hour, minute

        class _Raw:  # the library wants objects with to_json(); this sends the schedule back as the cloud gave it
            def __init__(self, d: dict[str, Any]) -> None:
                self.d = d
            def to_json(self) -> dict[str, Any]:
                return self.d

        try:
            await rest.update_schedules(hh_id, hs["household_schedule_id"], [_Raw(x) for x in hs["schedules"]])
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Schedule not saved: {exc}")
        self.event("info", f"Schedule '{o.get('name')}' updated", notify=False)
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
        self.event("info", f"Cleaning {names} on {m['name']}" + ("" if ok else " (not acknowledged)"), notify=False)
        return ok

    async def history(self) -> list[dict[str, Any]]:
        """Recent cleans from iRobot's cloud (REST only, safe next to the live connection)."""
        if self._hist and time.time() - self._hist_t < 20:
            return self._hist
        raw = await self.account.prime_rest().get_mission_history(self.cfg["blid"], max_reports=15)
        items = raw if isinstance(raw, list) else (raw.get("missions") or [])
        results = {"ok": "Finished", "cncl": "Cancelled", "stuck": "Stuck"}
        by = {"rmtApp": "App", "localApp": "App", "cloud": "Schedule", "manual": "On the robot"}
        out = []
        for x in items:
            cmd = x.get("cmd") if isinstance(x.get("cmd"), dict) else {}
            if cmd.get("command") == "train":
                what = "Mapping run"
            else:
                m = next((m for m in self.maps if m["id"] == cmd.get("p2map_id")), None)
                ids = [str(r.get("region_id")) for r in cmd.get("regions") or [] if isinstance(r, dict)]
                names = [r["name"] for r in (m or {}).get("rooms", []) if r["id"] in ids]
                kinds = {r.get("type") for r in cmd.get("regions") or [] if isinstance(r, dict)}
                what = ", ".join(names) if names else ("Zone" if kinds & {"tid", "zid"} else "Rooms" if ids else "Whole house")
            done = x.get("done") or ""
            out.append({"t": x.get("startTime"), "min": x.get("durationM"), "sqm": round((x.get("sqft") or 0) * 0.0929, 1),
                        "result": results.get(done, done or "Unknown"), "ok": done == "ok",
                        "what": what, "by": by.get(x.get("initiator"), x.get("initiator") or "")})
        self._hist, self._hist_t = out, time.time()
        return out

    async def _resolve_empty_bin_room(self) -> dict[str, str]:
        """Find the configured room or zone on the maps the robot has *now* (ids change on every remap).

        A saved zone drawn in iRobot's app (type "zid") wins over a room of the same name: a small zone
        next to the base is a much shorter job than a room.
        """
        want = self.cfg["empty_bin_room"]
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
            text=f"'{want.get('room')}' not found on map '{want.get('map')}' - check empty_bin_room in config.json")

    async def empty_bin(self) -> bool:
        """Clean one small room next to the base so the job ends there and the base empties."""
        if not self.connected or self.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        if self._phase() not in ("charge", None):
            raise web.HTTPConflict(text="The robot must be on its base to empty the bin")
        room = await self._resolve_empty_bin_room()
        ok = await self._start_regions(room["map_id"], [{"region_id": str(room["room_id"]), "type": room.get("type", "rid")}])
        self.event("info", f"Empty bin: quick clean of {room['name']}, the base empties when the robot returns"
                   + ("" if ok else " (not acknowledged)"), notify=False)
        return ok

    def set_upstairs(self, on: bool) -> None:
        self.upstairs = on
        self.upstairs_since = time.time()
        self.upstairs_interventions = 0
        self.event("info", f"Upstairs mode {'ON' if on else 'OFF'}", notify=False)


# ---------------- web ----------------
def make_app(sn: Dustboard) -> web.Application:
    token = sn.cfg["token"].encode()

    @web.middleware
    async def auth(request: web.Request, handler):
        if request.path.startswith("/api/"):
            given = request.headers.get("X-Token")
            # EventSource can't send headers, so the stream alone may use ?token=.
            if not given and request.method == "GET" and request.path == "/api/events":
                given = request.query.get("token")
            if not given or not secrets.compare_digest(given.encode(), token):
                raise web.HTTPUnauthorized(text="bad token")
        return await handler(request)

    app = web.Application(middlewares=[auth])

    async def index(_):
        return web.FileResponse(HERE / "static" / "index.html")

    async def get_state(_):
        return web.json_response(sn.snapshot())

    async def post_cmd(request):
        name = request.match_info["name"]
        if name not in COMMANDS:
            raise web.HTTPNotFound(text="unknown command")
        initiator = request.query.get("initiator", "localApp")
        if initiator not in ("localApp", "rmtApp"):
            raise web.HTTPBadRequest(text="initiator must be localApp or rmtApp")
        return web.json_response({"ok": await sn.command(name, initiator)})

    async def post_upstairs(request):
        try:
            body = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="expected JSON")
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected JSON object")
        on = bool(body.get("on"))
        try:
            up_map = next((m for m in sn.maps if m.get("hasDock") is False and m["rooms"]), None)
            if on and body.get("start") and up_map:
                # the floor without a base: clean all its rooms (also turns upstairs mode on)
                await sn.clean_rooms(up_map["id"], [r["id"] for r in up_map["rooms"]])
            elif on and body.get("start"):
                await sn.command("start")  # raises 503 if not connected; mode stays as it was
                sn.set_upstairs(on)
            elif not (on and sn.upstairs):
                sn.set_upstairs(on)
        finally:
            sn.broadcast()
        return web.json_response({"upstairs": sn.upstairs})

    async def post_empty_bin(_):
        return web.json_response({"ok": await sn.empty_bin(), "room": sn.cfg["empty_bin_room"].get("room")})

    async def post_clean(request):
        body = await request.json()
        ok = await sn.clean_rooms(str(body.get("map") or ""), list(body.get("rooms") or []))
        return web.json_response({"ok": ok})

    async def get_history(_):
        try:
            return web.json_response(await sn.history())
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"History unavailable: {exc}")

    async def post_setting(request):
        body = await request.json()
        return web.json_response({"ok": await sn.change_setting(str(body.get("key")), body.get("value"))})

    async def get_schedules(_):
        return web.json_response(await sn.schedules())

    async def post_schedule(request):
        body = await request.json()
        return web.json_response(await sn.update_schedule(
            request.match_info["id"], body.get("enabled"), body.get("days"), body.get("time")))

    async def get_map(request):
        geo = sn.map_geometry(request.match_info["id"])
        if geo is None:
            raise web.HTTPNotFound(text="No geometry for this map")
        return web.json_response(geo)

    async def post_refresh(_):
        if not await sn.refresh():
            raise web.HTTPServiceUnavailable(text="Could not read robot state")
        return web.json_response(sn.snapshot())

    async def events(request):
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        await resp.prepare(request)
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        sn.listeners.add(q)
        try:
            await resp.write(f"data: {json.dumps({'type': 'state', 'state': sn.snapshot()})}\n\n".encode())
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=25)
                    await resp.write(f"data: {json.dumps(msg)}\n\n".encode())
                except asyncio.TimeoutError:
                    await resp.write(b": ping\n\n")
        except ConnectionResetError:
            pass
        finally:
            sn.listeners.discard(q)
        return resp

    app.router.add_get("/", index)
    app.router.add_get("/logo.svg", lambda r: web.FileResponse(HERE / "assets" / "logo.svg"))  # public icon
    app.router.add_static("/fonts/", HERE / "static" / "fonts")  # public font files, no secrets
    app.router.add_get("/api/state", get_state)
    app.router.add_post("/api/cmd/{name}", post_cmd)
    app.router.add_post("/api/upstairs", post_upstairs)
    app.router.add_post("/api/emptybin", post_empty_bin)
    app.router.add_post("/api/refresh", post_refresh)
    app.router.add_post("/api/clean", post_clean)
    app.router.add_post("/api/setting", post_setting)
    app.router.add_get("/api/schedules", get_schedules)
    app.router.add_post("/api/schedule/{id}", post_schedule)
    app.router.add_get("/api/map/{id}", get_map)
    app.router.add_get("/api/history", get_history)
    app.router.add_get("/api/events", events)

    async def on_startup(_):
        await sn.start()

    async def on_cleanup(_):
        await sn.stop()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.0.1", 9))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    cfg = load_config()
    sn = Dustboard(cfg)
    host, port = cfg["host"], cfg["port"]
    shown = lan_ip() if host == "0.0.0.0" else host
    print(f"\n  Dustboard:  http://{shown}:{port}/?token={cfg['token']}\n", flush=True)
    web.run_app(make_app(sn), host=host, port=port, print=None)


if __name__ == "__main__":
    main()
