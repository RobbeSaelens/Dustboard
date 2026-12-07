"""Trails: where the robot drove during each clean, for a heat map and a replay on the floor plan.

One recording per mission. A point is kept only when the robot moved at least MIN_STEP metres since the last one
(positions are metres in the map's frame), at most MAX_POINTS per mission. Recordings live in
<home>/trails/<mission id>.json and are flushed when the mission ends and at most every FLUSH_EVERY seconds while it runs.
The newest KEEP recordings are kept. Nothing here talks to the robot or the cloud.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from aiohttp import web

from ..config import home

log = logging.getLogger("dustboard")

MIN_STEP = 0.15       # metres between two recorded points
MAX_POINTS = 5000     # per mission
FLUSH_EVERY = 60.0    # seconds, while a mission runs
KEEP = 60             # newest recordings kept on disk
CELL = 0.25           # heat map grid size in metres
SAFE_ID = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}$")   # no leading dot, no slash: no path traversal


def valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(SAFE_ID.match(value)) and ".." not in value


def trails_dir() -> Path:
    path = home() / "trails"
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


def trail_path(trail_id: str) -> Path:
    if not valid_id(trail_id):
        raise ValueError("invalid trail id")
    return trails_dir() / f"{trail_id}.json"


def write_trail(doc: dict[str, Any]) -> None:
    """Atomic: write a temp file in the same folder (mode 600), then rename over the target."""
    path = trail_path(doc["mission_id"])
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".trail-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(doc, fh, separators=(",", ":"))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_trail(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("points"), list) else None


def prune(keep: int | None = None, protect: str | None = None) -> None:
    """Deletes all but the newest `keep` recordings (by file time). `protect` is never deleted."""
    keep = KEEP if keep is None else keep
    files = [p for p in trails_dir().glob("*.json") if valid_id(p.stem)]
    files.sort(key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
    for old in files[keep:]:
        if old.stem == protect:
            continue
        try:
            old.unlink()
        except OSError:
            log.warning("trails: could not delete %s", old.name)


def active_map_id(state: dict[str, Any]) -> str | None:
    """The p2map id the mission runs on, or None.

    What the robot reports (ro-* shadows merged into sn.state) has no "active map" field that we know of: the map
    id appears in the cloud command we send (p2map_id) and in the mission history, neither of which is in sn.state.
    So this only looks at the places such an id could show up (cleanMissionStatus / lastCommand / top level) and
    accepts a value only if it is one of the ids in state["p2maps"]. It is expected to return None for now.
    """
    known = {m.get("p2map_id") for m in state.get("p2maps") or [] if isinstance(m, dict)}
    for holder in (state.get("cleanMissionStatus"), state.get("lastCommand"), state):
        if isinstance(holder, dict):
            value = holder.get("p2map_id")
            if isinstance(value, str) and value in known:
                return value
    return None


def _inside(poly: list[list[float]], x: float, y: float) -> bool:
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i][0], poly[i][1]
        xj, yj = poly[j][0], poly[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def infer_map_id(points: list[list[float]], geometries: dict[str, dict[str, Any] | None]) -> str | None:
    """The robot does not say which map it is on, but the path does: count the points that fall inside each
    map's rooms and pick the map that holds clearly most of them. Two floors can share coordinates, so a
    close call returns None rather than a guess."""
    sample = points[:: max(1, len(points) // 400)]
    if len(sample) < 5:
        return None
    scores: dict[str, float] = {}
    for map_id, geo in geometries.items():
        polys = [r["poly"] for r in (geo or {}).get("rooms") or [] if r.get("poly")]
        if polys:
            scores[map_id] = sum(any(_inside(p, x, y) for p in polys) for x, y in sample) / len(sample)
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best, second = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0.0)
    return best[0] if best[1] >= 0.6 and best[1] - second >= 0.2 else None


class Recorder:
    def __init__(self, sn: Any):
        self.sn = sn
        self.doc: dict[str, Any] | None = None
        self.done = False           # mission_end seen; positions are ignored until the mission runs again
        self.dirty = False
        self.last_flush = 0.0

    def mission_id(self) -> str | None:
        mid = getattr(self.sn, "_mission_id", None) or ((self.sn.state.get("cleanMissionStatus") or {}).get("missionId"))
        return mid if valid_id(mid) else None

    def handle(self, kind: str, data: Any) -> None:
        try:
            if kind == "position":
                self.on_position(data)
            elif kind == "phase":
                if isinstance(data, dict) and data.get("phase") == "run":
                    self.on_run()
            elif kind == "mission_end":
                self.on_end()
        except Exception:
            log.exception("trails: recording failed, continuing")

    def _open(self, mid: str) -> None:
        if self.doc and self.doc["mission_id"] != mid:
            self.close()
        if self.doc is None:
            self.doc = {"mission_id": mid, "map_id": active_map_id(self.sn.state), "started": time.time(), "ended": None, "points": []}
            self.done = False
            self.last_flush = time.monotonic()

    def on_run(self) -> None:
        mid = self.mission_id()
        if mid is None:
            return
        self._open(mid)
        if self.done:               # resumed after a recharge: same mission, keep recording
            self.done = False
            self.doc["ended"] = None

    def on_position(self, pos: Any) -> None:
        if not isinstance(pos, dict):
            return
        x, y = pos.get("x"), pos.get("y")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (x, y)):
            return
        mid = self.mission_id()
        if mid is None:
            return
        self._open(mid)
        if self.done:
            return
        if self.doc["map_id"] is None:
            self.doc["map_id"] = active_map_id(self.sn.state)
        pts = self.doc["points"]
        if len(pts) >= MAX_POINTS:
            return
        if pts and math.hypot(x - pts[-1][0], y - pts[-1][1]) < MIN_STEP:
            return
        pts.append([round(x, 2), round(y, 2)])
        self.dirty = True
        if time.monotonic() - self.last_flush >= FLUSH_EVERY:
            self.flush()

    def on_end(self) -> None:
        if self.doc is None or self.done:
            return
        self.doc["ended"] = time.time()
        self.done = True
        if self.doc["map_id"] is None:
            try:
                self.doc["map_id"] = infer_map_id(self.doc["points"], {m["id"]: self.sn.map_geometry(m["id"]) for m in self.sn.maps})
            except Exception:
                log.exception("trails: could not work out the map, continuing")
        self.flush()

    def flush(self) -> None:
        if self.doc is None or not self.doc["points"]:      # nothing driven yet: nothing worth a file
            return
        self.last_flush = time.monotonic()
        try:
            write_trail(self.doc)
            self.dirty = False
            prune(protect=self.doc["mission_id"])
        except Exception:
            log.exception("trails: could not save %s, continuing", self.doc["mission_id"])

    def close(self) -> None:
        if self.doc is not None and (self.dirty or not self.done):
            self.flush()
        self.doc, self.done, self.dirty = None, False, False


_recorder: Recorder | None = None


def on_robot(ctx: Any, sn: Any) -> None:
    global _recorder
    _recorder = Recorder(sn)
    sn.subscribe(_recorder.handle)


def on_stop(ctx: Any) -> None:
    global _recorder
    if _recorder is not None:
        _recorder.close()
        _recorder = None


# ---------- routes ----------

def _summary(doc: dict[str, Any], fallback_id: str) -> dict[str, Any]:
    return {"id": doc.get("mission_id") or fallback_id, "started": doc.get("started"), "ended": doc.get("ended"),
            "points": len(doc["points"]), "map_id": doc.get("map_id")}


def _all() -> list[dict[str, Any]]:
    docs = []
    for path in trails_dir().glob("*.json"):
        if not valid_id(path.stem):
            continue
        doc = read_trail(path)
        if doc is not None:
            doc["mission_id"] = path.stem          # the file name is the id we hand out
            docs.append(doc)
    docs.sort(key=lambda d: d.get("started") or 0, reverse=True)
    return docs


async def list_trails(request: web.Request) -> web.Response:
    return web.json_response([_summary(d, d["mission_id"]) for d in _all()])


async def get_trail(request: web.Request) -> web.Response:
    trail_id = request.match_info["id"]
    if not valid_id(trail_id):
        return web.json_response({"error": "Invalid trail id"}, status=400)
    doc = read_trail(trail_path(trail_id))
    if doc is None:
        return web.json_response({"error": "No such trail"}, status=404)
    doc["mission_id"] = trail_id
    return web.json_response(doc)


def heat(docs: list[dict[str, Any]], map_id: str | None, days: float, now: float | None = None) -> dict[str, Any]:
    """Counts recorded points per CELL-metre grid cell. cellx = floor(x / CELL), so a cell spans cellx*CELL .. (cellx+1)*CELL."""
    cutoff = (now if now is not None else time.time()) - days * 86400
    cells: dict[tuple[int, int], int] = {}
    used = 0
    for doc in docs:
        if (doc.get("started") or 0) < cutoff:
            continue
        if map_id and doc.get("map_id") != map_id:      # unknown map_id only counts when no filter is asked for
            continue
        used += 1
        for pt in doc["points"]:
            try:
                key = (math.floor(pt[0] / CELL), math.floor(pt[1] / CELL))
            except (TypeError, ValueError, IndexError):
                continue
            cells[key] = cells.get(key, 0) + 1
    return {"cell": CELL, "trails": used, "cells": [[cx, cy, n] for (cx, cy), n in sorted(cells.items())]}


async def get_heat(request: web.Request) -> web.Response:
    map_id = request.query.get("map") or None
    try:
        days = float(request.query.get("days", "30"))
    except ValueError:
        return web.json_response({"error": "days must be a number"}, status=400)
    if not 0 < days <= 3650:
        return web.json_response({"error": "days must be between 0 and 3650"}, status=400)
    return web.json_response(heat(_all(), map_id, days))


def routes(ctx: Any) -> list[tuple[str, str, Any]]:
    # /heat first: it would otherwise be read as a trail id.
    return [("GET", "/api/trails", list_trails), ("GET", "/api/trails/heat", get_heat), ("GET", "/api/trails/{id}", get_trail)]
