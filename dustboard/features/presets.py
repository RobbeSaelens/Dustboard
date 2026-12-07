"""Quick-clean presets: named room selections you start with one tap.

Presets are stored by NAME (map name + room names), not by id, so they keep working after a remap, the same way
Empty bin does. Nothing is written to iRobot's cloud.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from aiohttp import web

MAX_PRESETS = 24
MAX_ROOMS = 40
NAME_OK = re.compile(r"^[^\x00-\x1f<>]{1,40}$")


def clean_presets(items: Any) -> list[dict[str, Any]]:
    """Validates a list of presets from the browser. Raises ValueError with a message the page can show."""
    if not isinstance(items, list) or len(items) > MAX_PRESETS:
        raise ValueError(f"Keep at most {MAX_PRESETS} presets")
    out, names = [], set()
    for raw in items:
        if not isinstance(raw, dict):
            raise ValueError("Bad preset")
        name = " ".join(str(raw.get("name") or "").split())
        if not NAME_OK.match(name):
            raise ValueError("Give each preset a name of up to 40 characters")
        if name.lower() in names:
            raise ValueError(f"Two presets are called {name!r}")
        names.add(name.lower())
        rooms = raw.get("rooms")
        room_ok = isinstance(rooms, list) and 0 < len(rooms) <= MAX_ROOMS
        room_ok = room_ok and all(isinstance(r, str) and 0 < len(r) <= 60 for r in rooms)
        if not room_ok:
            raise ValueError(f"{name}: pick at least one room")
        map_name = raw.get("map")
        if not isinstance(map_name, str) or not 0 < len(map_name) <= 60:
            raise ValueError(f"{name}: pick a map")
        pid = raw.get("id") if isinstance(raw.get("id"), str) and re.fullmatch(r"[a-f0-9]{8}", raw.get("id")) else uuid.uuid4().hex[:8]
        out.append({"id": pid, "name": name, "map": map_name, "rooms": list(dict.fromkeys(rooms))})
    return out


def resolve(preset: dict[str, Any], maps: list[dict[str, Any]]) -> tuple[str, list[str], list[str]]:
    """(map id, room ids, room names that no longer exist). Raises LookupError if the map is gone or no room is left."""
    m = next((x for x in maps if x["name"].strip().lower() == preset["map"].strip().lower()), None)
    if m is None:
        raise LookupError(f"Map {preset['map']!r} was not found")
    by_name = {r["name"].strip().lower(): r["id"] for r in m["rooms"]}
    ids, missing = [], []
    for name in preset["rooms"]:
        rid = by_name.get(name.strip().lower())
        (ids if rid is not None else missing).append(rid if rid is not None else name)
    if not ids:
        raise LookupError("None of this preset's rooms exist any more")
    return m["id"], ids, missing


def find_preset(cfg: Any, name_or_id: str) -> dict[str, Any] | None:
    key = name_or_id.strip().lower()
    for p in cfg.feature("presets", {"items": []})["items"]:
        if p["id"] == name_or_id or p["name"].lower() == key:
            return p
    return None


async def run_preset(sn: Any, preset: dict[str, Any]) -> dict[str, Any]:
    try:
        map_id, ids, missing = resolve(preset, sn.maps)
    except LookupError as exc:
        raise web.HTTPConflict(text=str(exc))
    ok = await sn.clean_rooms(map_id, ids)
    return {"ok": ok, "skipped": missing}


def routes(ctx):
    def items() -> list[dict[str, Any]]:
        return ctx.cfg.feature("presets", {"items": []})["items"]

    async def get_presets(_):
        return web.json_response(items())

    async def put_presets(request):
        try:
            body = await request.json()
            cleaned = clean_presets(body.get("items"))
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
        ctx.cfg.feature("presets", {"items": []})["items"] = cleaned
        ctx.cfg.save()
        return web.json_response(cleaned)

    async def run(request):
        sn = ctx.sn
        if sn is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        preset = find_preset(ctx.cfg, request.match_info["id"])
        if preset is None:
            raise web.HTTPNotFound(text="Unknown preset")
        return web.json_response(await run_preset(sn, preset))

    return [("GET", "/api/presets", get_presets), ("PUT", "/api/presets", put_presets), ("POST", "/api/presets/{id}/run", run)]
