import pytest

from dustboard.features import dnd
from tests.test_mapedit import FakeSn
from tests.test_server import make_client


def test_minutes_and_clock_roundtrip():
    assert dnd.to_minutes("22:00") == 1320 and dnd.to_minutes("07:30") == 450 and dnd.to_clock(1320) == "22:00"
    for bad in ("24:00", "7:5", "", "ab"):
        with pytest.raises(ValueError):
            dnd.to_minutes(bad)
    assert dnd.to_clock(1440) is None and dnd.to_clock(None) is None and dnd.to_clock(True) is None


def test_view_handles_every_shape():
    assert dnd.view({"dailyStart": 1320, "dailyEnd": 450}) == {"daily": {"start": "22:00", "end": "07:30"}, "ends_at": None}
    assert dnd.view({}) == {"daily": None, "ends_at": None} and dnd.view(None)["daily"] is None
    assert dnd.view({"endsAt": 99})["ends_at"] == 99


class DndRest:
    def __init__(self, stored=None, stale=False):
        self.stored, self.stale, self.writes = stored or {}, stale, []

    async def get_dnd_settings_raw(self, hh):
        return self.stored

    async def set_dnd_settings(self, hh, body):
        self.writes.append(body)
        if not self.stale:
            self.stored = dict(body)
        return {}


def robot(rest):
    sn = FakeSn()
    sn.rest = rest
    sn.account = type("A", (), {"prime_rest": lambda s: rest})()

    async def hh():
        return "HH"

    sn._household_id = hh
    return sn


async def test_dnd_routes(configured):
    client, ctx = await make_client(configured)
    rest = DndRest()
    ctx.sn = robot(rest)
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await (await client.get("/api/dnd")).json())["daily"] is None
    assert (await client.put("/api/dnd", json={"start": "25:00", "end": "07:00"})).status == 400
    assert (await client.put("/api/dnd", json={"start": "22:00", "end": "22:00"})).status == 400
    assert rest.writes == []
    ok = await client.put("/api/dnd", json={"start": "22:00", "end": "07:00"})
    assert ok.status == 200 and rest.writes == [{"dailyStart": 1320, "dailyEnd": 420}]
    assert (await ok.json())["daily"] == {"start": "22:00", "end": "07:00"}
    await client.close()


async def test_dnd_reports_when_the_cloud_disagrees(configured):
    client, ctx = await make_client(configured)
    ctx.sn = robot(DndRest(stale=True))
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.put("/api/dnd", json={"start": "22:00", "end": "07:00"})).status == 409
    await client.close()
