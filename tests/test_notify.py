from datetime import datetime

import pytest

from dustboard.features import notify as n
from tests.test_server import make_client

S = {"events": dict(n.DEFAULTS["events"]), "quiet": {"enabled": True, "start": "22:00", "end": "07:00", "urgent_ok": True}}


def at(h, m=0):
    return datetime(2026, 1, 5, h, m)


def test_quiet_hours_cross_midnight():
    q = S["quiet"]
    assert n.in_quiet(q, at(23)) and n.in_quiet(q, at(3)) and not n.in_quiet(q, at(12)) and not n.in_quiet(q, at(7))
    assert not n.in_quiet({**q, "enabled": False}, at(23))
    assert n.in_quiet({**q, "start": "09:00", "end": "17:00"}, at(10)) and not n.in_quiet({**q, "start": "09:00", "end": "17:00"}, at(18))
    assert not n.in_quiet({**q, "start": "08:00", "end": "08:00"}, at(8))


def test_which_events_notify():
    done, stuck, started = ({"kind": k} for k in ("done", "stuck", "started"))
    assert n.allowed(S, done, at(12)) and not n.allowed(S, started, at(12))             # "started" is off by default
    assert not n.allowed(S, done, at(23))                                               # quiet
    assert n.allowed(S, stuck, at(23))                                                  # urgent ones get through
    assert not n.allowed({**S, "quiet": {**S["quiet"], "urgent_ok": False}}, stuck, at(23))
    assert n.allowed(S, {"kind": "test"}, at(23))                                       # the test button always works
    assert not n.allowed(S, {"kind": "mystery"}, at(12))


@pytest.mark.parametrize("bad", [
    {"events": {"nope": True}}, {"events": {"done": "yes"}}, {"quiet": {"enabled": True, "start": "25:00", "end": "07:00", "urgent_ok": True}},
    {"quiet": {"enabled": "x", "start": "22:00", "end": "07:00", "urgent_ok": True}}, {"telegram": {"token": "abc", "chat_id": "1"}},
    {"telegram": {"token": "", "chat_id": "not an id"}}, {"discord_url": "http://evil.example/hook"},
    {"discord_url": "https://discord.com.evil.example/api/webhooks/1/x"}, {"discord_url": "https://169.254.169.254/"}])
def test_bad_settings_are_refused(bad):
    with pytest.raises(ValueError):
        n.validate(bad)


def test_good_settings():
    ok = n.validate({"telegram": {"token": "123456789:" + "A" * 35, "chat_id": "-100123"}, "discord_url": "https://discord.com/api/webhooks/123/abc_DEF-9"})
    assert ok["telegram"]["chat_id"] == "-100123" and ok["discord_url"].startswith("https://discord.com/api/webhooks/")


async def test_secrets_stay_write_only(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    token = "123456789:" + "B" * 35
    hook = "https://discord.com/api/webhooks/123/SECRETPART"
    r = await client.put("/api/notify/settings", json={"telegram": {"token": token, "chat_id": "42"}, "discord_url": hook})
    body = await r.text()
    assert r.status == 200 and token not in body and "SECRETPART" not in body
    assert '"configured": true' in body and '"discord": true' in body
    again = await (await client.put("/api/notify/settings", json={"events": {"done": False}})).text()      # leaving them out keeps them
    assert '"configured": true' in again and '"discord": true' in again
    assert token not in await (await client.get("/api/notify/settings")).text()
    for path in ("/api/config", "/api/about"):
        assert token not in await (await client.get(path)).text() and "SECRETPART" not in await (await client.get(path)).text()
    cleared = await (await client.put("/api/notify/settings", json={"telegram": {"clear": True}, "clear_discord": True})).text()
    assert '"configured": false' in cleared and '"discord": false' in cleared
    await client.close()


async def test_discord_posts_never_ping_anyone():
    import aiohttp

    sent = {}

    class Resp:
        status = 204

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class Session:
        def post(self, url, json=None, timeout=None):
            sent.update(json or {})
            return Resp()

    s = {"telegram": {"token": "", "chat_id": ""}, "discord_url": "https://discord.com/api/webhooks/1/x"}
    assert await n.send_extra(Session(), s, "The robot is stuck in @everyone") == []
    assert sent["allowed_mentions"] == {"parse": []} and aiohttp


def test_a_broken_notification_setting_does_not_stop_the_robot(configured):
    from dustboard.app import Dustboard

    sn = Dustboard(configured)
    sn.notify_gate = lambda ev: (_ for _ in ()).throw(ValueError("quiet.start: '7:'"))
    assert sn._gate_allows({"kind": "done"}) is True
    sn.notify_gate = lambda ev: False
    assert sn._gate_allows({"kind": "done"}) is False
