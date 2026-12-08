"""The browser helper (static/i18n.js) run under node with a tiny fake document: language detection, plurals,
formats and the redraw after DOMContentLoaded. Skipped when node is not installed."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "dustboard" / "static"
NODE = shutil.which("node")

HARNESS = r"""
const fs = require("fs");
const tables = {en: {_name: "English", "x.plural_one": "{n} run", "x.plural_other": "{n} runs", "x.hi": "Hello {name}", "lang.auto": "Auto ({name})"},
                nl: {_name: "Nederlands", "x.hi": "Hallo {name}"}, "pt-BR": {_name: "Português (Brasil)", "x.hi": "Olá {name}"}};
function run(nav, stored) {
  const listeners = {}, store = stored ? {dustboardLang: stored} : {};
  const sandbox = {
    navigator: nav, localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: k => { delete store[k]; } },
    document: { documentElement: {}, body: {dataset: {}}, addEventListener: (n, f) => { listeners[n] = f; }, querySelectorAll: () => [] },
    window: {}, Intl, console,
  };
  const src = fs.readFileSync(process.argv[2], "utf8").replace("/*TABLES*/{}", JSON.stringify(tables));
  new Function(...Object.keys(sandbox), src)(...Object.values(sandbox));
  return { I: sandbox.window.I18n, listeners, store, doc: sandbox.document };
}
const out = {};
out.nl = run({ languages: ["nl-BE", "en"], language: "nl-BE" }).I.lang;
out.ptbr = run({ languages: ["pt-BR"], language: "pt-BR" }).I.lang;
out.ptpt = run({ languages: ["pt-PT"], language: "pt-PT" }).I.lang;            // no pt table: English
out.de = run({ languages: ["de-DE"], language: "de-DE" }).I.lang;
const a = run({ languages: ["en-GB"], language: "en-GB" }, "en");
out.gbTime = a.I.time(new Date(2023, 0, 1, 14, 30));                             // explicit English on an en-GB browser: 24 h
const b = run({ languages: ["de-DE"], language: "de-DE" });
out.deTime = b.I.time(new Date(2023, 0, 1, 14, 30));                             // automatic with no German table: still the browser's formats
out.usTime = run({ languages: ["en-US"], language: "en-US" }, "en").I.time(new Date(2023, 0, 1, 14, 30));
const nlbe = run({ languages: ["nl-BE"], language: "nl-BE" }, "en");
out.enOnNlBe = [nlbe.I.time(new Date(2023, 0, 1, 14, 30)), nlbe.I.weekday(1), nlbe.I.date(new Date(2023, 0, 5))];   // words English, hours 24 h
out.deWeekday = b.I.weekday(1);                                                  // never a German day name in an English interface
const c = run({ languages: ["nl"], language: "nl" });
out.plural = [1, 2].map(n => c.I.t("x.plural", { n }));
out.hi = c.I.t("x.hi", { name: "<b>" }) + "|" + c.I.tHtml("x.hi", { name: "<b>" });
let redraws = 0; c.I.onChange(() => { redraws++; }); c.listeners.DOMContentLoaded(); out.redraws = redraws;
out.stored = (c.I.set("pt-BR"), c.store.dustboardLang) + "|" + c.I.lang;
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_helper_detects_formats_and_redraws(tmp_path):
    script = tmp_path / "h.js"
    script.write_text(HARNESS, encoding="utf-8")
    r = subprocess.run([NODE, str(script), str(STATIC / "i18n.js")], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["nl"] == "nl" and out["ptbr"] == "pt-BR" and out["ptpt"] == "en" and out["de"] == "en"
    assert out["gbTime"] == "14:30" and out["deTime"] == "14:30" and out["usTime"].startswith("02:30")
    assert out["enOnNlBe"][0] == "14:30" and out["enOnNlBe"][1] == "Mon" and out["enOnNlBe"][2].startswith("Jan")
    assert out["deWeekday"] == "Mon"
    assert out["plural"] == ["1 run", "2 runs"]
    assert out["hi"] == "Hallo <b>|Hallo &lt;b&gt;"
    assert out["redraws"] == 1                       # the page's own redraw runs once after the first apply()
    assert out["stored"] == "pt-BR|pt-BR"


SETUP_HARNESS = r"""
const fs = require("fs");
const dir = process.argv[2];
const tables = {};
for (const f of fs.readdirSync(dir + "/i18n")) if (f.endsWith(".json")) tables[f.slice(0, -5)] = JSON.parse(fs.readFileSync(dir + "/i18n/" + f, "utf8"));
const U = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.iterator ? function* () {} : k === Symbol.toPrimitive ? () => "" : U()), apply: () => U(), construct: () => U(), set: () => true });
const doc = { documentElement: {}, body: { dataset: {} }, addEventListener() {}, querySelectorAll: () => [], querySelector: () => U(), getElementById: () => U() };
const g = { navigator: { languages: ["nl-BE"], language: "nl-BE" }, localStorage: { getItem: () => null, setItem() {}, removeItem() {} }, document: doc, window: {}, Intl, Option: class {},
            prompt: () => "", DustField: class {}, matchMedia: () => ({ matches: false }), location: {}, console };
const lib = fs.readFileSync(dir + "/i18n.js", "utf8").replace("/*TABLES*/{}", JSON.stringify(tables));
new Function(...Object.keys(g), lib)(...Object.values(g));
g.I18n = g.window.I18n;
const html = fs.readFileSync(dir + "/setup.html", "utf8");
const code = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(c => c.includes("async function post"));
g.fetch = async () => ({ ok: false, status: 400, json: async () => ({ error: "That code is too short. Use at least 8 characters.", code: "code_too_short", args: { min: 8 } }) });
const post = new Function(...Object.keys(g), code + "; return post;")(...Object.values(g));
post("finish", {}).then(() => console.log("no error"), e => console.log(JSON.stringify({ key: e.key, params: e.params, message: e.message })));
"""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_setup_page_turns_a_coded_server_error_into_a_translated_message_with_its_arguments(tmp_path):
    script = tmp_path / "s.js"
    script.write_text(SETUP_HARNESS, encoding="utf-8")
    r = subprocess.run([NODE, str(script), str(STATIC)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["key"] == "err.code_too_short" and out["params"] == {"min": 8}
    assert "8" in out["message"] and "{min}" not in out["message"]
    assert out["message"] != "That code is too short. Use at least 8 characters."          # Dutch, not the server's English
