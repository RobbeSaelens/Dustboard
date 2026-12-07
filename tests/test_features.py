"""The feature registry and the rule that feature secrets never reach the browser."""

import types

from aiohttp import web

from dustboard import server
from tests.test_server import make_client


def fake_feature():
    f = types.ModuleType("fake")
    f.PUBLIC = ("/hook/",)

    async def hook(request):
        return web.json_response({"hook": request.match_info["name"]})

    async def private(request):
        return web.json_response({"private": True})

    f.routes = lambda ctx: [("POST", "/hook/{name}", hook), ("GET", "/api/fake", private)]
    f.robot_seen = []
    f.on_robot = lambda ctx, sn: f.robot_seen.append(sn)
    return f


async def test_feature_routes_and_public_prefix(configured, monkeypatch):
    monkeypatch.setattr(server, "load_features", lambda: [fake_feature()])
    client, _ = await make_client(configured)
    assert (await client.post("/hook/x")).status == 200                      # does its own authentication
    assert (await client.get("/api/fake")).status == 401                     # everything else needs the login
    await client.post("/api/login", json={"code": "correct horse"})
    assert (await client.get("/api/fake")).status == 200
    await client.close()


async def test_features_js_needs_login_and_joins_files(configured):
    client, _ = await make_client(configured)
    assert (await client.get("/features.js", allow_redirects=False)).status == 302
    await client.post("/api/login", json={"code": "correct horse"})
    r = await client.get("/features.js")
    assert r.status == 200 and "javascript" in r.headers["Content-Type"]
    await client.close()


async def test_feature_secrets_never_reach_the_browser(configured):
    secrets_ = ["SECRET-HOOK-TOKEN", "SECRET-BOT-TOKEN", "https://discord.example/SECRET-URL", "SECRET-BROKER-PASSWORD", "SECRET-VAPID-KEY"]
    configured.feature("hooks")["token"] = secrets_[0]
    configured.feature("notify")["telegram"] = {"token": secrets_[1], "chat_id": "1"}
    configured.feature("notify")["discord_url"] = secrets_[2]
    configured.feature("mqtt")["password"] = secrets_[3]
    configured.feature("push")["vapid_private"] = secrets_[4]
    configured.save()
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    for path in ("/api/config", "/api/about"):
        body = await (await client.get(path)).text()
        for secret in secrets_:
            assert secret not in body, f"{secret} leaked through {path}"
        assert "features" not in body or path == "/api/about"
    await client.close()


def test_features_survive_a_save_and_reload(configured):
    from dustboard.config import load_config

    configured.feature("presets", {"items": []})["items"].append({"name": "Kitchen"})
    configured.save()
    assert load_config().feature("presets")["items"] == [{"name": "Kitchen"}]
