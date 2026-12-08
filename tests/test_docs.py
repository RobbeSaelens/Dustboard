import re
import subprocess
import sys
from pathlib import Path

from dustboard import __version__, mdlite
from dustboard.features import docs
from tests.test_server import make_client


def test_inline_tokens_are_safe():
    t = mdlite.inline("Run `x` and **bold** then [site](https://example.com) and [bad](javascript:alert(1)) end")
    kinds = [(x["t"], x["v"]) for x in t]
    assert ("code", "x") in kinds and ("b", "bold") in kinds and ("a", "site") in kinds
    assert [x for x in t if x["t"] == "a"] == [{"t": "a", "v": "site", "href": "https://example.com"}]
    assert ("text", "bad") in kinds                                               # a javascript: link becomes plain text


def test_blocks():
    b = mdlite.blocks(["Para one", "continues.", "", "- a", "- b", "  more of b", "", "1. one", "2. two", "```", "code line", "```", "tail"])
    assert [x["type"] for x in b] == ["p", "ul", "ol", "code", "p"]
    assert b[1]["items"][1][0]["v"] == "b more of b" and b[3]["text"] == "code line"


def test_manual_structure():
    m = mdlite.parse_manual("# T\n\n## Sec A\nintro\n\n### Topic one\nbody\n\n### Topic two\n- x\n\n## Sec B\n### Only\ntext\n")
    assert m["title"] == "T" and [s["id"] for s in m["sections"]] == ["sec-a", "sec-b"]
    assert m["sections"][0]["intro"][0]["type"] == "p" and [t["id"] for t in m["sections"][0]["topics"]] == ["sec-a--topic-one", "sec-a--topic-two"]
    assert m["sections"][0]["topics"][1]["blocks"][0]["type"] == "ul"


def test_changelog_structure():
    c = mdlite.parse_changelog("# Changelog\n\nintro\n\n## 0.2.0 - 2026-01-02\nSummary text.\n\n### Added\n- one\n- two\n\n### Fixed\n- three\n\n"
                               "## Unreleased\n- ignored\n\n## 0.1.0 - 2026-01-01\n### Added\n- first\n")
    assert [v["version"] for v in c["versions"]] == ["0.2.0", "0.1.0"] and c["versions"][0]["date"] == "2026-01-02"
    assert c["versions"][0]["summary"][0]["inline"][0]["v"] == "Summary text."
    assert [g["title"] for g in c["versions"][0]["groups"]] == ["Added", "Fixed"] and len(c["versions"][0]["groups"][0]["blocks"][0]["items"]) == 2


def test_the_shipped_docs_parse_and_match_the_version():
    manual = docs.load("manual.md", mdlite.parse_manual)
    assert len(manual["sections"]) >= 6 and all(s["topics"] for s in manual["sections"] if s["id"] != "x")
    ids = [t["id"] for s in manual["sections"] for t in s["topics"]]
    assert len(ids) == len(set(ids)), "topic ids must be unique so the table of contents can link to them"
    log = docs.load("CHANGELOG.md", mdlite.parse_changelog)
    assert log["versions"][0]["version"] == __version__, "add a changelog entry for the current version"
    assert all(v["groups"] and v["summary"] for v in log["versions"])


async def test_docs_need_login_and_are_served(configured):
    client, _ = await make_client(configured)
    assert (await client.get("/api/docs/manual")).status == 401
    await client.post("/api/login", json={"code": "correct horse"})
    m = await (await client.get("/api/docs/manual")).json()
    c = await (await client.get("/api/docs/changelog")).json()
    assert m["sections"] and c["versions"][0]["version"] == m["version"] == __version__
    await client.close()


ROOT = Path(__file__).resolve().parent.parent


def test_manual_covers_every_command_and_page():
    """Adding a command or a menu page without writing it up in the manual fails here."""
    text = (ROOT / "dustboard" / "docs" / "manual.md").read_text()
    out = subprocess.run([sys.executable, "-m", "dustboard", "--help"], capture_output=True, text=True, cwd=ROOT, timeout=60).stdout
    commands = re.search(r"\{([a-z,-]+)\}", out).group(1).split(",")
    assert commands, "the command line has no sub-commands to check"
    for name in commands:
        assert f"dustboard {name}" in text, f"manual.md does not mention `dustboard {name}`"
    headings = re.findall(r"^#{2,3} (.+)$", text, re.M)
    for page in ("Dashboard", "Log", "History", "Schedule", "Stats", "Care", "Options", "Settings"):
        assert any(page.lower() in h.lower() for h in headings), f"manual.md has no heading for the {page} page"
    index = (ROOT / "dustboard" / "static" / "index.html").read_text()
    for label in re.findall(r'\["(?:home|log|hist|sched|opts)", "([A-Z][a-z]+)"\]', index):
        assert label.lower() in text.lower(), f"the {label} page is not in the manual"
