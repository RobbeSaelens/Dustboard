"""Read-only insights: care (consumable parts), time estimates, when each room was last cleaned, and stats.

Everything here only READS from iRobot's cloud, except resetting a part's counter, which needs an explicit
confirm from the browser and is only ever called by a person pressing "Mark as replaced".
"""

from __future__ import annotations

import logging
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote_plus

from aiohttp import web

log = logging.getLogger("dustboard")

DEFAULTS = {"overdue_days": 7, "soon_pct": 80}
PARTS_TTL = 600
CATALOG_TTL = 3600
ESTIMATE_TTL = 600

# Friendly names for the part_name_id values iRobot uses. Order matters: first keyword hit wins.
PART_NAMES = (("main_brush", "Main brush"), ("side_brush", "Side brush"), ("filter", "Filter"),
              ("pad", "Cleaning pad"), ("bag", "Dirt bag"), ("bin", "Bin"), ("brush", "Brush"))
UNIT_LABEL = {"minutes": "h", "combo_missions": "cleans", "evacs": "empties"}


# ---------------- pure helpers (unit-tested) ----------------
def part_name(part_name_id: str) -> str:
    low = (part_name_id or "").lower()
    for key, label in PART_NAMES:
        if key in low:
            return label
    return (part_name_id or "Part").replace("_dmc", "").replace("_", " ").strip().capitalize()


def safe_url(url: Any) -> str | None:
    """Only https links reach the page, so a hostile catalogue entry cannot become a javascript: link."""
    return url if isinstance(url, str) and url.startswith("https://") and len(url) <= 500 else None


def shop_url(cat: dict[str, Any], name: str, country: str) -> str | None:
    """Where to buy the part. iRobot's own link in the catalogue is meant for its phone app and lands on the shop's front
    page in a browser, so build one that works: the shop's search for the part number (Belgium, checked), otherwise a web
    search for that number. Falls back to the catalogue link only when there is no part number."""
    sku = str(cat.get("sku") or "")
    if not re.fullmatch(r"[A-Za-z0-9-]{3,20}", sku):
        return safe_url(cat.get("buy_url"))
    if country.upper() == "BE":
        return f"https://www.irobot.be/nl_BE/search?q={sku}"
    return f"https://www.google.com/search?q={quote_plus(f'iRobot {sku} {name}')}"


def part_view(counter: dict[str, Any], catalog: dict[str, Any] | None, country: str = "", soon_pct: int = 80) -> dict[str, Any] | None:
    """One consumable, ready for the browser. `counter` is percent used (0 = new)."""
    cat = catalog or {}
    if cat.get("counter_enabled") is False:
        return None
    used = counter.get("counter")
    used = max(0, min(100, int(used))) if isinstance(used, (int, float)) else None
    count_type = counter.get("count_type") or cat.get("count_type") or "minutes"
    remaining = counter.get("count_remaining")
    left = None
    if isinstance(remaining, (int, float)):
        left = round(remaining / 60, 1) if count_type == "minutes" else int(remaining)
    status = "ok"
    if used is not None and used >= 100:
        status = "replace"
    elif used is not None and used >= soon_pct:
        status = "soon"
    name = part_name(cat.get("part_name_id") or "")
    return {"id": str(counter.get("part_id")), "name": name, "used": used, "left": left, "sku": str(cat.get("sku") or "") or None,
            "unit": UNIT_LABEL.get(count_type, count_type), "status": status, "buy_url": shop_url(cat, name, country)}


def pick_estimate(raw: dict[str, Any], map_id: str, room_ids: list[str], suction: int | None) -> dict[str, Any]:
    """Seconds to clean `room_ids` at the current suction, from iRobot's time estimates. Newer maps may have none yet."""
    want = [str(r) for r in room_ids]
    for sm in raw.get("smart_maps") or []:
        if sm.get("smart_map_id") != map_id:
            continue
        areas = {str(a.get("area_id")): a for a in sm.get("areas") or []}
        total, found = 0, 0
        for rid in want:
            vac = [e for e in (areas.get(rid) or {}).get("estimates") or []
                   if (e.get("params") or {}).get("operatingMode") == 2 and not (e.get("params") or {}).get("twoPass")]
            if not vac:
                continue
            exact = [e for e in vac if (e.get("params") or {}).get("suctionLevel") == suction]
            total += (exact or vac)[0].get("value") or 0
            found += 1
        return {"seconds": total if found else None, "complete": bool(want) and found == len(want)}
    return {"seconds": None, "complete": False}


