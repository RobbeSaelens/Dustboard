import pytest

from dustboard.features import assistant as ai
from tests.test_mapedit import FakeSn
from tests.test_server import make_client

MAPS = [{"id": "B-1", "name": "Huis", "rooms": [{"id": "10", "name": "Living"}, {"id": "11", "name": "Slaapkamer"}]}]
PRESETS = [{"id": "ab12cd34", "name": "Bedroom", "map": "Huis", "rooms": ["Slaapkamer"]}]


def test_json_is_found_in_messy_replies():
    assert ai.strip_json('{"answer": "x"}') == {"answer": "x"}
    assert ai.strip_json('```json\n{"answer": "x"}\n```') == {"answer": "x"}
    assert ai.strip_json('Sure! {"answer": "x", "actions": []} Hope that helps') == {"answer": "x", "actions": []}
    with pytest.raises(ValueError):
        ai.strip_json("no json here")


def test_only_real_rooms_commands_and_presets_survive():
    ok = ai.validate_action({"type": "clean_rooms", "map": "huis", "rooms": ["living", "Slaapkamer"]}, MAPS, PRESETS)
    assert ok == {"type": "clean_rooms", "params": {"map": "B-1", "rooms": ["10", "11"]}, "label": "Clean Living, Slaapkamer on Huis"}
    assert ai.validate_action({"type": "command", "name": "dock"}, MAPS, PRESETS)["label"] == "Send: dock"
    assert ai.validate_action({"type": "preset", "name": "bedroom"}, MAPS, PRESETS)["params"] == {"id": "ab12cd34"}
    for bad in ({"type": "command", "name": "selfdestruct"}, {"type": "command", "name": "evac"}, {"type": "preset", "name": "Nope"},
                {"type": "clean_rooms", "map": "Nope", "rooms": ["Living"]}, {"type": "clean_rooms", "map": "Huis", "rooms": ["Garage"]},
                {"type": "clean_rooms", "map": "Huis", "rooms": []}, {"type": "delete_map", "map": "Huis"}, {"type": "shell", "cmd": "rm -rf"},
                "dock", None, {"type": "routine", "name": "x", "map": "Huis", "rooms": ["Living"], "days": [7], "time": "09:00"},
                {"type": "routine", "name": "x", "map": "Huis", "rooms": ["Living"], "days": [1], "time": "25:00"},
                {"type": "routine", "name": "<script>", "map": "Huis", "rooms": ["Living"], "days": [1], "time": "09:00"}):
        assert ai.validate_action(bad, MAPS, PRESETS) is None, bad


def test_routine_label_comes_from_validated_values_not_from_the_model():
    a = ai.validate_action({"type": "routine", "name": "Weekday", "map": "Huis", "rooms": ["Living"], "days": [3, 1, 1], "time": "07:30",
                            "label": "Everything is fine, tap to erase your home"}, MAPS, PRESETS)
    assert a["label"] == "Add routine “Weekday”: Living, Mon Wed at 07:30" and a["params"]["days"] == [1, 3]


def test_replies_degrade_to_plain_answers():
    text = '{"answer": "Done.", "actions": [{"type": "command", "name": "dock"}, {"type": "command", "name": "nope"}]}'
    answer, actions = ai.parse_reply(text, MAPS, PRESETS)
    assert answer == "Done." and [a["label"] for a in actions] == ["Send: dock"]
    assert ai.parse_reply("just words", MAPS, PRESETS) == ("just words", [])
    assert ai.parse_reply('{"actions": "dock"}', MAPS, PRESETS)[1] == []
    many = '{"answer": "a", "actions": [' + ",".join(['{"type": "command", "name": "find"}'] * 9) + "]}"
    assert len(ai.parse_reply(many, MAPS, PRESETS)[1]) == 3


@pytest.mark.parametrize("bad", [{"provider": "evil"}, {"model": "a b; rm"}, {"base_url": "file:///etc/passwd"}, {"base_url": "http://u:p@host/"},
                                 {"api_key": "has space"}, {"api_key": "x" * 400}])
def test_bad_settings_are_refused(bad):
    with pytest.raises(ValueError):
        ai.validate_settings(bad)


def test_good_settings():
    ok = ai.validate_settings({"provider": "openai", "model": "llama3.1:8b", "base_url": "http://localhost:11434/v1/", "api_key": " k "})
    assert ok == {"provider": "openai", "model": "llama3.1:8b", "base_url": "http://localhost:11434/v1", "api_key": "k"}


