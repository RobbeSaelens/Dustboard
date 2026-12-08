import pytest
from aiohttp import web

from dustboard.app import Dustboard, build_schedule_options, clean_days, parse_clock


def test_options_match_the_shape_the_app_stores():
    o = build_schedule_options(name="Morning", blid="B", map_id="B-1", map_version="v1", room_ids=["10", "11"], days=[1, 3],
                               hour=8, minute=30, enabled=True, params={"suctionLevel": 3})
    assert o["frequency"] == "WEEKLY" and o["robot_id"] == "B" and o["enabled"] is True
    assert o["start"] == {"day": [1, 3], "hour": 8, "min": 30}
    cmd = o["commands"][0]["command"]
    assert cmd["command"] == "start" and cmd["p2map_id"] == "B-1" and cmd["user_p2mapv_id"] == "v1"
    assert [r["region_id"] for r in cmd["regions"]] == ["10", "11"]
    assert all(r["type"] == "rid" and r["params"] == {"suctionLevel": 3} for r in cmd["regions"])


@pytest.mark.parametrize("bad", [None, [], [7], [-1], ["1"], [True], "1"])
def test_bad_days_are_refused(bad):
    with pytest.raises(web.HTTPBadRequest):
        clean_days(bad)


@pytest.mark.parametrize("bad", ["8", "25:00", "08:60", "ab:cd", "", None])
def test_bad_times_are_refused(bad):
    with pytest.raises(web.HTTPBadRequest):
        parse_clock(bad)


class FakeRest:
    def __init__(self, raw):
        self.raw, self.created, self.deleted = raw, [], []

    async def get_schedules_raw(self, hh):
        return self.raw

    async def create_schedules(self, hh, items):
        assert len(items) == 1                              # the cloud keeps only the last of a batch
        self.created.append(items[0].to_json())
        return {}

    async def delete_schedule(self, hh, hs_id):
        self.deleted.append(hs_id)
        return {}


def make(configured, raw):
    sn = Dustboard(configured)
    sn.connected, sn.robot = True, object()
    sn.maps = [{"id": "B-1", "name": "Home", "rooms": [{"id": "10", "name": "Living", "area": 5}, {"id": "11", "name": "Bed", "area": 4}]}]
    sn.settings = {"suctionLevel": 2, "carpetBoost": True}
    sn.state = {"p2maps": [{"p2map_id": "B-1", "p2mapv_id": "v9"}]}
    rest = FakeRest(raw)
    sn.account = type("A", (), {"prime_rest": lambda self: rest})()

    async def hh():
        return "HH"

    sn._household_id = hh
    return sn, rest


GOOD = {"name": "  Weekday   clean ", "map": "B-1", "rooms": ["10"], "days": [1, 2], "time": "07:05"}


async def test_create_sends_one_clean_schedule_and_backs_up(configured):
    sn, rest = make(configured, {"household_schedules": []})
    await sn.create_schedule(GOOD)
    (sent,) = rest.created
    assert sent["name"] == "Weekday clean" and sent["robot_id"] == configured["blid"]
    region = sent["commands"][0]["command"]["regions"][0]
    assert region["params"]["suctionLevel"] == 2 and region["params"]["carpetBoost"] is True
    assert sent["commands"][0]["command"]["user_p2mapv_id"] == "v9"
    from dustboard.config import home
    assert list((home() / "backups").glob("schedules-*.json"))


BAD_CHANGES = [{"name": ""}, {"map": "nope"}, {"rooms": []}, {"rooms": ["99"]}, {"days": []}, {"time": "99:99"}, {"enabled": "yes"}]


@pytest.mark.parametrize("change", BAD_CHANGES)
async def test_create_validates_before_touching_the_cloud(configured, change):
    sn, rest = make(configured, {"household_schedules": []})
    with pytest.raises(web.HTTPBadRequest):
        await sn.create_schedule({**GOOD, **change})
    assert rest.created == []


async def test_create_refuses_past_the_limit(configured):
    group = lambda i: {"household_schedule_id": f"h{i}", "schedules": [{"schedule_id": f"s{i}", "options": {}}]}  # noqa: E731
    many = {"household_schedules": [group(i) for i in range(20)]}
    sn, rest = make(configured, many)
    with pytest.raises(web.HTTPConflict):
        await sn.create_schedule(GOOD)
    assert rest.created == []


async def test_delete_only_single_schedule_groups(configured):
    raw = {"household_schedules": [
        {"household_schedule_id": "hA", "schedules": [{"schedule_id": "sA", "options": {"name": "A"}}]},
        {"household_schedule_id": "hB", "schedules": [{"schedule_id": "sB1", "options": {}}, {"schedule_id": "sB2", "options": {}}]}]}
    sn, rest = make(configured, raw)
    await sn.delete_schedule("sA")
    assert rest.deleted == ["hA"]
    with pytest.raises(web.HTTPConflict):
        await sn.delete_schedule("sB1")
    with pytest.raises(web.HTTPNotFound):
        await sn.delete_schedule("nope")
    assert rest.deleted == ["hA"]


async def test_settings_are_read_again_when_the_first_read_raced_the_connection(configured, monkeypatch):
    """After a restart the first settings read can fail (MQTT not up yet); suction must not stay Unknown."""
    import asyncio

    import dustboard.app as app_mod

    calls = []

    class Robot:
        async def get_settings(self):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("no connection to go out on")
            return type("R", (), {"payload": {"state": {"reported": {"suctionLevel": 4, "carpetBoost": True}}}})()

    real_sleep = asyncio.sleep
    monkeypatch.setattr(app_mod.asyncio, "sleep", lambda _s: real_sleep(0))
    sn = Dustboard(configured)
    sn.robot, sn.settings = Robot(), {}
    await sn._retry_settings()
    assert sn.settings.get("suctionLevel") == 4 and len(calls) == 2
