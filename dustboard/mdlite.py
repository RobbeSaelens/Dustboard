"""A tiny, safe Markdown reader for the manual and the changelog.

It turns a small subset (headings, paragraphs, lists, fenced code, **bold**, `code`, [links](https://...)) into plain data. The
browser builds the page from that data with textContent, so nothing from these files is ever put into the page as HTML.
Links are kept only when they start with http:// or https://.
"""

from __future__ import annotations

import re
from typing import Any

_INLINE = re.compile(r"(\*\*(?P<b>.+?)\*\*)|(`(?P<c>[^`]+)`)|(\[(?P<l>[^\]]+)\]\((?P<u>[^)\s]+)\))")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def inline(text: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    pos = 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            out.append({"t": "text", "v": text[pos:m.start()]})
        if m.group("b") is not None:
            out.append({"t": "b", "v": m.group("b")})
        elif m.group("c") is not None:
            out.append({"t": "code", "v": m.group("c")})
        else:
            url = m.group("u")
            out.append({"t": "a", "v": m.group("l"), "href": url} if re.match(r"https?://", url) else {"t": "text", "v": m.group("l")})
        pos = m.end()
    if pos < len(text):
        out.append({"t": "text", "v": text[pos:]})
    return out


def blocks(lines: list[str]) -> list[dict[str, Any]]:
    """Paragraphs, bullet and numbered lists, and fenced code from a run of lines."""
    out: list[dict[str, Any]] = []
    para: list[str] = []
    items: list[str] | None = None
    kind = ""
    code: list[str] | None = None

    def flush_para() -> None:
        if para:
            out.append({"type": "p", "inline": inline(" ".join(x.strip() for x in para))})
            para.clear()

    def flush_list() -> None:
        nonlocal items
        if items is not None:
            out.append({"type": kind, "items": [inline(i) for i in items]})
            items = None

    for raw in lines:
        if code is not None:
            if raw.strip().startswith("```"):
                out.append({"type": "code", "text": "\n".join(code)})
                code = None
            else:
                code.append(raw.rstrip("\n"))
            continue
        line = raw.rstrip("\n")
        if line.strip().startswith("```"):
            flush_para(), flush_list()
            code = []
            continue
        bullet = re.match(r"^\s*[-*]\s+(.*)", line)
        number = re.match(r"^\s*\d+[.)]\s+(.*)", line)
        if bullet or number:
            flush_para()
            want = "ul" if bullet else "ol"
            if items is not None and kind != want:
                flush_list()
            if items is None:
                items, kind = [], want
            items.append((bullet or number).group(1))
        elif line.strip() == "":
            flush_para(), flush_list()
        elif items is not None and line.startswith("  "):
            items[-1] += " " + line.strip()                  # a wrapped list item
        else:
            flush_list()
            para.append(line)
    flush_para(), flush_list()
    if code is not None:
        out.append({"type": "code", "text": "\n".join(code)})
    return out


def parse_manual(md: str) -> dict[str, Any]:
    """`## Section` groups `### Topic` entries; text under a section before its first topic is that section's intro."""
    title = ""
    sections: list[dict[str, Any]] = []
    sec: dict[str, Any] | None = None
    topic: dict[str, Any] | None = None
    buf: list[str] = []

    def close() -> None:
        nonlocal buf
        if topic is not None:
            topic["blocks"] = blocks(buf)
        elif sec is not None:
            sec["intro"] = blocks(buf)
        buf = []

    for line in md.splitlines():
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            close()
            sec = {"id": slug(line[3:]), "title": line[3:].strip(), "intro": [], "topics": []}
            sections.append(sec)
            topic = None
        elif line.startswith("### ") and sec is not None:
            close()
            topic = {"id": f"{sec['id']}--{slug(line[4:])}", "title": line[4:].strip(), "blocks": []}
            sec["topics"].append(topic)
        else:
            buf.append(line)
    close()
    return {"title": title, "sections": sections}


def parse_changelog(md: str) -> dict[str, Any]:
    """`## 0.2.0 - 2026-12-08` starts a version; its first paragraph is the summary; `### Added` etc. group the bullets."""
    versions: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    group: dict[str, Any] | None = None
    buf: list[str] = []

    def close() -> None:
        nonlocal buf
        if cur is not None:
            parsed = blocks(buf)
            if group is not None:
                group["blocks"] = parsed
            else:
                cur["summary"] = parsed
        buf = []

    for line in md.splitlines():
        m = re.match(r"^##\s+\[?(?P<v>[0-9][^\]\s]*)\]?(?:\s+-\s+(?P<d>\S+))?\s*$", line)
        if m:
            close()
            cur = {"version": m.group("v"), "date": m.group("d") or "", "summary": [], "groups": []}
            versions.append(cur)
            group = None
        elif line.startswith("### ") and cur is not None:
            close()
            group = {"title": line[4:].strip(), "blocks": []}
            cur["groups"].append(group)
        elif line.startswith("## "):
            close()
            cur, group = None, None                       # e.g. "## Unreleased": not shown
        else:
            buf.append(line)
    close()
    return {"versions": versions}
