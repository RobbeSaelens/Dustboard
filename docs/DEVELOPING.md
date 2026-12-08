# Developing Dustboard

## Layout

- `dustboard/app.py` robot side (cloud connection, state, commands). `dustboard/server.py` web side.
- `dustboard/features/*.py` + `dustboard/static/features/*.js`: add-on features, see `features/__init__.py`.
  A feature never edits `app.py`, `server.py`, `config.py` or `static/index.html`; it uses the registry hooks
  (`routes`, `PUBLIC`, `on_robot`, `on_stop`), `sn.subscribe(fn)`, `cfg.feature(name, defaults)` and the browser API `window.Dustboard`
  (`api`, `toast`, `esc`, `state`, `onState`, `onEvent`, `onMapRender`, `addTab`, `addSettingsSection`, `addPanel`).
- A feature owns one sub-dict of the config. Secrets in it (tokens, passwords, keys) must never be returned by any
  endpoint; `tests/test_features.py` checks `/api/config` and `/api/about`.

## Safety rules (they exist because a test once fought the live robot connection)

- **One cloud connection per iRobot account.** A second Dustboard signed in to the same account kicks the first.
  Never run a server against the real settings folder while the real one runs.
- Test servers need `DUSTBOARD_HOME=$(mktemp -d) DUSTBOARD_NO_MIGRATE=1`, a port other than 8799 and a fake robot
  (see `tests/test_server.py`, `make_client`). Without a temp home, `load_config()` reads `~/.config/dustboard` and connects.
- **Never `pkill -f dustboard`**: it matches every process with that word, including test servers and the real one.
  Kill by PID, or by the PID that owns the port (`lsof -nP -iTCP:PORT -sTCP:LISTEN`).
- No cloud write calls from tests or tooling: no `set_robot_part_counter`, `set_dnd_settings`, `set_map_name`,
  `set_map_orientation`, `delete_map`, `create_*`, `update_*`, `delete_*`. Unit-test them with fakes. Only the
  maintainer runs a live write, one at a time, after a backup.
- Run `ruff check .` and `pytest -q` before committing.

## Keep the manual in sync (required)

The in-app manual (`dustboard/docs/manual.md`) and changelog (`dustboard/docs/CHANGELOG.md`) are part of the product, not an afterthought.
**Every change a user can see or run must update them in the same commit**:

- New, changed or removed feature, page, setting, button, command or limit: update its heading in the manual so the text describes what the app does now (and the "Limits at a glance" list if a number changed).
- Add a line to the newest changelog entry (or a new entry if the version number changes), under Added, Changed or Fixed, in plain words.
- Moved or renamed things: search the manual and README for the old name (`grep -rn "old name" dustboard/docs README.md docs`).
- README images and links must be absolute `https://` URLs (PyPI shows the README on its own).
- Run `pytest`: `tests/test_docs.py` fails when a command or page has no manual text, when the changelog does not start with the current version, or when README links break outside GitHub.

Review the manual text the way you review code: if a sentence is no longer true, the change is not finished.
