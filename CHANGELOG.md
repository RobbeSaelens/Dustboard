# Changelog

## Unreleased

- Settings is a page with five groups instead of a dialog; quick settings on every page except the dashboard.
- New settings: non-stop battery floor, part wear threshold, history length.

- Today card (next run, last clean, overdue rooms, parts) and an optional assistant (Anthropic or OpenAI-compatible) that only proposes actions you confirm.
- Left menu layout that fits the window.

- Feature registry (`dustboard/features`, `static/features`) so features are separate files; see docs/DEVELOPING.md.
- Last cleaned per room, overdue rooms, time estimates, stats, care (consumable parts), better error help.
- Quick-clean presets, webhook, notification events with quiet hours, Telegram and Discord.
- Robot quiet hours (Do Not Disturb), map rename, rotate map view.
- Path recording with heat map and replay; Home Assistant / MQTT bridge; installable app and optional Web Push.

- Add and delete routines (weekly room schedules) from the Schedule tab.
- Rooms panel scales to many maps and rooms (dropdown, filter, all/none, selection total).
- History grouped by day with a summary line; tabs fill the panel width.
- "Upstairs mode" is now "Non-stop clean".
- `dustboard reset-code` for a forgotten access code.

## 0.1.0

- Package layout (`dustboard`), `dustboard` command, Docker image and compose file, Pi installer.
- First-run setup wizard in the browser, protected by a one-time setup code.
- Settings dialog: connection, access code, notifications (desktop, ntfy), Empty bin room, diagnostics, reset.
- Access code and cookie login instead of a token in the URL; rate limit and cross-site write protection.
- Listens on `127.0.0.1` by default; LAN access is a setting.
- Settings moved to `~/.config/dustboard` (or `DUSTBOARD_HOME`); old `config.json` and token links migrate automatically.
- Tests and CI.
