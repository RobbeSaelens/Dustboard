import time

from dustboard.features import insights as ins

MAPS = [{"id": "B-1", "name": "Huis", "hasDock": True, "rooms": [{"id": "10", "name": "Living"}, {"id": "11", "name": "Bed"}, {"id": "12", "name": "Kitchen"}]},
        {"id": "B-2", "name": "Boven", "hasDock": False, "rooms": [{"id": "10", "name": "Bureau"}]}]
DAY = 86400


def rec(t, **kw):
    base = {"t": t, "ok": True, "done": "ok", "train": False, "whole": False, "map": "Huis", "rooms": [], "sqm": 10, "min": 30, "by": "App", "what": "x"}
    return {**base, **kw}


def test_part_names_and_views():
    assert ins.part_name("irobot_essential_care_main_brush_dmc") == "Main brush"
    assert ins.part_name("care_side_brush_dmc") == "Side brush"
    assert ins.part_name("irobot_essential_care_filter_dmc") == "Filter"
    new = ins.part_view({"part_id": 68, "counter": 54, "count_type": "minutes", "count_remaining": 1500}, {"part_name_id": "care_filter", "buy_url": "u"})
    assert new["name"] == "Filter" and new["used"] == 54 and new["left"] == 25.0 and new["unit"] == "h" and new["status"] == "ok"
    assert ins.part_view({"part_id": 1, "counter": 85}, None)["status"] == "soon"
    assert ins.part_view({"part_id": 1, "counter": 100, "count_remaining": 0}, None)["status"] == "replace"
    assert ins.part_view({"part_id": 147, "counter": 0}, {"counter_enabled": False}) is None
    assert ins.part_view({"part_id": 1, "counter": 400}, None)["used"] == 100


def test_estimate_picks_vacuum_at_current_suction():
    raw = {"smart_maps": [{"smart_map_id": "B-2", "areas": [
        {"area_id": "10", "estimates": [{"value": 800, "params": {"operatingMode": 2, "suctionLevel": 3, "twoPass": False}},
                                         {"value": 500, "params": {"operatingMode": 2, "suctionLevel": 2, "twoPass": False}},
                                         {"value": 999, "params": {"operatingMode": 32, "suctionLevel": 3, "twoPass": False}}]},
        {"area_id": "11", "estimates": [{"value": 600, "params": {"operatingMode": 2, "suctionLevel": 3, "twoPass": True}}]}]}]}
    assert ins.pick_estimate(raw, "B-2", ["10"], 3) == {"seconds": 800, "complete": True}
    assert ins.pick_estimate(raw, "B-2", ["10"], 2)["seconds"] == 500
    assert ins.pick_estimate(raw, "B-2", ["10", "11"], 3) == {"seconds": 800, "complete": False}     # 11 has no one-pass estimate
    assert ins.pick_estimate(raw, "NEW-MAP", ["10"], 3) == {"seconds": None, "complete": False}      # fresh maps have none yet


def test_last_cleaned_rules():
    now = time.time()
    records = [
        rec(now - 1 * DAY, rooms=["Living"]),
        rec(now - 3 * DAY, rooms=["Living", "Bed"]),
        rec(now - 10 * DAY, whole=True),                                           # whole house on the map with a base
        rec(now - 0.5 * DAY, rooms=["Kitchen"], ok=False, done="stuck"),          # does not count
        rec(now - 0.2 * DAY, train=True),                                          # a mapping run is not a clean
        rec(now - 2 * DAY, rooms=["Bureau"], map="Boven"),
        rec(now - 5 * DAY, rooms=["Gone room"], map="Old map"),                    # remapped away: ignored
    ]
    seen = ins.last_cleaned(records, MAPS)
    assert seen["B-1"]["10"] == records[0]["t"] and seen["B-1"]["11"] == records[1]["t"]
    assert seen["B-1"]["12"] == records[2]["t"]                                  # kitchen only via the whole-house run
    assert seen["B-2"] == {"10": records[5]["t"]}
    fresh = ins.freshness(records, MAPS, overdue_days=7, now=now)
    flags = {r["id"]: r["overdue"] for r in fresh["B-1"]}
    assert flags == {"10": False, "11": False, "12": True}
    assert ins.freshness([], MAPS, 7, now=now)["B-1"][0]["last"] is None


