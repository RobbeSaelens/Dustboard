"""`dustboard --demo`: the simulated robot behaves like a robot, and the demo cannot touch anything real."""

import asyncio
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

import dustboard.server as server
from dustboard import demo

H = {"Content-Type": "application/json"}


async def start(configured, tick=0.01):
    ctx = server.Context(configured)
    ctx.robot_factory = lambda cfg: demo.DemoRobot(cfg, tick=tick)
    client = TestClient(TestServer(server.make_app(ctx)))
    await client.start_server()
    await client.post("/api/login", json={"code": "correct horse"})
    return client, ctx


async def state(client):
    return await (await client.get("/api/state")).json()


async def until(client, phase, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        s = await state(client)
        if s["phase"] == phase:
            return s
        await asyncio.sleep(0.02)
    raise AssertionError(f"never reached {phase}: {await state(client)}")


async def test_a_simulated_clean_runs_pauses_resumes_and_finishes(configured):
    client, ctx = await start(configured)
    s = await state(client)
    assert s["connected"] and s["phase"] == "charge" and [r["name"] for r in s["maps"][0]["rooms"]] == demo.NAMES
    r = await client.post("/api/clean", json={"map": demo.MAP_ID, "rooms": ["0"]})
    assert (await r.json())["ok"] is True
    run = await until(client, "run")
    assert run["cycle"] == "clean"
    assert (await client.post("/api/clean", json={"map": demo.MAP_ID, "rooms": ["1"]})).status == 409      # busy
    await client.post("/api/cmd/pause")
    assert (await until(client, "stop"))["cycle"] == "clean"
    await client.post("/api/cmd/resume")
    await until(client, "run")
    done = await until(client, "charge")
    assert done["sqm"] > 0 and done["missions"] == 364 and done["position"] is None
    history = await (await client.get("/api/history")).json()
    assert history[0]["what"] == "Living room" and history[0]["ok"] is True
    assert any("Cleaning finished" in e["text"] for e in done["events"])
    await client.close()


async def test_stop_and_dock_end_the_mission_and_battery_drops(configured):
    client, ctx = await start(configured, tick=0.05)
    start_battery = (await state(client))["battery"]
    await client.post("/api/cmd/start")
    await until(client, "run")
    await asyncio.sleep(1.0)
    assert (await state(client))["battery"] < start_battery
    await client.post("/api/cmd/stop")
    assert (await until(client, "stop"))["cycle"] == "none"
    await client.post("/api/cmd/dock")
    await until(client, "charge")
    assert (await (await client.get("/api/history")).json())[0]["result"] == "Cancelled"
    await client.close()


async def test_settings_schedules_and_history_work_in_memory(configured):
    client, ctx = await start(configured)
    assert (await client.post("/api/setting", json={"key": "suctionLevel", "value": 2})).status == 200
    assert (await state(client))["settings"]["suctionLevel"] == 2
    assert (await client.post("/api/setting", json={"key": "suctionLevel", "value": 9})).status == 400
    made = await client.post("/api/schedules", json={"name": "Test", "days": [2], "time": "07:15", "map": demo.MAP_ID, "rooms": ["1"]})
    rows = await made.json()
    new = next(r for r in rows if r["name"] == "Test")
    assert new["rooms"] == ["Kitchen"] and (new["hour"], new["min"]) == (7, 15)
    await client.post(f"/api/schedule/{new['id']}", json={"enabled": False})
    assert next(r for r in await (await client.get("/api/schedules")).json() if r["id"] == new["id"])["enabled"] is False
    await client.delete(f"/api/schedule/{new['id']}")
    assert all(r["id"] != new["id"] for r in await (await client.get("/api/schedules")).json())
    assert len(await (await client.get("/api/history")).json()) == 7
    await client.close()


def test_the_demo_banner_follows_the_language():
    assert "simulated robot" in demo.banner_html("en-US,en")
    assert "gesimuleerde" in demo.banner_html("nl-BE,nl")


def test_demo_never_uses_your_settings_or_the_network(tmp_path, monkeypatch):
    """run() points DUSTBOARD_HOME at a new folder and forces localhost, whatever the environment says."""
    import os

    monkeypatch.setenv("DUSTBOARD_HOME", str(tmp_path / "real"))
    monkeypatch.setenv("DUSTBOARD_HOST", "0.0.0.0")
    started = {}

    def fake_run_app(app, host, port, **kw):
        started.update(host=host, port=port, home=os.environ["DUSTBOARD_HOME"], env_host=os.environ.get("DUSTBOARD_HOST"))

    monkeypatch.setattr(demo.web, "run_app", fake_run_app)
    demo.run(8899)
    assert started["host"] == "127.0.0.1" and started["port"] == 8899
    assert started["home"] != str(tmp_path / "real") and "dustboard-demo-" in started["home"] and started["env_host"] is None
    assert not (tmp_path / "real").exists()


def test_demo_flag_rules(monkeypatch):
    monkeypatch.setattr("sys.argv", ["dustboard", "--demo", "service", "status"])
    with pytest.raises(SystemExit) as e:
        server.main()
    assert "cannot be combined" in str(e.value)
    monkeypatch.setattr("sys.argv", ["dustboard", "--port", "9000"])
    with pytest.raises(SystemExit) as e:
        server.main()
    assert "only for --demo" in str(e.value)


async def test_care_dnd_estimates_and_freshness_answer_in_the_demo(configured):
    client, ctx = await start(configured)
    parts = await (await client.get("/api/parts")).json()
    assert {p["name"] for p in parts} == {"Main brush", "Side brush", "Filter"}
    await client.post("/api/parts/main_brush/reset", json={"confirm": True})
    assert next(p for p in await (await client.get("/api/parts")).json() if p["id"] == "main_brush")["used"] == 0
    assert (await (await client.get("/api/dnd")).json())["daily"] == {"start": "22:00", "end": "07:00"}
    await client.put("/api/dnd", json={"start": "23:30", "end": "06:00"})
    assert (await (await client.get("/api/dnd")).json())["daily"] == {"start": "23:30", "end": "06:00"}
    est = await (await client.get(f"/api/estimate?map={demo.MAP_ID}&rooms=0,1")).json()
    assert est["complete"] is True and est["seconds"] > 0
    fresh = (await (await client.get("/api/rooms/freshness")).json())["maps"][demo.MAP_ID]
    assert len(fresh) == len(demo.ROOMS) and fresh[0]["overdue"] is False
    await client.close()
