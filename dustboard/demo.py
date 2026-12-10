"""`dustboard --demo`: try the dashboard without a robot.

It runs the real web app against a simulated robot with made-up rooms, history and schedules. The robot can be started, paused,
docked and so on, and drives around the demo map. Nothing here is real: it uses a new temporary settings folder (deleted by your
system later), never contacts iRobot or GitHub, needs no sign-in and only listens on this computer (127.0.0.1).
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import time
import uuid
from typing import Any

from aiohttp import web

from . import __version__, auth
from .app import COMMANDS, MAX_SCHEDULES, Dustboard, clean_days, parse_clock

DEFAULT_PORT = 8800
NAMES = ["Living room", "Kitchen", "Bedroom", "Office", "Hallway", "Bathroom"]
BOXES = [(0, 0, 6, 5), (6, 0, 10, 5), (0, 5, 4, 9), (4, 5, 7, 9), (7, 5, 10, 7), (7, 7, 10, 9)]   # x0, y0, x1, y1 per room
ROOMS = [{"id": str(i), "name": n, "area": round(6 + i * 2.3, 1)} for i, n in enumerate(NAMES)]
MAP_ID = "demo-map"
MAPS = [{"id": MAP_ID, "name": "Home", "rooms": ROOMS, "hasDock": True}]
DOCK = (1.0, 1.0)
SPEED = 0.7        # map units per tick


def _poly(box: tuple[int, int, int, int]) -> list[list[float]]:
    x0, y0, x1, y1 = box
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _stops(room_id: str) -> list[tuple[float, float]]:
    """Where the robot goes in a room: the middle, then two sides."""
    x0, y0, x1, y1 = BOXES[int(room_id)]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return [(cx, cy), (x0 + (x1 - x0) * 0.25, y0 + (y1 - y0) * 0.25), (x0 + (x1 - x0) * 0.75, y0 + (y1 - y0) * 0.75)]


class _Handle:
    """Stands in for the cloud robot connection. It accepts everything and does nothing."""

    async def send_simple_command(self, *_a: Any, **_k: Any) -> bool:
        return True

    async def disconnect(self) -> None:
        return None


class _Rest:
    """The few iRobot cloud answers the Care, Do Not Disturb and time-estimate pages ask for, made up and kept in memory."""

    PARTS = {"main_brush": 62, "side_brush": 35, "filter": 88}

    def __init__(self) -> None:
        self.parts = dict(self.PARTS)
        self.dnd = {"dailyStart": 22 * 60, "dailyEnd": 7 * 60, "endsAt": None}

    async def get_dnd_settings_raw(self, _household: str) -> dict[str, Any]:
        return dict(self.dnd)

    async def set_dnd_settings(self, _household: str, values: dict[str, Any]) -> None:
        self.dnd.update(values)

    async def get_robot_parts_raw(self, _blid: str) -> dict[str, Any]:
        return {"parts": [{"part_id": k, "counter": v, "count_type": "minutes", "count_remaining": (100 - v) * 90} for k, v in self.parts.items()]}

    async def get_parts_catalog_raw(self, *_a: Any) -> dict[str, Any]:
        return {"parts": [{"part_id": k, "part_name_id": k, "count_type": "minutes"} for k in self.parts]}

    async def reset_robot_parts(self, _blid: str, ids: list[str]) -> None:
        for i in ids:
            if i in self.parts:
                self.parts[i] = 0

    async def get_time_estimates(self, _blid: str) -> dict[str, Any]:
        areas = [{"area_id": r["id"], "estimates": [{"params": {"operatingMode": 2, "suctionLevel": 4}, "value": 420 + 90 * int(r["id"])}]} for r in ROOMS]
        return {"smart_maps": [{"smart_map_id": MAP_ID, "areas": areas}]}


class _Account:
    def __init__(self) -> None:
        self._rest = _Rest()

    def prime_rest(self) -> _Rest:
        return self._rest


class DemoRobot(Dustboard):
    """The robot side of Dustboard, simulated. Everything the web pages ask for is answered from memory."""

    def __init__(self, cfg, tick: float = 0.5):
        super().__init__(cfg)
        self.tick = tick
        self.connected = True
        self.robot_online = True
        self.robot = _Handle()
        self.account = _Account()
        self.maps = MAPS
        self._geo = {f"{MAP_ID}@1": {"rooms": [{"id": r["id"], "name": r["name"], "poly": _poly(BOXES[i])} for i, r in enumerate(ROOMS)],
                                     "dock": {"x": DOCK[0], "y": DOCK[1]}}}
        self.settings = {"name": "Demo robot", "suctionLevel": 4, "carpetBoost": True, "twoPass": False, "childLock": False, "ecoCharge": False}
        self.state = {"batPct": 86, "bin": {"present": True}, "runtimeStats": {"hr": 411},
                      "cleanMissionStatus": {"phase": "charge", "cycle": "none", "error": 0, "sqft": 0, "nMssn": 363, "missionId": "demo-0"}}
        self.last_update = time.time()
        self._seen_first_state = True
        self._prev_phase = "charge"
        self._job: asyncio.Task | None = None
        self._paused = False
        self._xy = DOCK
        self._bat = 86.0
        self._charging: asyncio.Task | None = None
        self._schedules = [
            {"id": "s1", "name": "Regular Schedule", "enabled": True, "days": [1, 3, 5], "hour": 8, "min": 30, "rooms": ["Living room", "Kitchen", "Hallway"]},
            {"id": "s2", "name": "Weekend deep clean", "enabled": True, "days": [6], "hour": 10, "min": 0, "rooms": ["Living room", "Bedroom", "Office"]},
            {"id": "s3", "name": "Kitchen after dinner", "enabled": False, "days": [1, 2, 3, 4, 5], "hour": 19, "min": 15, "rooms": ["Kitchen"]}]
        now = time.time()
        rows = [(2, "Living room, Kitchen", "ok", "Schedule", 38, 31.5), (9, "Whole house", "ok", "App", 64, 58.2),
                (27, "Hallway", "stuck", "Schedule", 12, 6.1), (33, "Bedroom, Office", "ok", "On the robot", 41, 36.8),
                (51, "Whole house", "ok", "Schedule", 70, 61.0), (75, "Kitchen", "cncl", "App", 5, 2.4), (99, "Living room", "ok", "Schedule", 35, 29.9)]
        self._past = [self._record(now - h * 3600, what, done, by, mins, sqm) for h, what, done, by, mins, sqm in rows]

    # ---------- life cycle ----------
    async def start(self) -> None:
        self.event("info", "Demo mode: this is a simulated robot, nothing is connected to iRobot", notify=False)

    async def stop(self) -> None:
        tasks = [t for t in (self._job, self._charging) if t]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def refresh(self) -> bool:
        return True

    async def _household_id(self) -> str:
        return "demo-home"

    def _manage_position(self, phase: str | None) -> None:
        """The simulation moves the robot itself; there is no live-map stream to start."""
        if phase not in ("run", "hmMidMsn", "hmPostMsn", "hmUsrDock", "stuck") and self.position is not None:
            self.position = None
            self._push({"type": "pos", "pos": None})

    async def _reload_maps(self) -> None:
        return None

    # ---------- small helpers ----------
    @property
    def _phase_now(self) -> tuple[str | None, str | None]:
        m = self.state.get("cleanMissionStatus") or {}
        return m.get("phase"), m.get("cycle")

    def _status(self, **mission: Any) -> None:
        self._apply({"cleanMissionStatus": mission})
        self.broadcast()

    def _battery(self, delta: float) -> None:
        self._bat = max(5.0, min(100.0, self._bat + delta))      # kept as a fraction: it drops a little every step
        self._apply({"batPct": round(self._bat)})

    def _place(self, x: float, y: float) -> None:
        self._xy = (x, y)
        self.position = {"x": round(x, 2), "y": round(y, 2), "a": 0.0, "t": time.time()}
        self._push({"type": "pos", "pos": self.position})
        self.emit("position", self.position)

    async def _walk(self, to: tuple[float, float]) -> None:
        (x, y), (tx, ty) = self._xy, to
        dist = ((tx - x) ** 2 + (ty - y) ** 2) ** 0.5
        steps = max(1, int(dist / SPEED))
        for i in range(1, steps + 1):
            while self._paused:
                await asyncio.sleep(self.tick)
            await asyncio.sleep(self.tick)
            self._place(x + (tx - x) * i / steps, y + (ty - y) * i / steps)
            self._battery(-0.15)
            sq = (self.state["cleanMissionStatus"].get("sqft") or 0) + 3
            self._apply({"cleanMissionStatus": {"sqft": sq}})

    def _record(self, t: float, what: str, done: str, by: str, mins: int, sqm: float) -> dict[str, Any]:
        results = {"ok": "Finished", "cncl": "Cancelled", "stuck": "Stuck"}
        whole = what == "Whole house"
        return {"t": int(t), "min": mins, "sqm": sqm, "result": results[done], "ok": done == "ok", "done": done, "what": what, "by": by,
                "train": False, "whole": whole, "map": "Home", "rooms": [] if whole else what.split(", ")}

    def _require_idle(self) -> None:
        phase, cycle = self._phase_now
        if not (phase in (None, "charge") or (phase == "stop" and cycle in (None, "none"))):
            raise web.HTTPConflict(text="The robot is busy, stop or dock it first")

    # ---------- a simulated clean ----------
    def _begin(self, room_ids: list[str], what: str, by: str = "App") -> None:
        self._paused = False
        self._job = asyncio.get_running_loop().create_task(self._mission(room_ids, what, by))

    async def _mission(self, room_ids: list[str], what: str, by: str) -> None:
        started = time.time()
        self._status(phase="run", cycle="clean", sqft=0, missionId=uuid.uuid4().hex[:12], error=0)
        done = "cncl"
        try:
            for rid in room_ids:
                for stop in _stops(rid):
                    await self._walk(stop)
            done = "ok"
        finally:
            if done == "ok":
                self._status(phase="hmPostMsn")
                await self._walk(DOCK)
            self._finish(done, what, by, started)

    def _finish(self, done: str, what: str, by: str, started: float) -> None:
        sqft = (self.state["cleanMissionStatus"].get("sqft") or 0)
        mins = max(1, round((time.time() - started) / 60 * 15))   # the demo runs about fifteen times faster than a real clean
        self._past.insert(0, self._record(time.time(), what, done, by, mins, round(sqft * 0.0929, 1)))
        n = (self.state["cleanMissionStatus"].get("nMssn") or 0) + 1
        self._paused = False
        if done == "ok":
            self._place(*DOCK)
            self._status(phase="charge", cycle="none", nMssn=n)
            self._start_charging()
        else:
            self._status(phase="stop", cycle="none", nMssn=n)
        self._job = None

    async def _go_home(self) -> None:
        self._status(phase="hmUsrDock")
        await self._walk(DOCK)
        self._status(phase="charge", cycle="none")
        self._start_charging()
        self._job = None

    async def _empty_bin(self) -> None:
        self._status(phase="evac")
        await asyncio.sleep(self.tick * 8)
        self._status(phase="charge", cycle="none")
        self.event("good", "Bin emptied", notify=False, key="bin_emptied")
        self._job = None

    def _start_charging(self) -> None:
        if self._charging is None or self._charging.done():
            self._charging = asyncio.get_running_loop().create_task(self._charge())

    async def _charge(self) -> None:
        while self._phase_now[0] == "charge" and self._bat < 100:
            await asyncio.sleep(self.tick * 4)
            self._battery(+1)

    # ---------- commands ----------
    async def command(self, name: str, initiator: str = "localApp") -> bool:
        if name not in COMMANDS:
            raise web.HTTPBadRequest(text="Unknown command")
        phase, cycle = self._phase_now
        if name == "start":
            self._require_idle()
            self._begin([r["id"] for r in ROOMS], "Whole house")
        elif name == "spot":
            self._require_idle()
            self._begin(["0"], "Living room")
        elif name == "pause" and phase == "run":
            self._paused = True
            self._status(phase="stop", cycle="clean")
        elif name == "resume" and phase == "stop" and cycle == "clean":
            self._paused = False
            self._status(phase="run", cycle="clean")
        elif name == "stop" and self._job and phase in ("run", "stop"):
            self._job.cancel()
        elif name == "dock" and phase in ("run", "stop", "hmMidMsn"):
            if self._job:
                self._job.cancel()
                await asyncio.gather(self._job, return_exceptions=True)
            self._job = asyncio.get_running_loop().create_task(self._go_home())
        elif name == "evac" and phase == "charge":
            self._job = asyncio.get_running_loop().create_task(self._empty_bin())
        self.event("info", f"Sent '{name}'", notify=False, key="command_sent", args={"name": name, "initiator": initiator})
        return True

    async def clean_rooms(self, map_id: str, room_ids: list[Any]) -> bool:
        self._require_idle()
        chosen = [str(i) for i in room_ids if str(i) in {r["id"] for r in ROOMS}]
        if not chosen:
            raise web.HTTPBadRequest(text="Pick at least one room")
        names = ", ".join(NAMES[int(i)] for i in chosen)
        self._begin(chosen, names)
        self.event("info", f"Cleaning {names} on Home", notify=False, key="cleaning_rooms", args={"rooms": names, "map": "Home"})
        return True

    async def empty_bin(self) -> bool:
        await self.command("evac")
        return True

    async def change_setting(self, key: str, value: Any) -> bool:
        ok_value = ((key == "suctionLevel" and isinstance(value, int) and not isinstance(value, bool) and value in (1, 2, 3, 4))
                    or (key == "carpetBoost" and isinstance(value, bool)))
        if not ok_value:
            raise web.HTTPBadRequest(text="Unsupported setting or value")
        self.settings[key] = value
        self.broadcast()
        self.event("info", f"{key} set to {value}", notify=False, key="setting_changed", args={"key": key, "value": value})
        return True

    # ---------- schedules and history, kept in memory ----------
    async def schedules(self) -> list[dict[str, Any]]:
        return [dict(s) for s in self._schedules]

    async def update_schedule(self, schedule_id: str, enabled: Any, days: Any, time_str: Any) -> list[dict[str, Any]]:
        if enabled is not None and not isinstance(enabled, bool):
            raise web.HTTPBadRequest(text="enabled must be true or false")
        sc = next((s for s in self._schedules if s["id"] == schedule_id), None)
        if sc is None:
            raise web.HTTPNotFound(text="Unknown schedule")
        if enabled is not None:
            sc["enabled"] = enabled
        if days is not None:
            sc["days"] = sorted(set(clean_days(days)))
        if time_str is not None:
            sc["hour"], sc["min"] = parse_clock(time_str)
        self.event("info", f"Schedule '{sc['name']}' updated", notify=False, key="schedule_updated", args={"name": sc["name"]})
        return await self.schedules()

    async def create_schedule(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        name = " ".join(str(body.get("name") or "").split())[:40]
        if not name:
            raise web.HTTPBadRequest(text="Give the routine a name")
        days = clean_days(body.get("days"))
        hour, minute = parse_clock(body.get("time"))
        wanted = [str(r) for r in body.get("rooms") or []]
        if not wanted or not set(wanted) <= {r["id"] for r in ROOMS}:
            raise web.HTTPBadRequest(text="Pick at least one room from that map")
        if len(self._schedules) >= MAX_SCHEDULES:
            raise web.HTTPConflict(text=f"There are already {MAX_SCHEDULES} routines. Delete one first.")
        self._schedules.append({"id": uuid.uuid4().hex[:8], "name": name, "enabled": body.get("enabled", True) is not False, "days": sorted(set(days)),
                                "hour": hour, "min": minute, "rooms": [NAMES[int(i)] for i in wanted]})
        self.event("info", f"Routine '{name}' added", notify=False, key="routine_added", args={"name": name})
        return await self.schedules()

    async def delete_schedule(self, schedule_id: str) -> list[dict[str, Any]]:
        sc = next((s for s in self._schedules if s["id"] == schedule_id), None)
        if sc is None:
            raise web.HTTPNotFound(text="Unknown routine")
        self._schedules.remove(sc)
        self.event("info", f"Routine '{sc['name']}' deleted", notify=False, key="routine_deleted", args={"name": sc["name"]})
        return await self.schedules()

    async def history(self) -> list[dict[str, Any]]:
        return self._past[:15]

    async def history_long(self, days: int = 60) -> list[dict[str, Any]]:
        return [r for r in self._past if r["t"] >= time.time() - days * 86400]


# ---------------- the demo launcher ----------------
BANNER = {"en": "Demo: simulated robot, nothing is sent to iRobot", "nl": "Demo: gesimuleerde robot, er wordt niets naar iRobot gestuurd"}


def banner_html(accept_language: str) -> str:
    text = BANNER["nl" if accept_language.lower().startswith("nl") else "en"]
    return ('<div style="position:fixed;right:12px;bottom:12px;z-index:9999;pointer-events:none;background:#f1b25c;color:#1b1b1b;'
            'font:600 12px/1.2 system-ui,sans-serif;padding:7px 11px;border-radius:8px;box-shadow:0 2px 10px rgba(0,0,0,.4)">' + text + "</div>")


def run(port: int = DEFAULT_PORT) -> None:
    """Start the demo on 127.0.0.1. It always uses a new temporary settings folder, whatever DUSTBOARD_HOME says."""
    os.environ["DUSTBOARD_HOME"] = tempfile.mkdtemp(prefix="dustboard-demo-")
    os.environ["DUSTBOARD_NO_MIGRATE"] = "1"
    os.environ.pop("DUSTBOARD_HOST", None)
    from .config import DEFAULTS, Config, home
    from .server import STATIC, Context, make_app

    cfg = Config(home() / "config.json", dict(DEFAULTS))
    cfg.update({"email": "demo@example.com", "country": "BE", "blid": "DEMO", "robot_name": "Demo robot", "host": "127.0.0.1", "port": port,
                "access": auth.hash_code("demo-not-a-real-code"), "session_secret": auth.new_secret()})
    cfg.save()
    ctx = Context(cfg)
    ctx.robot_factory = DemoRobot
    app = make_app(ctx)

    @web.middleware
    async def demo(request: web.Request, handler):
        cookie = f"{auth.COOKIE}={auth.make_cookie(cfg['session_secret'])}"
        request = request.clone(headers={**request.headers, "Cookie": cookie})
        if request.path == "/":      # the start page, with a note that this is a demo
            html = (STATIC / "index.html").read_text(encoding="utf-8")
            html = html.replace("</body>", banner_html(request.headers.get("Accept-Language", "")) + "</body>", 1)
            return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})
        return await handler(request)

    app.middlewares.insert(0, demo)
    print(f"\n  Dustboard {__version__} DEMO:  http://127.0.0.1:{port}/   (simulated robot; nothing real is used or sent)\n", flush=True)
    web.run_app(app, host="127.0.0.1", port=port, print=None, shutdown_timeout=1)
