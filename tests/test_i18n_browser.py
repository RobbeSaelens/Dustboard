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
    assert out["plural"] == ["1 run", "2 runs"]
    assert out["hi"] == "Hallo <b>|Hallo &lt;b&gt;"
    assert out["redraws"] == 1                       # the page's own redraw runs once after the first apply()
    assert out["stored"] == "pt-BR|pt-BR"