def test_stats_totals_weeks_and_stuck():
    now = time.time()
    records = [rec(now - 1 * DAY), rec(now - 2 * DAY, sqm=20), rec(now - 3 * DAY, ok=False, done="stuck", rooms=["Kitchen"]),
               rec(now - 4 * DAY, ok=False, done="cncl"), rec(now - 200 * DAY), rec(now - 1 * DAY, train=True)]
    s = ins.stats(records, 30, now=now)
    assert (s["cleans"], s["finished"], s["success_pct"], s["sqm"]) == (4, 2, 50, 30.0)
    assert s["stuck_rooms"] == [{"name": "Kitchen", "count": 1}]
    assert sum(w["cleans"] for w in s["weeks"]) == 2 and len(s["weeks"]) >= 4
    assert ins.stats([], 30)["success_pct"] is None


class PrimeRest:
    """Only the methods the real Prime client has: reset_robot_parts, not the Classic set_robot_part_counter."""

    def __init__(self):
        self.resets = []

    async def get_robot_parts_raw(self, blid):
        return {"parts": [{"part_id": "67", "counter": 100, "count_type": "minutes", "count_remaining": 0}]}

    async def get_parts_catalog_raw(self, sku, lang, country):
        return {"parts": [{"part_id": "67", "part_name_id": "care_side_brush_dmc"}]}

    async def reset_robot_parts(self, blid, part_ids):
        self.resets.append((blid, list(part_ids)))
        return {}


async def test_mark_as_replaced_uses_the_prime_client_and_needs_confirmation(configured):
    from tests.test_mapedit import FakeSn
    from tests.test_server import make_client

    client, ctx = await make_client(configured)
    sn = FakeSn()
    rest = PrimeRest()
    sn.account = type("A", (), {"prime_rest": lambda s: rest})()
    sn.cfg = configured
    ctx.sn = sn
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.post("/api/parts/67/reset", json={})).status == 400                 # no confirm, nothing sent
    assert (await client.post("/api/parts/99/reset", json={"confirm": True})).status == 404  # not one of this robot's parts
    assert rest.resets == []
    r = await client.post("/api/parts/67/reset", json={"confirm": True})
    assert r.status == 200 and rest.resets == [(configured["blid"], ["67"])]
    await client.close()


def test_shop_links_work_in_a_browser():
    cat = {"sku": "4837322", "part_name_id": "care_side_brush_dmc",
           "buy_url": "https://directory.irobotapi.com/v1/ecom/pdp-app/BE/4837322?utm_source=app"}
    assert ins.shop_url(cat, "Side brush", "BE") == "https://www.irobot.be/nl_BE/search?q=4837322"          # not the app-only link
    assert ins.shop_url(cat, "Side brush", "de").startswith("https://www.google.com/search?q=iRobot+4837322+Side+brush")
    assert ins.shop_url({"buy_url": "https://shop.example/x"}, "x", "BE") == "https://shop.example/x"        # no part number: old link
    assert ins.shop_url({"sku": "../x?", "buy_url": "javascript:1"}, "x", "BE") is None
    v = ins.part_view({"part_id": 67, "counter": 10}, cat, "BE")
    assert v["sku"] == "4837322" and v["buy_url"].startswith("https://www.irobot.be/")


def test_the_warning_threshold_is_adjustable():
    row = {"part_id": 1, "counter": 70}
    assert ins.part_view(row, None)["status"] == "ok"
    assert ins.part_view(row, None, "", soon_pct=60)["status"] == "soon"


async def test_quick_settings_bounds_and_history_limit(configured):
    from tests.test_server import make_client

    client, ctx = await make_client(configured)

    class Sn:
        connected, robot = True, object()

        def __init__(self):
            self.asked = []

        async def history_long(self, days):
            self.asked.append(days)
            return [{"t": i} for i in range(80)]

        async def history(self):
            return [{"t": 1}]

        async def stop(self):
            pass

    ctx.sn = Sn()
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.put("/api/insights/settings", json={"soon_pct": 70, "overdue_days": 5})).status == 200
    assert configured.feature("insights")["soon_pct"] == 70
    for bad in ({"soon_pct": 10}, {"soon_pct": True}, {"overdue_days": 0}, {"nope": 1}):
        assert (await client.put("/api/insights/settings", json=bad)).status == 400
    assert (await client.patch("/api/config", json={"non_stop_min_battery": 30})).status == 200
    assert configured["non_stop_min_battery"] == 30
    for bad in (5, 99, True, "30"):
        assert (await client.patch("/api/config", json={"non_stop_min_battery": bad})).status == 400
    assert len(await (await client.get("/api/history?limit=45")).json()) == 45
    assert len(await (await client.get("/api/history?limit=500")).json()) == 60                 # capped
    assert (await client.get("/api/history?limit=abc")).status == 400
    assert len(await (await client.get("/api/history")).json()) == 1                              # the default stays the quick call
    await client.close()
