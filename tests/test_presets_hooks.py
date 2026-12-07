import pytest

from dustboard.features import presets
from tests.test_server import make_client

MAPS = [{"id": "B-1", "name": "Huis", "rooms": [{"id": "10", "name": "Living"}, {"id": "11", "name": "Slaapkamer"}]}]


def test_preset_validation():
    ok = presets.clean_presets([{"name": "  Quick   living ", "map": "Huis", "rooms": ["Living", "Living"]}])
    assert ok[0]["name"] == "Quick living" and ok[0]["rooms"] == ["Living"] and len(ok[0]["id"]) == 8
    for bad in ("x", [{"name": "", "map": "Huis", "rooms": ["a"]}], [{"name": "a", "map": "Huis", "rooms": []}],
                [{"name": "a", "map": "", "rooms": ["a"]}], [{"name": "<b>", "map": "Huis", "rooms": ["a"]}],
                [{"name": "A", "map": "Huis", "rooms": ["a"]}, {"name": "a", "map": "Huis", "rooms": ["a"]}],
                [{"name": str(i), "map": "m", "rooms": ["a"]} for i in range(30)]):
        with pytest.raises(ValueError):
            presets.clean_presets(bad)


def test_resolve_by_name_survives_remap_and_reports_missing():
    p = {"map": "huis", "rooms": ["living", "Gone"]}
    assert presets.resolve(p, MAPS) == ("B-1", ["10"], ["Gone"])
    with pytest.raises(LookupError):
        presets.resolve({"map": "Nope", "rooms": ["Living"]}, MAPS)
    with pytest.raises(LookupError):
        presets.resolve({"map": "Huis", "rooms": ["Gone"]}, MAPS)


class FakeSn:
    def __init__(self):
        self.calls, self.events = [], []
        self.maps = MAPS

    async def clean_rooms(self, map_id, ids):
        self.calls.append(("clean", map_id, ids))
        return True

    async def command(self, name, initiator="localApp"):
        self.calls.append(("cmd", name))
        return True

    def event(self, *a, **k):
        self.events.append(a)

    async def stop(self):
        pass


async def test_preset_routes_and_run(configured):
    client, ctx = await make_client(configured)
    ctx.sn = FakeSn()
    await client.post("/api/login", json={"code": "correct horse"})
    r = await client.put("/api/presets", json={"items": [{"name": "Bedroom", "map": "Huis", "rooms": ["Slaapkamer"]}]})
    assert r.status == 200
    saved = (await r.json())[0]
    assert (await client.put("/api/presets", json={"items": [{"name": "", "map": "Huis", "rooms": ["x"]}]})).status == 400
    run = await client.post(f"/api/presets/{saved['id']}/run")
    assert run.status == 200 and ctx.sn.calls == [("clean", "B-1", ["11"])]
    assert (await client.post("/api/presets/nope/run")).status == 404
    await client.close()


async def test_webhook_rules(configured):
    client, ctx = await make_client(configured)
    ctx.sn = FakeSn()
    configured.feature("presets", {"items": []})["items"] = presets.clean_presets([{"name": "Bed room", "map": "Huis", "rooms": ["Slaapkamer"]}])
    assert (await client.post("/hook/whatever/dock")).status == 404                  # no token set: webhook is off
    await client.post("/api/login", json={"code": "correct horse"})
    token = (await (await client.post("/api/hooks/regenerate")).json())["token"]
    assert len(token) >= 24
    client.session.cookie_jar.clear()                                                 # from here on: no login cookie at all
    assert (await client.get(f"/hook/{token}/dock")).status == 405                    # link previews must not drive the robot
    assert (await client.post("/hook/wrong-token/dock")).status == 404
    ok = await client.post(f"/hook/{token}/dock", headers={"Origin": "http://shortcut.example"})  # not a browser page: no Origin rule
    assert ok.status == 200 and ctx.sn.calls[-1] == ("cmd", "dock")
    assert (await client.post(f"/hook/{token}/selfdestruct")).status == 400
    assert (await client.post(f"/hook/{token}/preset/Bed%20room")).status == 200 and ctx.sn.calls[-1][0] == "clean"
    assert (await client.post(f"/hook/{token}/preset/Nope")).status == 404
    assert (await client.get("/api/hooks")).status == 401                             # managing it needs the login
    await client.close()


async def test_webhook_failures_are_rate_limited(configured):
    client, ctx = await make_client(configured)
    ctx.sn = FakeSn()
    codes = [(await client.post(f"/hook/guess{i}/dock")).status for i in range(12)]
    assert codes[:10] == [404] * 10 and 429 in codes[10:]
    await client.close()


async def test_webhook_token_can_be_disabled_and_is_not_in_config(configured):
    client, ctx = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    token = (await (await client.post("/api/hooks/regenerate")).json())["token"]
    for path in ("/api/config", "/api/about", "/api/hooks"):
        assert token not in await (await client.get(path)).text()
    assert (await client.post("/api/hooks/disable")).status == 200
    assert (await client.post(f"/hook/{token}/dock")).status == 404
    await client.close()




async def test_webhook_is_limited_and_only_offers_the_documented_actions(configured):
    client, ctx = await make_client(configured)
    ctx.sn = FakeSn()
    await client.post("/api/login", json={"code": "correct horse"})
    token = (await (await client.post("/api/hooks/regenerate")).json())["token"]
    client.session.cookie_jar.clear()
    for action in ("spot", "evac", "stopevac"):
        assert (await client.post(f"/hook/{token}/{action}")).status == 400
    codes = [(await client.post(f"/hook/{token}/find")).status for _ in range(14)]
    assert codes.count(200) == 9 and codes[-1] == 429                     # 12 right-token calls a minute in all (3 went on bad actions)
    assert ctx.sn.events == []                                            # and calls do not fill the event log
    await client.close()


async def test_a_wrong_caller_cannot_lock_out_right_token_calls(configured):
    client, ctx = await make_client(configured)
    ctx.sn = FakeSn()
    await client.post("/api/login", json={"code": "correct horse"})
    token = (await (await client.post("/api/hooks/regenerate")).json())["token"]
    client.session.cookie_jar.clear()
    for i in range(12):
        await client.post(f"/hook/bad{i}/dock")
    assert (await client.post(f"/hook/{token}/dock")).status == 200       # the token is checked before the limiter
    await client.close()


async def test_new_access_code_replaces_the_webhook_token_and_reset_clears_features(configured):
    client, ctx = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    old = (await (await client.post("/api/hooks/regenerate")).json())["token"]
    configured.feature("notify")["discord_url"] = "https://discord.com/api/webhooks/1/x"
    r = await client.post("/api/access", json={"current": "correct horse", "new": "a brand new code"})
    assert (await r.json())["hook_rotated"] is True
    new = (await (await client.post("/api/hooks/reveal")).json())["token"]
    assert new and new != old
    await client.post("/api/connection/forget", json={"code": "a brand new code"})
    assert configured.get("features") == {}
    await client.close()
