"""Rename a map in iRobot's cloud. Names are how Dustboard finds maps again after a remap (Empty bin, presets),
so a rename also updates those saved names. Rotating the floor plan is a view setting in the browser only."""

from __future__ import annotations

import re
from typing import Any

from aiohttp import web

NAME_OK = re.compile(r"^[^\x00-\x1f<>]{1,30}$")


def check_name(name: Any, maps: list[dict[str, Any]], map_id: str) -> str:
    clean = " ".join(str(name or "").split())
    if not NAME_OK.match(clean):
        raise ValueError("Use 1 to 30 characters, without < or >")
    if any(m["id"] != map_id and m["name"].strip().lower() == clean.lower() for m in maps):
        raise ValueError("Another map already has that name")
    return clean


def rewrite_references(cfg: Any, old: str, new: str) -> int:
    """Saved things that point at a map by name follow the rename. Returns how many were changed."""
    changed = 0
    room = cfg.get("empty_bin_room")
    if isinstance(room, dict) and str(room.get("map", "")).strip().lower() == old.strip().lower():
        room["map"] = new
        changed += 1
    for p in cfg.feature("presets", {"items": []})["items"]:
        if str(p.get("map", "")).strip().lower() == old.strip().lower():
            p["map"] = new
            changed += 1
    if changed:
        cfg.save()
    return changed


def routes(ctx):
    async def rename(request):
        sn = ctx.sn
        if sn is None or not sn.connected or sn.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        map_id = request.match_info["id"]
        current = next((m for m in sn.maps if m["id"] == map_id), None)
        if current is None:
            raise web.HTTPNotFound(text="Unknown map")
        try:
            name = check_name((await request.json()).get("name"), sn.maps, map_id)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
        if name == current["name"]:
            return web.json_response({"name": name, "updated": 0})
        try:
            await sn.account.prime_rest().set_map_name(map_id, name)
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Map not renamed: {exc}")
        updated = rewrite_references(ctx.cfg, current["name"], name)
        sn.event("info", f"Map '{current['name']}' renamed to '{name}'", notify=False,
                 key="map_renamed", args={"old": current["name"], "new": name})
        await sn._reload_maps()
        return web.json_response({"name": name, "updated": updated})

    return [("POST", "/api/maps/{id}/rename", rename)]
