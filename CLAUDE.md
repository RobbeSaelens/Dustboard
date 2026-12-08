# Working on Dustboard

Rules for anyone (human or AI assistant) changing this repository. Details: `docs/DEVELOPING.md`.

- **Keep the manual in sync, every time.** Any change a user can see or run (UI, setting, command, limit, behaviour) must update `dustboard/docs/manual.md` and add a line to `dustboard/docs/CHANGELOG.md` in the same commit. Re-read the manual section you touched and fix any sentence that is no longer true. If you rename or move something, grep the manual and README for the old name.
- README images and links must be absolute `https://` URLs (PyPI shows the README outside GitHub).
- Before finishing: `.venv/bin/ruff check .` and `.venv/bin/pytest -q`.
- Never run a test server against the real settings folder: only one cloud connection per iRobot account (see DEVELOPING.md, safety rules).
- Personal data (email, robot id, access codes, floor plans) never goes in the repo, tests, docs or screenshots.
- Do not push, tag or release unless the maintainer asks; releases follow `docs/RELEASING.md`.
