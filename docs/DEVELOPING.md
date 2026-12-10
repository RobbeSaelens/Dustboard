# Developing Dustboard

## Layout

- `dustboard/app.py` robot side (cloud connection, state, commands). `dustboard/server.py` web side.
- `dustboard/features/*.py` + `dustboard/static/features/*.js`: add-on features, see `features/__init__.py`.
  A feature never edits `app.py`, `server.py`, `config.py` or `static/index.html`; it uses the registry hooks
  (`routes`, `PUBLIC`, `on_robot`, `on_stop`), `sn.subscribe(fn)`, `cfg.feature(name, defaults)` and the browser API `window.Dustboard`
  (`api`, `toast`, `esc`, `state`, `onState`, `onEvent`, `onMapRender`, `addTab`, `addSettingsSection`, `addPanel`).
- A feature owns one sub-dict of the config. Secrets in it (tokens, passwords, keys) must never be returned by any
  endpoint; `tests/test_features.py` checks `/api/config` and `/api/about`.

## Translations

- Tables are `dustboard/static/i18n/<code>.json` (flat key to text, plus `"_name"`: the language in its own words). The server joins them with `static/i18n.js` into `/i18n.js`, loaded first by every page, so a new language is one dropped-in file (`en.json` is the fallback for any missing key). The choice lives in the browser (`localStorage`, "auto" follows `navigator.languages`; `pt-BR.json` is matched case-insensitively and falls back to `pt.json`). A file that does not parse is skipped and logged; a broken `en.json` stops startup. Words (day and month names) follow the interface language, the 12/24 hour clock follows the browser. `I18n.onChange(fn)` calls `fn(lang, initial)`: once after a switch, and once with `initial = true` after the first `apply()` on load.
- Static HTML keeps its English text and adds `data-i18n="key"` (or `-html`, `-title`, `-aria-label`, `-placeholder`, `-alt`). In scripts use `I18n.t("key", {name})` (`{name}` placeholders, `key_one`/`key_other` plurals picked by `{n}`), `I18n.tHtml` when the text holds `<b>`/`<code>`, and `I18n.time/date/weekday/number` for formats. Features get the same helper as `window.I18n` and `Dustboard.t`; they rebuild what they drew in `Dustboard.onLang(fn)`. `addTab`, `addPage` and `addSettingsSection` take a key as the label.
- Server text stays English (notifications, ntfy, MQTT, logs). The browser translates log events (`event(..., key=, args=)` becomes `ev.<key>`), phases (`phase.<code>`) and coded errors (`fail(..., code=)` becomes `err.<code>`), falling back to the English text.
- Put translated text into markup with `esc(t(...))` (or `tHtml` for tables that hold `<b>`/`<code>`); the tests flag a bare `${t(`. Forms on the sign-in and setup pages must keep `method="post"` and the first-script submit guard. `tests/test_i18n.py` fails when a language lacks a key or has different placeholders, when code uses a key English lacks, and when raw English is left in the pages or in UI calls (`toast`, `textContent =`, ...). Run it after any UI change.
- The manual and changelog can get a translation as `dustboard/docs/manual.<code>.md` / `CHANGELOG.<code>.md`; without one the English file is served.

## Optional menu-bar helper

- `dustboard/menubar.py` (client, Keychain, title logic) and `dustboard/menubar_app.py` (rumps window, class `Helper`) are loaded only by `dustboard menubar`.
  `server.py`, `app.py`, the features and `menubar.py` never import `rumps`, `objc`, `AppKit` or `Foundation` at module level; `menubar_app.py` imports `rumps` inside `run()`.
  `tests/test_menubar.py::test_core_never_loads_menu_bar_code` enforces it.
- The helper sends the access code and session cookie only to an address that passed `check_url`, never through a proxy; the cookie lives only in the macOS Keychain (pinned backend, one entry per normalised address), never in a file. The helper itself writes only the launchd agent and its log, neither with a secret.
- Everything read from the server is bounded and sanitised: a size cap and total deadline in `_read`, fixed error texts in `_transport_problem` / `_http_problem`, type-checked state in `_check_state`. Never show server-written text to the user, except the short `error` string of a refused login.
- Keychain and network calls stay off the UI thread; the menu is touched only from `Helper.apply`, which never raises and always schedules the next poll. `Helper` takes `rumps` as an argument so tests drive it with a fake. The helper never opens the sign-in prompt by itself.
- `tests/conftest.py` makes the real macOS Keychain raise in every test; tests inject a fake keyring into `KeychainStore`. Test servers for the helper follow the safety rules below (temp `DUSTBOARD_HOME`, fake robot, port other than 8799).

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

## Screenshots and the demo tour

`dustboard --demo` (`dustboard/demo.py`) is the supported way to run the app with a simulated robot; it follows the safety rules by construction (temporary home, no network, 127.0.0.1). `DemoRobot` subclasses `Dustboard`, so state changes go through the same `_apply` and event code as a real robot. A new robot-facing method used by the web layer needs a demo version too.

`tools/demo_server.py` runs Dustboard with a fake robot, demo data and a new temporary settings folder (it follows the safety rules above and never
contacts iRobot or GitHub). `tools/capture_demo.py` drives a headless Chrome against it and writes the screenshots and the frames for the tour GIF:

```bash
.venv/bin/python tools/demo_server.py 8811 &
.venv/bin/python tools/capture_demo.py /tmp/shots 8811        # then stop the server by its PID
```

The results live in `marketing/assets/` (not part of the Python package). Screenshots must only ever show demo data.

## Keep the manual in sync (required)

The in-app manual (`dustboard/docs/manual.md`) and changelog (`dustboard/docs/CHANGELOG.md`) are part of the product, not an afterthought.
**Every change a user can see or run must update them in the same commit**:

- New, changed or removed feature, page, setting, button, command or limit: update its heading in the manual so the text describes what the app does now (and the "Limits at a glance" list if a number changed).
- Add a line to the newest changelog entry (or a new entry if the version number changes), under Added, Changed or Fixed, in plain words.
- Moved or renamed things: search the manual and README for the old name (`grep -rn "old name" dustboard/docs README.md docs`).
- README images and links must be absolute `https://` URLs (PyPI shows the README on its own).
- Run `pytest`: `tests/test_docs.py` fails when a command or page has no manual text, when the changelog does not start with the current version, or when README links break outside GitHub.

Review the manual text the way you review code: if a sentence is no longer true, the change is not finished.
