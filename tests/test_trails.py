"""Trails: recording from fake position events, the 5000 point cap, id safety, pruning, heat map, atomic writes."""

import json
import os
import stat
import time

import pytest

from dustboard.config import home
from dustboard.features import trails
from tests.test_server import make_client


class FakeSn:
    def __init__(self, mission_id="M1", state=None):
        self._mission_id = mission_id
        self.state = state if state is not None else {"cleanMissionStatus": {"missionId": mission_id}}
        self.subscribers = []

    def subscribe(self, fn):
        self.subscribers.append(fn)

    def emit(self, kind, data=None):
        for fn in self.subscribers:
            fn(kind, data)

    def move(self, x, y):
        self.emit("position", {"x": x, "y": y, "a": 0.0, "t": time.time()})


def recorder(**kw):
    sn = FakeSn(**kw)
    trails.on_robot(None, sn)
    return sn, trails._recorder


def stored(mid):
    return json.loads((home() / "trails" / f"{mid}.json").read_text())


def test_records_only_moves_of_015m_and_flushes_on_mission_end():
    sn, _ = recorder()
    sn.emit("phase", {"prev": "charge", "phase": "run", "mission": {}})
    sn.move(0, 0)
    sn.move(0.05, 0.05)          # too close
    sn.move(0.2, 0)              # 0.2 from the first point: kept
    sn.move(0.2, 0.1)            # 0.1 from the last: skipped
    sn.move(1.234, 5.678)
    assert not (home() / "trails" / "M1.json").exists()      # nothing flushed yet
    sn.emit("mission_end", {"phase": "hmPostMsn", "mission": {}})
    doc = stored("M1")
    assert doc["points"] == [[0, 0], [0.2, 0], [1.23, 5.68]]
    assert doc["mission_id"] == "M1" and doc["map_id"] is None
    assert doc["ended"] >= doc["started"]
    sn.move(9, 9)                # after the end (driving home): ignored
    assert stored("M1")["points"] == [[0, 0], [0.2, 0], [1.23, 5.68]]


def test_resumed_mission_keeps_recording():
    sn, _ = recorder()
    sn.move(0, 0)
    sn.emit("mission_end", {"phase": "hmMidMsn", "mission": {}})
    sn.emit("phase", {"prev": "hmMidMsn", "phase": "run", "mission": {}})
    sn.move(1, 1)
    sn.emit("mission_end", {"phase": "charge", "mission": {}})
    assert stored("M1")["points"] == [[0, 0], [1, 1]]


def test_new_mission_starts_a_new_file():
    sn, _ = recorder()
    sn.move(0, 0)
    sn.move(1, 0)
    sn._mission_id = "M2"
    sn.move(5, 5)
    assert stored("M1")["points"] == [[0, 0], [1, 0]]       # the old one was saved when the new one began
    sn.emit("mission_end", {})
    assert stored("M2")["points"] == [[5, 5]]


def test_point_cap(monkeypatch):
    monkeypatch.setattr(trails, "MAX_POINTS", 50)
    sn, _ = recorder()
    for i in range(200):
        sn.move(i, 0)
    sn.emit("mission_end", {})
    assert len(stored("M1")["points"]) == 50


def test_default_cap_is_5000():
    assert trails.MAX_POINTS == 5000


def test_periodic_flush_while_running(monkeypatch):
    sn, rec = recorder()
    sn.move(0, 0)
    assert not (home() / "trails" / "M1.json").exists()
    rec.last_flush -= trails.FLUSH_EVERY + 1                 # a minute has passed
    sn.move(1, 0)
    assert stored("M1")["points"] == [[0, 0], [1, 0]] and stored("M1")["ended"] is None


def test_bad_input_never_raises():
    sn, _ = recorder()
    for bad in (None, "x", {}, {"x": "a", "y": 1}, {"x": float("nan"), "y": 0}, {"x": True, "y": 0}):
        sn.emit("position", bad)
    sn.emit("phase", None)
    sn.emit("mission_end", None)
    assert not (home() / "trails").exists() or not list((home() / "trails").glob("*.json"))


def test_unsafe_mission_id_is_not_recorded():
    sn, _ = recorder(mission_id="../../evil")
    sn.move(0, 0)
    sn.move(1, 1)
    sn.emit("mission_end", {})
    assert not list(home().rglob("evil*"))


def test_write_failure_is_logged_not_raised(monkeypatch):
    sn, _ = recorder()
    monkeypatch.setattr(trails, "write_trail", lambda doc: (_ for _ in ()).throw(OSError("disk full")))
    sn.move(0, 0)
    sn.emit("mission_end", {})                               # must not raise


@pytest.mark.parametrize("bad", ["", ".", "..", "../x", "a/b", "a\\b", ".hidden", "a..b", "x" * 200, "a b", "a\x00b", None, 5])
def test_valid_id_rejects(bad):
    assert not trails.valid_id(bad)


@pytest.mark.parametrize("good", ["M1", "abc-123_x.y", "0F3A9C21-1111-2222-3333-444455556666"])
def test_valid_id_accepts(good):
    assert trails.valid_id(good)


def test_trail_path_traversal_raises():
    with pytest.raises(ValueError):
        trails.trail_path("../config")


def test_map_id_only_from_known_p2maps():
    state = {"p2maps": [{"p2map_id": "MAP1"}], "lastCommand": {"p2map_id": "MAP1"}}
    assert trails.active_map_id(state) == "MAP1"
    assert trails.active_map_id({"p2maps": [{"p2map_id": "MAP1"}], "lastCommand": {"p2map_id": "OTHER"}}) is None
    assert trails.active_map_id({}) is None
    sn, _ = recorder(state={"cleanMissionStatus": {"missionId": "M1"}, **state})
    sn.move(0, 0)
    sn.emit("mission_end", {})
    assert stored("M1")["map_id"] == "MAP1"


