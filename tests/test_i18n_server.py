"""The server stays English but tags events and errors with stable keys/codes for the browser to translate."""

import json

from dustboard.app import Dustboard
from dustboard.features import docs
from tests.test_server import make_client


class Bare:
    """Just enough of App for event(): its own method, none of the robot."""

    def __init__(self):
        from collections import deque

        self.events, self.pushed, self.emitted, self.notified = deque(maxlen=50), [], [], []
        self.cfg = {}

    def _gate_allows(self, ev):
        return True

    def _notify(self, text, level):
        self.notified.append(text)

    def _push(self, msg):
        self.pushed.append(msg)

    def emit(self, kind, data=None):
        self.emitted.append((kind, data))

    event = Dustboard.event


def test_event_carries_key_and_args_next_to_english_text():
    app = Bare()
    app.event("warn", "Battery low (14%)", kind="battery", key="battery_low", args={"pct": 14})
    ev = app.events[0]
    assert ev["text"] == "Battery low (14%)" and ev["key"] == "battery_low" and ev["args"] == {"pct": 14}
    assert json.loads(json.dumps(app.pushed[0]))["event"]["key"] == "battery_low"
    assert app.notified == ["Battery low (14%)"]                    # notifications stay English


def test_event_without_key_is_unchanged():
    app = Bare()
    app.event("info", "Plain")
    assert "key" not in app.events[0] and "args" not in app.events[0]


async def test_errors_carry_a_code_without_changing_status_or_message(configured):
    client, _ = await make_client(configured)
    r = await client.get("/api/state")
    assert r.status == 401 and await r.json() == {"error": "Sign in required", "code": "sign_in_required"}
    r = await client.post("/api/login", json={"code": "nope nope"})
    assert r.status == 401 and await r.json() == {"error": "That code is not right.", "code": "login_bad_code"}
    r = await client.post("/api/login", data="x", headers={"Content-Type": "text/plain"})
    assert (await r.json())["code"] == "expected_json"
    for _ in range(5):
        await client.post("/api/login", json={"code": "nope nope"})
    r = await client.post("/api/login", json={"code": "nope nope"})
    assert r.status == 429 and (await r.json())["code"] == "rate_limited"
    await client.close()


async def test_cross_site_and_not_set_up_codes(configured):
    client, _ = await make_client(configured)
    r = await client.post("/api/login", json={}, headers={"Origin": "https://evil.example"})
    assert r.status == 403 and (await r.json())["code"] == "cross_site"
    await client.close()


async def test_not_set_up_code():
    client, _ = await make_client()
    r = await client.get("/api/state")
    assert r.status == 503 and await r.json() == {"error": "Dustboard is not set up yet", "code": "not_set_up"}
    await client.close()


async def test_access_code_errors_carry_args(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    r = await client.post("/api/access", json={"current": "correct horse", "new": "abc"})
    body = await r.json()
    assert r.status == 400 and body["code"] == "code_too_short" and body["args"]["min"] > 3 and str(body["args"]["min"]) in body["error"]
    r = await client.post("/api/access", json={"current": "wrong wrong", "new": "x"})
    assert r.status == 401 and (await r.json())["code"] == "current_code_wrong"
    await client.close()


def test_docs_language_falls_back_to_english(tmp_path, monkeypatch):
    monkeypatch.setattr(docs, "DOCS", tmp_path)
    (tmp_path / "manual.md").write_text("# En\n", encoding="utf-8")
    (tmp_path / "manual.nl.md").write_text("# Nl\n", encoding="utf-8")
    assert docs.localized("manual.md", "nl") == "manual.nl.md" and docs.localized("manual.md", "NL") == "manual.nl.md"
    for lang in (None, "", "en", "fr", "../x", "nl/../..", "n1", "abcdefghi", "é"):
        assert docs.localized("manual.md", lang) == "manual.md"
    assert docs.localized("CHANGELOG.md", "nl") == "CHANGELOG.md"


async def test_docs_endpoint_accepts_lang(configured):
    client, _ = await make_client(configured)
    await client.post("/api/login", json={"code": "correct horse"})
    plain = await (await client.get("/api/docs/manual")).json()
    assert await (await client.get("/api/docs/manual?lang=xx")).json() == plain
    assert (await client.get("/api/docs/changelog?lang=../../etc")).status == 200
    await client.close()


def test_docs_language_accepts_region_codes(tmp_path, monkeypatch):
    monkeypatch.setattr(docs, "DOCS", tmp_path)
    for name in ("manual.md", "manual.pt-BR.md", "manual.de.md"):
        (tmp_path / name).write_text("# x\n", encoding="utf-8")
    assert docs.localized("manual.md", "pt-br") == "manual.pt-BR.md" and docs.localized("manual.md", "pt-BR") == "manual.pt-BR.md"
    assert docs.localized("manual.md", "de-AT") == "manual.de.md"                       # region falls back to the language
    assert docs.localized("manual.md", "pt") == "manual.md"                             # no plain pt file
    for bad in ("pt-BR/../x", "pt-", "-BR", "pt_BR/", "pt-BRASILIAAAA"):
        assert docs.localized("manual.md", bad) == "manual.md"


def test_error_help_is_structured_for_the_browser_and_speaks_dutch_on_request():
    from dustboard.app import GENERIC_TIPS, error_help

    stuck = error_help(None, "stuck")
    assert stuck["kind"] == "stuck" and [GENERIC_TIPS[i] for i in stuck["tips"]] == stuck["steps"]
    unknown = error_help(999999, None)
    assert unknown["kind"] == "generic" and unknown["tips"] == list(range(len(GENERIC_TIPS)))
    en, nl = error_help(16, None), error_help(16, None, "nl-BE")
    assert en["kind"] == nl["kind"] == "vendor" and en["code"] == 16
    assert en["title"] != nl["title"] and nl["title"].startswith("De robot") and "@val" not in str(nl)


async def test_error_help_endpoint(configured):
    client, _ = await make_client(configured)
    assert (await client.get("/api/error-help?code=16&lang=nl")).status == 401
    await client.post("/api/login", json={"code": "correct horse"})
    nl = await (await client.get("/api/error-help?code=16&lang=nl")).json()
    assert nl["title"].startswith("De robot") and nl["steps"]
    assert (await client.get("/api/error-help?code=x")).status == 400
    assert (await client.get("/api/error-help?code=16&lang=../x")).status == 200        # a bad tag just means English
    await client.close()