def last_cleaned(records: list[dict[str, Any]], maps: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """{map id: {room id: timestamp of the last FINISHED clean}}. Stuck and cancelled runs do not count. A
    whole-house run counts for every room on maps with a base; older missions on a remapped floor are ignored."""
    out: dict[str, dict[str, float]] = {m["id"]: {} for m in maps}
    for r in records:
        if not r.get("ok") or r.get("train") or not r.get("t"):
            continue
        for m in maps:
            by_name = {room["name"]: room["id"] for room in m["rooms"]}
            if r.get("whole") and r.get("map") in (None, m["name"]) and m.get("hasDock") is not False:
                ids = list(by_name.values())
            elif r.get("map") == m["name"]:
                ids = [by_name[n] for n in r.get("rooms") or [] if n in by_name]
            else:
                continue
            for rid in ids:
                if r["t"] > out[m["id"]].get(rid, 0):
                    out[m["id"]][rid] = r["t"]
    return out


def freshness(records: list[dict[str, Any]], maps: list[dict[str, Any]], overdue_days: int, now: float | None = None) -> dict[str, Any]:
    now = now or time.time()
    seen = last_cleaned(records, maps)
    result = {}
    for m in maps:
        rooms = []
        for room in m["rooms"]:
            t = seen[m["id"]].get(room["id"])
            days = (now - t) / 86400 if t else None
            rooms.append({"id": room["id"], "last": t, "days": None if days is None else round(days, 1),
                          "overdue": days is None or days >= overdue_days})
        result[m["id"]] = rooms
    return result


def stats(records: list[dict[str, Any]], days: int, now: float | None = None) -> dict[str, Any]:
    now = now or time.time()
    cutoff = now - days * 86400
    rows = [r for r in records if r.get("t") and r["t"] >= cutoff and not r.get("train")]
    done = [r for r in rows if r.get("ok")]
    stuck = Counter()
    for r in rows:
        if r.get("done") == "stuck":
            for name in r.get("rooms") or [r.get("what") or "Unknown"]:
                stuck[name] += 1
    weeks: dict[str, dict[str, float]] = defaultdict(lambda: {"sqm": 0.0, "cleans": 0})
    for r in done:
        start = datetime.fromtimestamp(r["t"]).date()
        monday = start - timedelta(days=start.weekday())
        weeks[monday.isoformat()]["sqm"] += r.get("sqm") or 0
        weeks[monday.isoformat()]["cleans"] += 1
    this_monday = datetime.fromtimestamp(now).date()
    this_monday -= timedelta(days=this_monday.weekday())
    series = []
    for i in range(max(1, min(12, days // 7 + 1)) - 1, -1, -1):
        key = (this_monday - timedelta(weeks=i)).isoformat()
        w = weeks.get(key, {"sqm": 0.0, "cleans": 0})
        series.append({"week": key, "sqm": round(w["sqm"], 1), "cleans": int(w["cleans"])})
    return {"days": days, "cleans": len(rows), "finished": len(done),
            "success_pct": round(100 * len(done) / len(rows)) if rows else None,
            "sqm": round(sum(r.get("sqm") or 0 for r in done), 1),
            "hours": round(sum(r.get("min") or 0 for r in done) / 60, 1),
            "by": dict(Counter(r.get("by") or "Unknown" for r in rows)),
            "stuck_rooms": [{"name": n, "count": c} for n, c in stuck.most_common(5)], "weeks": series}


# ---------------- web ----------------
def routes(ctx):
    cache: dict[str, tuple[float, Any]] = {}

    def need_robot() -> Any:
        sn = ctx.sn
        if sn is None or not sn.connected or sn.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        return sn

    async def cached(key: str, ttl: float, make):
        hit = cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        value = await make()
        cache[key] = (time.time(), value)
        return value

    async def load_parts(sn) -> list[dict[str, Any]]:
        rest = sn.account.prime_rest()
        blid, sku = sn.cfg["blid"], sn.cfg.get("robot_sku") or ""
        raw = await cached("parts", PARTS_TTL, lambda: rest.get_robot_parts_raw(blid))
        cat = await cached("catalog", CATALOG_TTL, lambda: rest.get_parts_catalog_raw(sku, "en-US", sn.cfg.get("country") or "US"))
        by_id = {str(p.get("part_id")): p for p in (cat or {}).get("parts") or []}
        country, soon = sn.cfg.get("country") or "", ctx.cfg.feature("insights", DEFAULTS)["soon_pct"]
        views = [part_view(c, by_id.get(str(c.get("part_id"))), country, soon) for c in (raw or {}).get("parts") or []]
        return [v for v in views if v and v["used"] is not None]

    async def get_parts(request):
        try:
            return web.json_response(await load_parts(need_robot()))
        except web.HTTPException:
            raise
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Parts unavailable: {exc}")

    async def post_part_reset(request):
        sn = need_robot()
        body = await request.json() if request.can_read_body else {}
        if body.get("confirm") is not True:
            raise web.HTTPBadRequest(text="Confirm that you replaced this part")
        part_id = request.match_info["id"]
        if part_id not in {p["id"] for p in await load_parts(sn)}:
            raise web.HTTPNotFound(text="Unknown part")
        try:
            # reset_robot_parts is the Prime client call; set_robot_part_counter exists on the Classic client only
            await sn.account.prime_rest().reset_robot_parts(sn.cfg["blid"], [part_id])
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Counter not reset: {exc}")
        cache.pop("parts", None)
        sn.event("info", f"Part {part_id} marked as replaced", notify=False, key="part_replaced", args={"part": part_id})
        return web.json_response(await load_parts(sn))

    async def get_estimate(request):
        sn = need_robot()
        map_id = request.query.get("map", "")
        rooms = [r for r in request.query.get("rooms", "").split(",") if r]
        if not map_id or not rooms:
            raise web.HTTPBadRequest(text="map and rooms are required")
        try:
            raw = await cached("estimates", ESTIMATE_TTL, lambda: sn.account.prime_rest().get_time_estimates(sn.cfg["blid"]))
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Estimate unavailable: {exc}")
        return web.json_response(pick_estimate(raw, map_id, rooms, (sn.settings or {}).get("suctionLevel")))

    async def get_freshness(request):
        sn = need_robot()
        days = ctx.cfg.feature("insights", DEFAULTS)["overdue_days"]
        records = await sn.history_long(90)
        return web.json_response({"overdue_days": days, "maps": freshness(records, sn.maps, days)})

    async def get_stats(request):
        sn = need_robot()
        try:
            days = max(7, min(90, int(request.query.get("days", "30"))))
        except ValueError:
            raise web.HTTPBadRequest(text="days must be a number")
        return web.json_response(stats(await sn.history_long(90), days))

    async def get_settings(_):
        return web.json_response(ctx.cfg.feature("insights", DEFAULTS))

    async def put_settings(request):
        body = await request.json()
        box = ctx.cfg.feature("insights", DEFAULTS)
        limits = {"overdue_days": (1, 60), "soon_pct": (50, 95)}
        for key, value in body.items():
            if key not in limits:
                raise web.HTTPBadRequest(text=f"cannot change {key!r}")
            low, high = limits[key]
            if type(value) is not int or not low <= value <= high:
                raise web.HTTPBadRequest(text=f"{key} must be a whole number from {low} to {high}")
            box[key] = value
        cache.pop("parts", None)
        ctx.cfg.save()
        return web.json_response(ctx.cfg.feature("insights", DEFAULTS))

    return [("GET", "/api/parts", get_parts), ("POST", "/api/parts/{id}/reset", post_part_reset),
            ("GET", "/api/estimate", get_estimate), ("GET", "/api/rooms/freshness", get_freshness),
            ("GET", "/api/stats", get_stats), ("GET", "/api/insights/settings", get_settings),
            ("PUT", "/api/insights/settings", put_settings)]
