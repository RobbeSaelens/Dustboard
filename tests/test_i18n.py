"""Interface translations: every language has the same keys as English, every key the code uses exists, and no
English text is left behind in the converted pages and scripts."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

from tests.test_server import make_client

STATIC = Path(__file__).resolve().parent.parent / "dustboard" / "static"
TABLES = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted((STATIC / "i18n").glob("*.json"))}
PAGES = ["index.html", "login.html", "setup.html"]
SCRIPTS = sorted((STATIC / "features").glob("*.js"))
DYNAMIC = ("ev.", "phase.", "err.", "f.notify.kind.", "lang.", "page.title.", "help.tip_")   # looked up with a key built at run time
PLURAL = re.compile(r"_(zero|one|two|few|many|other)$")
HOLES = re.compile(r"\{(\w+)\}")
KEEP = {"Dustboard", "ntfy", "iRobot", "MQTT", "Home Assistant", "Webhook", "Docker", "pipx", "pip"}   # names, not sentences


def stem(key):
    return PLURAL.sub("", key)


def holes(text):
    return sorted(set(HOLES.findall(text)))


def test_english_exists_and_every_language_has_a_name():
    assert "en" in TABLES and "nl" in TABLES
    for code, table in TABLES.items():
        assert table.get("_name"), f"{code}.json needs a _name (the language in its own words)"
        assert all(isinstance(v, str) for v in table.values()), f"{code}.json: values must be strings"


def test_every_english_key_exists_in_every_language_with_the_same_placeholders():
    en = TABLES["en"]
    for code, table in TABLES.items():
        if code == "en":
            continue
        missing = sorted(set(en) - set(table))
        extra = sorted(set(table) - set(en))
        assert not missing, f"{code}.json lacks keys: {missing[:10]}"
        assert not extra, f"{code}.json has keys English does not: {extra[:10]}"
        for key, text in en.items():
            assert holes(text) == holes(table[key]), f"{code}.json {key}: placeholders differ from English"
            assert (table[key].strip() != "") == (text.strip() != ""), f"{code}.json {key}: empty in one language only"


def test_plural_forms_come_in_pairs():
    for code, table in TABLES.items():
        for key in table:
            if key.endswith("_one"):
                assert stem(key) + "_other" in table, f"{code}.json {key} has no _other form"


class Scan(HTMLParser):
    """Visible text and attributes of an HTML page, and whether each carries a data-i18n key."""

    TEXT_SKIP = {"script", "style", "svg", "code", "pre", "kbd", "textarea", "title"}   # <title> is set from page.title.<data-page>
    ATTRS = ("title", "aria-label", "placeholder", "alt")

    def __init__(self):
        super().__init__()
        self.stack, self.problems, self.keys = [], [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for k, v in a.items():
            if k.startswith("data-i18n") and v and k != "data-i18n-picker":
                self.keys.add(v)
        for name in self.ATTRS:
            v = a.get(name)
            example = name == "placeholder" and re.fullmatch(r"[\w.-]+", v or "")      # a sample value like ABCD-2345, not a sentence
            if v and re.search(r"[A-Za-z]{2}", v) and v not in KEEP and not example and f"data-i18n-{name}" not in a:
                self.problems.append(f'<{tag} {name}="{v}"> has no data-i18n-{name}')
        if tag not in ("meta", "link", "br", "img", "input", "hr", "source"):
            self.stack.append((tag, "data-i18n" in a or "data-i18n-html" in a))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        text = data.strip()
        if not text or not re.search(r"[A-Za-z]{2}", text) or text in KEEP:
            return
        if any(t in self.TEXT_SKIP for t, _ in self.stack):
            return
        if not any(flag for _, flag in self.stack):
            self.problems.append(f"text without data-i18n: {text[:60]!r}")


def scan_html(name):
    s = Scan()
    s.feed((STATIC / name).read_text(encoding="utf-8"))
    return s


def test_no_raw_text_left_in_the_pages():
    for name in PAGES:
        s = scan_html(name)
        assert not s.problems, f"{name}: " + "; ".join(s.problems[:8])


def test_page_titles_are_translated():
    for page in ("login", "setup"):
        assert f'data-page="{page}"' in (STATIC / f"{page}.html").read_text(encoding="utf-8")
        assert all(f"page.title.{page}" in table for table in TABLES.values())


def test_pages_load_the_translations_before_anything_else():
    for name in PAGES:
        html = re.sub(r"<script>\s*/\* Safety net.*?</script>", "", (STATIC / name).read_text(encoding="utf-8"), flags=re.S)
        assert html.index('src="/i18n.js"') < html.index("<script>"), f"{name}: load /i18n.js first"


def script_texts():
    """The JavaScript of every page and feature: (label, text)."""
    out = []
    for name in PAGES:
        html = (STATIC / name).read_text(encoding="utf-8")
        out += [(name, m) for m in re.findall(r"<script>(.*?)</script>", html, re.S)]
    out += [(f.name, f.read_text(encoding="utf-8")) for f in SCRIPTS]
    return out


KEY = r"""["']([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)["']"""


def used_keys():
    keys = set()
    for name in PAGES:
        keys |= scan_html(name).keys
    for _, text in script_texts():
        keys |= set(re.findall(r"\b(?:t|tHtml|en|has)\(\s*" + KEY, text))
        keys |= set(re.findall(r"data-i18n[a-z-]*=\\?[\"']([a-z][a-z0-9_.]+)", text))
        keys |= set(re.findall(r"\b(?:addTab|addPage|addSettingsSection|addNav)\(\s*(?:[\"'][\w-]+[\"']\s*,\s*)?" + KEY, text))
    return {k for k in keys if not k.endswith(("_", "."))}      # "help.tip_" + n is a key built at run time


def test_every_key_the_code_uses_exists_in_english():
    en = {stem(k) for k in TABLES["en"]} | set(TABLES["en"])
    unknown = sorted(k for k in used_keys() if k not in en)
    assert not unknown, f"keys used in the code but missing from en.json: {unknown[:15]}"


def test_no_orphan_keys():
    used = {stem(k) for k in used_keys()}
    text = "\n".join(t for _, t in script_texts()) + "".join((STATIC / n).read_text(encoding="utf-8") for n in PAGES)
    orphans = []
    for key in TABLES["en"]:
        k = stem(key)
        if key == "_name" or k.startswith(DYNAMIC) or k in used or f'"{k}"' in text or f"'{k}'" in text or f"`{k}`" in text:
            continue
        orphans.append(k)
    assert not orphans, f"en.json keys nothing uses: {sorted(set(orphans))[:15]}"


# Calls and assignments that put text in front of the user: their literal arguments must come from t().
SINKS = [
    r"\btoast\(\s*[\"'`]", r"\bconfirm\(\s*[\"'`]", r"\bprompt\(\s*[\"'`]", r"\bsay\(\s*[\"'\w]+\s*,\s*[\"'`][A-Za-z]",
    r"\.textContent\s*=\s*[\"'`](?!curl )[A-Za-z]{2}", r"\.placeholder\s*=\s*[\"'`][A-Za-z]", r"\.title\s*=\s*[\"'`][A-Za-z]",
    r"\bnew Notification\(\s*[\"'`](?!Dustboard\")", r"\bnew Error\(\s*[\"'`][A-Z]", r"\bmsg\.textContent\s*=\s*[\"'`]",
    r"\{\s*text:\s*[\"'`][A-Z](?![^}]*data-i18n)", r"\btext:\s*[\"'`][A-Z][a-z]+ (?![^}]*data-i18n)",
    r"<(?:b|span|p|small|button|li|h[1-6]|label|a|div|em|strong|td|th|option|summary)\b(?![^>]*data-i18n)[^>]*>[A-Z][a-z]+[ <.,]",
]

def test_no_english_literals_in_ui_sinks():
    hits = []
    for label, text in script_texts():
        for line_no, line in enumerate(text.splitlines(), 1):
            code = line.split("//")[0] if "http" not in line else line
            for pat in SINKS:
                m = re.search(pat, code)
                if m:
                    hits.append(f"{label}:{line_no}: {line.strip()[:100]}")
                    break
    assert not hits, "English left in the code:\n" + "\n".join(hits[:25])


async def test_i18n_js_is_public_and_carries_every_table(configured):
    client, _ = await make_client(configured)
    r = await client.get("/i18n.js")                                   # the login page needs it before anyone is signed in
    assert r.status == 200 and r.content_type == "application/javascript"
    body = await r.text()
    assert "/*TABLES*/" not in body and "Nederlands" in body and '"_name"' in body
    await client.close()


async def test_i18n_js_is_served_during_setup():
    client, _ = await make_client()
    assert (await client.get("/i18n.js")).status == 200
    await client.close()


def test_counts_that_show_one_have_a_singular():
    for table in TABLES.values():
        assert "f.insights.runs_one" in table and "f.insights.runs_other" in table


def test_no_unescaped_translations_in_markup():
    """A translation put into innerHTML or an attribute must go through esc(): a text with a quote or "<" must not break the markup."""
    bad = []
    for label, text in script_texts():
        for m in re.finditer(r"\$\{(?:window\.)?(?:I18n\.)?t\(", text):
            bad.append(f"{label}: ...{text[max(0, m.start() - 30):m.end() + 25]!r}")
    assert not bad, "wrap these in esc(): " + "; ".join(bad[:6])


def test_forms_never_submit_natively():
    """If the scripts fail, a form must not send its fields (the access code!) in the address bar."""
    for name in ("login.html", "setup.html"):
        html = (STATIC / name).read_text(encoding="utf-8")
        assert all('method="post"' in tag for tag in re.findall(r"<form\b[^>]*>", html)), f"{name}: every form needs method=post"
        assert html.index('addEventListener("submit", e => e.preventDefault(), true)') < html.index('src="/i18n.js"'), f"{name}: guard first"
