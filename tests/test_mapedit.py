import pytest

from dustboard.features import mapedit as me
from tests.test_server import make_client

MAPS = [{"id": "A", "name": "Huis"}, {"id": "B", "name": "Boven"}]


def test_name_rules():
    assert me.check_name("  Ground   floor ", MAPS, "A") == "Ground floor"
    assert me.check_name("huis", MAPS, "A") == "huis"                      # renaming a map to a case change of itself is fine
    for bad in ("", "x" * 31, "<b>", "Boven", "boven"):
        with pytest.raises(ValueError):
            me.check_name(bad, MAPS, "A")


def test_saved_references_follow_the_rename(configured):
    configured["empty_bin_room"] = {"map": "Huis", "room": "Inkom"}
    configured.feature("presets", {"items": []})["items"] = [{"id": "a", "name": "x", "map": "huis", "rooms": ["r"]},
                                                              {"id": "b", "name": "y", "map": "Boven", "rooms": ["r"]}]
    assert me.rewrite_references(configured, "Huis", "Ground") == 2
    assert configured["empty_bin_room"]["map"] == "Ground"
    assert [p["map"] for p in configured.feature("presets")["items"]] == ["Ground", "Boven"]


class FakeRest:
    def __init__(self):
        self.calls = []

    async def set_map_name(self, map_id, name):
        self.calls.append((map_id, name))
        return {}


class FakeSn:
    connected, robot = True, object()

    def __init__(self):
        self.maps = [dict(m) for m in MAPS]
        self.rest, self.events, self.reloaded = FakeRest(), [], 0
        self.account = type("A", (), {"prime_rest": lambda s: self.rest})()

    def event(self, *a, **k):
        self.events.append(a)

    async def _reload_maps(self):
        self.reloaded += 1

    async def stop(self):
        pass


async def test_rename_route(configured):
    configured["empty_bin_room"] = {"map": "Huis", "room": "Inkom"}
    client, ctx = await make_client(configured)
    ctx.sn = FakeSn()
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.post("/api/maps/A/rename", json={"name": "Boven"})).status == 400
    assert (await client.post("/api/maps/ZZ/rename", json={"name": "New"})).status == 404
    assert ctx.sn.rest.calls == []                                           # refused before anything reached the cloud
    r = await client.post("/api/maps/A/rename", json={"name": "Ground"})
    assert r.status == 200 and (await r.json()) == {"name": "Ground", "updated": 1}
    assert ctx.sn.rest.calls == [("A", "Ground")] and ctx.sn.reloaded == 1 and configured["empty_bin_room"]["map"] == "Ground"
    await client.close()
