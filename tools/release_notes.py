"""Prints the release notes for one version, taken from dustboard/docs/CHANGELOG.md.

    python tools/release_notes.py 0.4.0 > notes.md

Used by the release workflow, so the GitHub release says the same as the in-app changelog. Exits with an error when the version
has no changelog entry.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def notes_for(version: str, changelog: str) -> str:
    lines = changelog.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("## ") and line[3:].split()[0].strip("[]") == version), None)
    if start is None:
        raise SystemExit(f"No changelog entry for version {version}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    body = [line for line in lines[start + 1:end]]
    return "\n".join(line.replace("### ", "## ", 1) if line.startswith("### ") else line for line in body).strip() + "\n"


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: release_notes.py <version>")
    version = sys.argv[1].lstrip("v")
    sys.stdout.write(notes_for(version, (ROOT / "dustboard" / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