def test_atomic_write_mode_600_and_no_temp_left():
    trails.write_trail({"mission_id": "A1", "map_id": None, "started": 1, "ended": 2, "points": [[0, 0]]})
    path = home() / "trails" / "A1.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["A1.json"]


def test_failed_write_keeps_old_file_and_removes_temp(monkeypatch):
    trails.write_trail({"mission_id": "A1", "map_id": None, "started": 1, "ended": 2, "points": [[0, 0]]})

    def boom(src, dst):
        raise OSError("rename failed")

    with monkeypatch.context() as m:
        m.setattr(os, "replace", boom)
        with pytest.raises(OSError):
            trails.write_trail({"mission_id": "A1", "map_id": None, "started": 1, "ended": 2, "points": [[9, 9]]})
    assert stored("A1")["points"] == [[0, 0]]                # the previous recording is intact
    assert [p.name for p in (home() / "trails").iterdir()] == ["A1.json"]


def test_prune_keeps_newest(monkeypatch):
    for i in range(8):
        trails.write_trail({"mission_id": f"T{i}", "map_id": None, "started": i, "ended": i, "points": [[0, 0]]})
        os.utime(home() / "trails" / f"T{i}.json", (1000 + i, 1000 + i))
    (home() / "trails" / "notes.txt").write_text("not a trail")
    trails.prune(keep=3)
    assert sorted(p.name for p in (home() / "trails").glob("T*.json")) == ["T5.json", "T6.json", "T7.json"]
    assert (home() / "trails" / "notes.txt").exists()


def test_flush_prunes_to_keep_limit(monkeypatch):
    monkeypatch.setattr(trails, "KEEP", 3)
    sn, _ = recorder()
    for i in range(6):
        sn._mission_id = f"R{i}"
        sn.move(0, 0)
        sn.emit("mission_end", {})
        os.utime(home() / "trails" / f"R{i}.json", (2000 + i, 2000 + i))
    assert sorted(p.stem for p in (home() / "trails").glob("R*.json")) == ["R3", "R4", "R5"]


def doc(mid, started, points, map_id="MAP1"):
    return {"mission_id": mid, "map_id": map_id, "started": started, "ended": started + 1, "points": points}


def test_heat_aggregates_and_filters():
    now = 10_000_000.0
    docs = [doc("a", now - 86400, [[0.1, 0.1], [0.2, 0.2], [0.3, 0.1], [-0.1, -0.1]]),
            doc("b", now - 40 * 86400, [[0.1, 0.1]]),                 # too old for 30 days
            doc("c", now - 100, [[0.1, 0.1]], map_id="MAP2"),
            doc("d", now - 100, [[0.1, 0.1]], map_id=None)]
    out = trails.heat(docs, "MAP1", 30, now)
    assert out["cell"] == 0.25 and out["trails"] == 1
    assert out["cells"] == [[-1, -1, 1], [0, 0, 2], [1, 0, 1]]
    nofilter = trails.heat(docs, None, 30, now)
    assert nofilter["trails"] == 3                                    # a, c and d (unknown map included)
    assert [0, 0, 4] in nofilter["cells"]
    assert trails.heat(docs, "MAP1", 60, now)["trails"] == 2


async def test_routes_need_login_and_work(configured):
    client, _ = await make_client(configured)
    for path in ("/api/trails", "/api/trails/heat", "/api/trails/x"):
        assert (await client.get(path)).status == 401
    await client.post("/api/login", json={"code": "correct horse"})
    now = time.time()
    trails.write_trail(doc("old", now - 500, [[0, 0], [1, 1]]))
    trails.write_trail(doc("new", now - 100, [[0, 0], [0.3, 0], [1, 1]], map_id=None))
    (home() / "trails" / "junk.json").write_text("{not json")
    lst = await (await client.get("/api/trails")).json()
    assert [t["id"] for t in lst] == ["new", "old"]
    assert lst[0] == {"id": "new", "started": lst[0]["started"], "ended": lst[0]["ended"], "points": 3, "map_id": None}
    one = await (await client.get("/api/trails/old")).json()
    assert one["points"] == [[0, 0], [1, 1]]
    assert (await client.get("/api/trails/missing")).status == 404
    assert (await client.get("/api/trails/..%2Fconfig")).status in (400, 404)
    assert (await client.get("/api/trails/.hidden")).status == 400
    heat = await (await client.get("/api/trails/heat?map=MAP1&days=30")).json()
    assert heat["trails"] == 1 and heat["cell"] == 0.25
    assert (await client.get("/api/trails/heat?days=abc")).status == 400
    allmaps = await (await client.get("/api/trails/heat")).json()
    assert allmaps["trails"] == 2
    await client.close()


def test_map_is_inferred_from_where_the_robot_drove():
    from dustboard.features.trails import infer_map_id

    square = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]  # noqa: E731
    geos = {"A": {"rooms": [{"poly": square(0, 0, 5, 5)}]}, "B": {"rooms": [{"poly": square(10, 10, 15, 15)}]}}
    on_a = [[1 + i * 0.1, 1 + i * 0.05] for i in range(40)]
    assert infer_map_id(on_a, geos) == "A"
    assert infer_map_id([[12, 12]] * 40, geos) == "B"
    overlap = {"A": geos["A"], "B": {"rooms": [{"poly": square(0, 0, 5, 5)}]}}
    assert infer_map_id(on_a, overlap) is None                 # two floors with the same coordinates: no guess
    assert infer_map_id([[50, 50]] * 40, geos) is None
    assert infer_map_id(on_a[:3], geos) is None
