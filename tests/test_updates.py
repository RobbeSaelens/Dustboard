import asyncio
import json

import pytest

from dustboard import REPO, __version__
from dustboard.features import updates as up
from tests.test_server import make_client


def test_versions_compare_numerically():
    assert up.parse_version("v1.2.3") == (1, 2, 3) and up.parse_version("0.10.0") == (0, 10, 0)
    for bad in ("1.2", "1.2.3-beta", "latest", "", "v1.2.3.4", "1.2.x"):
        assert up.parse_version(bad) is None
    assert up.is_newer("0.10.0", "0.9.0") and up.is_newer("v1.0.0", "0.99.99")      # not a string comparison
    assert not up.is_newer("0.3.0", "0.3.0") and not up.is_newer("0.2.9", "0.3.0") and not up.is_newer("garbage", "0.3.0")


def test_only_real_releases_of_this_repository_count():
    good = {"tag_name": "v0.5.0", "html_url": f"https://github.com/{REPO}/releases/tag/v0.5.0", "published_at": "2026-12-09T10:00:00Z"}
    assert up.release_from(good) == {"version": "0.5.0", "url": good["html_url"], "published": "2026-12-09"}
    for bad in ({**good, "draft": True}, {**good, "prerelease": True}, {**good, "tag_name": "nightly"},
                {**good, "html_url": "https://evil.example/releases/tag/v0.5.0"},
                {**good, "html_url": f"https://github.com/someone-else/{REPO.split('/')[1]}/releases/tag/v0.5.0"}, [], None):
        assert up.release_from(bad) is None


def test_the_command_fits_the_install():
    assert up.update_command("docker") == "docker compose pull && docker compose up -d"
    assert up.update_command("pipx") == "pipx upgrade dustboard"
    assert up.update_command("source").startswith("git pull") and up.update_command("pip") == "pip install --upgrade dustboard"
    assert up.update_command("unknown") == "pip install --upgrade dustboard"
    assert up.install_method() in {"docker", "pipx", "source", "pip"}


def test_install_method_detection(monkeypatch, tmp_path):
    monkeypatch.setenv("DUSTBOARD_HOME", "/data")
    assert up.install_method() == "docker"
    monkeypatch.delenv("DUSTBOARD_HOME")
    monkeypatch.setattr(up.sys, "prefix", "/Users/x/.local/pipx/venvs/dustboard")
    assert up.install_method() == "pipx"


class FakeResponse:
    def __init__(self, status, body):
        self.status, self._body = status, body
        self.content = self

    async def read(self, n):
        return self._body[:n]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class FakeSession:
    def __init__(self, status=200, data=None, raw=None):
        self.calls, self.status = [], status
        self.raw = raw if raw is not None else json.dumps(data or {}).encode()

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers))
        return FakeResponse(self.status, self.raw)

    async def close(self):
        pass


async def test_fetch_latest_variants():
    release = {"tag_name": "v9.0.0", "html_url": f"https://github.com/{REPO}/releases/tag/v9.0.0"}
    s = FakeSession(data=release)
    assert (await up.fetch_latest(s))["version"] == "9.0.0"
    assert s.calls[0][0] == f"https://api.github.com/repos/{REPO}/releases/latest"
    assert s.calls[0][1]["User-Agent"] == "dustboard-update-check" and "Authorization" not in s.calls[0][1]
    assert await up.fetch_latest(FakeSession(status=404)) is None                      # no release published yet: not an error
    with pytest.raises(RuntimeError):
        await up.fetch_latest(FakeSession(status=500))
    with pytest.raises(RuntimeError):
        await up.fetch_latest(FakeSession(raw=b"x" * (up.MAX_BODY + 10)))


async def test_routes_notice_throttle_and_switch(configured):
    client, ctx = await make_client(configured)
    release = {"tag_name": "v99.0.0", "html_url": f"https://github.com/{REPO}/releases/tag/v99.0.0", "published_at": "2030-01-01T00:00:00Z"}
    session = FakeSession(data=release)
    ctx.http = session
    assert (await client.get("/api/update")).status == 401
    await client.post("/api/login", json={"code": "correct horse"})
    first = await (await client.get("/api/update")).json()
    assert first["enabled"] is False and session.calls == []                              # opt-in: nothing is sent until the user agrees
    await client.put("/api/update/settings", json={"enabled": True})
    u = await (await client.get("/api/update")).json()
    assert u["available"] and u["latest"] == "99.0.0" and u["current"] == __version__ and u["command"] and u["method"]
    await client.get("/api/update")
    await client.post("/api/update/check")
    assert len(session.calls) == 1                                                       # cached, and a manual check inside a minute is ignored
    off = await (await client.put("/api/update/settings", json={"enabled": False})).json()
    assert off["enabled"] is False and off["available"] is False
    assert (await client.put("/api/update/settings", json={"enabled": "yes"})).status == 400
    ctx.http = FakeSession(data=release)
    await client.post("/api/update/check")
    assert ctx.http.calls == []                                                          # switched off: GitHub is not contacted at all
    await client.close()


async def test_restart_button_only_after_an_update_was_installed(configured, monkeypatch):
    client, ctx = await make_client(configured)
    stops = []
    monkeypatch.setattr(up, "stop_server", lambda: stops.append(1))
    monkeypatch.setattr(up, "installed_version", lambda: __version__)
    await client.post("/api/login", json={"code": "correct horse"})
    u = await (await client.get("/api/update")).json()
    assert u["restart_pending"] is False and u["installed"] == __version__
    assert (await client.post("/api/update/restart")).status == 409 and not ctx.restart     # nothing new on disk: nothing to restart for
    monkeypatch.setattr(up, "installed_version", lambda: "99.0.0")                          # `pipx upgrade` replaced the files
    u = await (await client.get("/api/update")).json()
    assert u["restart_pending"] is True and u["installed"] == "99.0.0" and u["current"] == __version__
    assert (await client.post("/api/update/restart", headers={"Origin": "https://evil.example"})).status == 403
    r = await client.post("/api/update/restart")
    assert r.status == 200 and (await r.json())["restarting"] is True and ctx.restart is True
    await asyncio.sleep(0.7)
    assert stops == [1]                                                                     # shutdown asked after the answer went out
    await client.close()


def test_installed_version_is_the_files_on_disk_not_the_running_code(monkeypatch):
    monkeypatch.setattr(up, "installed_version", lambda: None)
    assert up.restart_pending() is False                                                    # unknown install: never nag
    monkeypatch.setattr(up, "installed_version", lambda: "0.0.1")
    assert up.restart_pending() is False                                                    # older files are not an update


async def test_a_failed_check_is_reported_without_breaking_anything(configured):
    class Broken:
        def get(self, *a, **k):
            raise OSError("no network")

        async def close(self):
            pass

    client, ctx = await make_client(configured)
    ctx.http = Broken()
    await client.post("/api/login", json={"code": "correct horse"})
    await client.put("/api/update/settings", json={"enabled": True})
    u = await (await client.get("/api/update")).json()
    assert u["available"] is False and "Could not reach GitHub" in u["error"]
    await client.close()


def test_update_check_is_off_until_the_user_turns_it_on():
    assert up.DEFAULTS["enabled"] is False