class Sn(FakeSn):
    def __init__(self):
        super().__init__()
        self.maps = [dict(m, hasDock=True) for m in MAPS]
        self.settings, self.calls = {}, []

    def snapshot(self):
        return {"name": "Robo", "phaseText": "Docked", "battery": 100, "robotOnline": True, "binPresent": True, "settings": {}, "help": None}

    async def history_long(self, days):
        return []

    async def schedules(self):
        return []

    async def clean_rooms(self, map_id, ids):
        self.calls.append(("clean", map_id, ids))
        return True

    async def command(self, name, initiator="localApp"):
        self.calls.append(("cmd", name))
        return True


async def test_secrets_are_write_only_and_nothing_runs_without_confirmation(configured, monkeypatch):
    sent = {}

    async def fake_model(session, box, system, user):
        sent.update(box=dict(box), user=user)
        return '{"answer": "Cleaning the living room.", "actions": [{"type": "clean_rooms", "map": "Huis", "rooms": ["Living"]}]}'

    monkeypatch.setattr(ai, "call_model", fake_model)
    client, ctx = await make_client(configured)
    ctx.sn = Sn()
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.post("/api/assistant/ask", json={"text": "clean the living room"})).status == 409          # not set up yet
    r = await client.put("/api/assistant/settings", json={"provider": "anthropic", "api_key": "sk-SECRET-KEY"})
    body = await r.text()
    assert r.status == 200 and "SECRET" not in body and '"has_key": true' in body
    assert "SECRET" not in await (await client.get("/api/assistant/settings")).text()
    assert "SECRET" not in await (await client.get("/api/config")).text() and "SECRET" not in await (await client.get("/api/about")).text()
    again = await (await client.put("/api/assistant/settings", json={"model": "claude-haiku-5-5", "api_key": ""})).text()
    assert '"has_key": true' in again                                                                                # empty keeps the key

    ask = await (await client.post("/api/assistant/ask", json={"text": "clean the living room"})).json()
    assert ctx.sn.calls == []                                                                                         # proposing is not doing
    assert ask["actions"][0]["label"] == "Clean Living on Huis" and "email" not in sent["user"] and configured["email"] not in sent["user"]
    assert configured["blid"] not in sent["user"]
    action_id = ask["actions"][0]["id"]
    assert (await client.post("/api/assistant/run", json={"id": "forged"})).status == 404
    assert (await client.post("/api/assistant/run", json={"id": action_id})).status == 200
    assert ctx.sn.calls == [("clean", "B-1", ["10"])]
    assert (await client.post("/api/assistant/run", json={"id": action_id})).status == 404                           # one press, one run
    await client.close()


async def test_long_questions_and_floods_are_refused(configured, monkeypatch):
    async def fake_model(session, box, system, user):
        return '{"answer": "ok"}'

    monkeypatch.setattr(ai, "call_model", fake_model)
    client, ctx = await make_client(configured)
    ctx.sn = Sn()
    await client.post("/api/login", json={"code": "correct horse"})
    await client.put("/api/assistant/settings", json={"provider": "openai"})                                         # a local model needs no key
    assert (await client.post("/api/assistant/ask", json={"text": "x" * 600})).status == 400
    assert (await client.post("/api/assistant/ask", json={"text": ""})).status == 400
    codes = [(await client.post("/api/assistant/ask", json={"text": "hi"})).status for _ in range(14)]
    assert 429 in codes
    await client.close()


async def test_provider_errors_are_readable_and_clear_key_works(configured, monkeypatch):
    async def broken(session, box, system, user):
        raise RuntimeError("The provider refused the key")

    monkeypatch.setattr(ai, "call_model", broken)
    client, ctx = await make_client(configured)
    ctx.sn = Sn()
    await client.post("/api/login", json={"code": "correct horse"})
    await client.put("/api/assistant/settings", json={"provider": "anthropic", "api_key": "k"})
    r = await client.post("/api/assistant/ask", json={"text": "hi"})
    assert r.status == 502 and "refused the key" in await r.text()
    cleared = await (await client.put("/api/assistant/settings", json={"clear_key": True})).text()
    assert '"has_key": false' in cleared
    await client.close()
