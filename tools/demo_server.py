"""Run Dustboard with a fake robot and demo data, for screenshots and demo recordings. Touches nothing real.

    .venv/bin/python tools/demo_server.py [port]        # default 8811, then open http://127.0.0.1:8811/

It uses a new temporary settings folder (never your real one), never contacts iRobot or GitHub and signs every request in
automatically, so it only listens on 127.0.0.1. Query helpers for capturing: ?p=map|schedule|stats|settings opens that page,
?tab=hist|log opens a tab on the dashboard, ?pick=Kitchen,Living%20room selects rooms.
"""
import os
import sys
import tempfile
import time

os.environ["DUSTBOARD_HOME"] = tempfile.mkdtemp(prefix="dustboard-demo-")
os.environ["DUSTBOARD_NO_MIGRATE"] = "1"

from aiohttp import web  # noqa: E402

from dustboard import auth, server  # noqa: E402
from dustboard.config import DEFAULTS, Config, home  # noqa: E402
from dustboard.features import updates  # noqa: E402

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8811
cfg = Config(home() / "config.json", dict(DEFAULTS))
cfg.update({"email": "demo@example.com", "country": "BE", "blid": "DEMO", "access": auth.hash_code("demo-code-123"),
            "session_secret": auth.new_secret(), "robot_name": "Demo"})
cfg.save()

NAMES = ["Living room", "Kitchen", "Bedroom", "Office", "Hallway", "Bathroom"]
ROOMS = [{"id": str(i), "name": n, "area": round(6 + i * 2.3, 1)} for i, n in enumerate(NAMES)]
MAPS = [{"id": "m0", "name": "Home", "rooms": ROOMS, "hasDock": True}]


class FakeRobot:
    listeners: set = set()
    events: list = []

    def snapshot(self):
        return {"connected": True, "robotOnline": True, "phase": "charge", "phaseText": "Charging / on dock", "cycle": "none", "battery": 86,
                "maps": MAPS, "settings": {"suctionLevel": 4, "carpetBoost": True}, "binPresent": True, "upstairs": False, "error": 0, "sqm": 0,
                "missions": 363, "runtimeHours": 411, "lastUpdate": 0, "name": "Roomba"}

    def map_geometry(self, _id):
        def box(x0, y0, x1, y1):
            return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        boxes = [box(0, 0, 6, 5), box(6, 0, 10, 5), box(0, 5, 4, 9), box(4, 5, 7, 9), box(7, 5, 10, 7), box(7, 7, 10, 9)]
        return {"rooms": [{"id": str(i), "name": NAMES[i], "poly": b} for i, b in enumerate(boxes)], "dock": {"x": 1, "y": 1}}

    def __getattr__(self, _name):
        raise web.HTTPServiceUnavailable()


async def _latest(_session, repo=None):
    return {"version": "0.0.0", "url": "https://github.com/RobbeSaelens/Dustboard/releases", "published": "2026-01-01"}


class _Http:
    async def close(self):
        pass


def history():
    now = int(time.time())
    rows = [(2, "Rooms", "Finished", "ok", "Schedule", 38, 31.5), (9, "Whole house", "Finished", "ok", "App", 64, 58.2),
            (27, "Rooms", "Stuck", "stuck", "Schedule", 12, 6.1), (33, "Rooms", "Finished", "ok", "On the robot", 41, 36.8),
            (51, "Whole house", "Finished", "ok", "Schedule", 70, 61.0), (75, "Rooms", "Cancelled", "cncl", "App", 5, 2.4),
            (99, "Rooms", "Finished", "ok", "Schedule", 35, 29.9)]
    return [{"t": now - h * 3600, "what": w, "result": r, "done": d, "ok": d == "ok", "by": b, "min": m, "sqm": s} for h, w, r, d, b, m, s in rows]


ctx = server.Context(cfg)
ctx.sn = FakeRobot()
updates.fetch_latest = _latest
ctx.http = _Http()
app = server.make_app(ctx)
app.on_startup.clear()
app.on_cleanup.clear()

SCHEDULES = [
    {"id": "a", "name": "Regular Schedule", "enabled": True, "days": [1, 3, 5], "hour": 8, "min": 30, "rooms": ["Living room", "Kitchen", "Hallway", "Bathroom"]},
    {"id": "b", "name": "Weekend deep clean", "enabled": True, "days": [6], "hour": 10, "min": 0, "rooms": ["Living room", "Bedroom", "Office", "Kitchen"]},
    {"id": "c", "name": "Kitchen after dinner", "enabled": False, "days": [1, 2, 3, 4, 5], "hour": 19, "min": 15, "rooms": ["Kitchen"]}]
STATS = {"days": 30, "cleans": 41, "finished": 17, "success_pct": 41, "sqm": 584.2, "hours": 26.9, "by": {"App": 21, "Schedule": 16, "On the robot": 4},
         "stuck_rooms": [{"name": "Hallway", "count": 7}, {"name": "Office", "count": 2}, {"name": "Whole house", "count": 1}],
         "weeks": [{"week": "2026-11-09", "sqm": 61.5, "cleans": 2}, {"week": "2026-11-16", "sqm": 181.9, "cleans": 4}, {"week": "2026-11-23", "sqm": 65, "cleans": 1},
                   {"week": "2026-11-30", "sqm": 197.8, "cleans": 8}, {"week": "2026-12-07", "sqm": 77.6, "cleans": 2}]}


@web.middleware
async def demo(request, handler):
    request = request.clone(headers={**request.headers, "Cookie": auth.COOKIE + "=" + auth.make_cookie(cfg["session_secret"])})
    if request.path == "/api/schedules":
        return web.json_response(SCHEDULES)
    if request.path == "/api/stats":
        return web.json_response(STATS)
    if request.path == "/api/history":
        return web.json_response(history())
    resp = await handler(request)
    if request.path == "/" and getattr(resp, "text", None):
        q, js = request.query, []
        if q.get("p"):
            js.append("document.querySelector('[data-nav=%s]').click()" % q["p"].replace("'", ""))
        if q.get("tab"):
            js.append("setTimeout(()=>document.querySelector('[data-tab=%s]').click(),400)" % q["tab"].replace("'", ""))
        if q.get("pick"):
            picks = [p for p in q["pick"].split(",") if p]
            js.append("setTimeout(()=>{for(const n of %r){const e=[...document.querySelectorAll('button,li,label')].find(x=>x.textContent.trim().startsWith(n)&&!x.querySelector('button'));if(e)e.click()}},700)" % picks)
        if js:
            resp.text = resp.text.replace("</body>", "<script>" + ";".join(js) + "</script></body>")
    return resp


app.middlewares.insert(0, demo)
web.run_app(app, host="127.0.0.1", port=PORT, print=None)
