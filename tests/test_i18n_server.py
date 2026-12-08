"""The server stays English but tags events and errors with stable keys/codes for the browser to translate."""

import json

import pytest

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


def test_vendor_title_without_an_explanation_keeps_the_title():
    from dustboard.app import error_help

    for lang in ("en", "nl"):
        h = error_help(286, None, lang)                      # iRobot has a title for 286 but no explanation
        assert h["kind"] == "vendor_tips" and h["tips"] == [0, 1, 2, 3] and not h["title"].startswith("Error")
    assert error_help(286, None, "nl")["title"] != error_help(286, None, "en")["title"]
    unknown = error_help(999999, None)
    assert unknown["kind"] == "generic" and unknown["title"] == "Error 999999"


def test_finished_event_key_matches_what_is_known():
    from dustboard.app import finished_event

    assert finished_event(12.3, 42) == ("Cleaning finished: 12.3 m², 42 min", "cleaning_finished_area_min", {"area": 12.3, "min": 42})
    assert finished_event(12.3, None) == ("Cleaning finished: 12.3 m²", "cleaning_finished_area", {"area": 12.3})
    assert finished_event(None, 5) == ("Cleaning finished: 5 min", "cleaning_finished_min", {"min": 5})
    assert finished_event(None, 0) == ("Cleaning finished", "cleaning_finished", None)
    import json
    from pathlib import Path

    table = json.loads((Path(__file__).resolve().parent.parent / "dustboard/static/i18n/en.json").read_text(encoding="utf-8"))
    for key in ("cleaning_finished", "cleaning_finished_area", "cleaning_finished_min", "cleaning_finished_area_min", "robot_error_unknown"):
        assert "ev." + key in table                          # every key the server can send has a text


def test_robot_word_fits_case_and_article():
    from dustboard.app import with_robot

    assert with_robot("@val is verplaatst. Plaats @val op de vloer en start de @val", "nl") == \
        "De robot is verplaatst. Plaats de robot op de vloer en start de robot"
    assert with_robot("Zorg dat de @val klaar is", "nl") == "Zorg dat de robot klaar is"          # no "de de robot"
    assert with_robot("Move\xa0@val\xa0to a flat spot. @val was moved", "en") == "Move the robot to a flat spot. The robot was moved"
    assert with_robot("Assurez-vous que @val est prêt", "fr") == "Assurez-vous que Roomba est prêt"


def test_language_tables_survive_a_bad_file(tmp_path, caplog):
    from dustboard.server import load_i18n_tables

    (tmp_path / "en.json").write_text('{"_name": "English", "a": "A"}', encoding="utf-8")
    (tmp_path / "nl.json").write_bytes(b'\xef\xbb\xbf{"_name": "Nederlands", "a": "B"}')      # an editor's BOM is fine
    (tmp_path / "de.json").write_text('{"_name": "Deutsch", ', encoding="utf-8")                # malformed: skipped, logged
    (tmp_path / "fr.json").write_text('["not", "a", "table"]', encoding="utf-8")                # not a table: skipped
    tables = load_i18n_tables(tmp_path)
    assert sorted(tables) == ["en", "nl"] and tables["nl"]["a"] == "B"
    assert "de.json" in caplog.text and "fr.json" in caplog.text


def test_a_broken_or_missing_english_table_stops_startup_clearly(tmp_path):
    from dustboard.server import load_i18n_tables

    with pytest.raises(RuntimeError, match="en.json is missing"):
        load_i18n_tables(tmp_path)
    (tmp_path / "en.json").write_text("{oops", encoding="utf-8")
    with pytest.raises(RuntimeError, match="fallback of every language"):
        load_i18n_tables(tmp_path)
