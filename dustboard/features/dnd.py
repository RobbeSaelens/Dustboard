"""The robot's Do Not Disturb (quiet hours), read and set through iRobot's cloud.

iRobot's newer apps no longer ship this screen, so the cloud may stop answering. Everything here fails soft: if
reading it fails, the page just hides the section. This is the robot's own quiet time; Dustboard's notification
quiet hours are separate (Settings, Notification events).
"""

from __future__ import annotations

import re
from typing import Any

from aiohttp import web

CLOCK = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def to_minutes(clock: str) -> int:
    m = CLOCK.match(str(clock))
    if not m:
        raise ValueError("Times look like 22:00")
    return int(m.group(1)) * 60 + int(m.group(2))


def to_clock(minutes: Any) -> str | None:
    if type(minutes) is not int or not 0 <= minutes <= 1439:
        return None
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def view(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    start, end = to_clock(raw.get("dailyStart")), to_clock(raw.get("dailyEnd"))
    return {"daily": {"start": start, "end": end} if start and end else None, "ends_at": raw.get("endsAt")}


def routes(ctx):
    def need_robot():
        sn = ctx.sn
        if sn is None or not sn.connected or sn.robot is None:
            raise web.HTTPServiceUnavailable(text="Not connected to the robot yet")
        return sn

    async def read(sn) -> dict[str, Any]:
        try:
            return view(await sn.account.prime_rest().get_dnd_settings_raw(await sn._household_id()))
        except web.HTTPException:
            raise
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Do Not Disturb is not available: {type(exc).__name__}")

    async def get_dnd(_):
        return web.json_response(await read(need_robot()))

    async def put_dnd(request):
        sn = need_robot()
        body = await request.json()
        try:
            start, end = to_minutes(body.get("start")), to_minutes(body.get("end"))
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
        if start == end:
            raise web.HTTPBadRequest(text="Start and end must differ")
        try:
            await sn.account.prime_rest().set_dnd_settings(await sn._household_id(), {"dailyStart": start, "dailyEnd": end})
        except Exception as exc:
            raise web.HTTPServiceUnavailable(text=f"Not saved: {exc}")
        after = await read(sn)
        if after["daily"] != {"start": to_clock(start), "end": to_clock(end)}:
            raise web.HTTPConflict(text="iRobot accepted the change but reports something else. Check the iRobot app.")
        sn.event("info", f"Do Not Disturb set to {to_clock(start)}-{to_clock(end)}", notify=False,
                 key="dnd_set", args={"start": to_clock(start), "end": to_clock(end)})
        return web.json_response(after)

    return [("GET", "/api/dnd", get_dnd), ("PUT", "/api/dnd", put_dnd)]
