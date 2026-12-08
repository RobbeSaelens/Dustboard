# Changelog

Newest version first. Dustboard follows semantic versioning: new features raise the middle number, fixes the last one.

## 0.3.0 - 2026-12-08

The interface release. Dustboard now has a left menu, one page per section, a real Settings page, a manual, and a changelog. Everything
fits the window without page scrolling, and an optional assistant answers questions about your robot.

### Added
- **Top bar** with the Dustboard logo, the version number (click it for the changelog), a **manual icon** and the "rs." maker mark, and a **left menu** with Dashboard, Log, History, Schedule, Stats, Care and Options. Settings sits at the bottom of the menu. The dashboard and every page fit the window with no page scroll.
- **Manual** with search, a table of contents and a heading for every feature, and this **Changelog**, both inside the app.
- **Quick settings** in a column beside the content on Log, History, Schedule, Stats, Care and Options (filters, alert switches, history length, quiet hours, thresholds, Empty bin room).
- **Settings page** in five groups (General, Notifications, Robot, Integrations, About) instead of a dialog.
- **Today card** under Non-stop clean: next scheduled run, last clean, overdue rooms, worn parts.
- **Optional assistant** (Anthropic or any OpenAI-compatible endpoint such as a local Ollama): ask about your robot or give an order. It only proposes actions, and each one needs your click.
- **Version number and the "rs." maker mark** in the top bar.
- Settings for the battery level where non-stop clean lets the robot go home to charge, the wear level that flags a part, and how many cleans History shows (15 or 45).
- The dust animation on the sign-in and setup pages.

### Changed
- Care: the shop link is built from the part number (iRobot.be search in Belgium, a web search elsewhere); the part number is shown. The old catalogue link only opened the shop's front page.
- Sign-in and setup pages share one card footer, copyable commands for "Forgot the code?", and a 4px spacing scale.
- The activity panel is no longer a small tab strip beside the rooms; each section is a full page.

### Fixed
- Care: "Mark as replaced" called a method that exists only for older robots and always failed.
- Last clean and last-cleaned room names were missing for a few seconds after a restart.
- Settings and sign-in layout bugs on phone widths.

### Security
- A second review: "Forget this robot and reset" now also clears Telegram, Discord and webhook secrets; changing the access code replaces the webhook token; the webhook checks its token before the rate limit, offers only the documented actions and allows 12 calls a minute; Discord messages cannot ping everyone; a broken notification setting can no longer stop the robot loop; rate limits work behind a local proxy such as `tailscale serve`.

## 0.2.0 - 2026-12-07

The features release: the handy things the iRobot app does not do.

### Added
- **Last cleaned per room** on every room chip, **Select overdue**, and a **time estimate** under the Clean button when iRobot has one.
- **Stats** (finished cleans, success rate, area, hours, area per week, who started runs, where it gets stuck) and **Care** (filter, brushes and pad wear, with buy links and Mark as replaced).
- **Quick-clean presets** saved from the Rooms panel and started with one tap.
- **Webhook** for Shortcuts, NFC tags and Home Assistant buttons.
- **Notification events**: choose what notifies, set quiet hours, add Telegram and Discord. Finished cleans say how much and how long; a stuck robot says in which room.
- **Add and delete routines** from the Schedule page, grouped **History** by day, and a **Rooms panel** that scales to many maps and rooms.
- **Home Assistant / MQTT bridge** with discovery, **path recording with heat map and replay**, **installable app and optional Web Push**.
- Robot **quiet hours** (Do Not Disturb), **map rename**, and a **rotate** button for the floor plan.
- Plain steps for what to try on an error, also when iRobot has no text for it.
- `dustboard reset-code` for a forgotten access code, with a hint on the sign-in page.
- A feature registry so each feature is its own file (see docs/DEVELOPING.md).

### Changed
- "Upstairs mode" is now **Non-stop clean**, with a clearer explanation.
- A clean that finishes reports area and duration.

### Fixed
- The main Clean button started the whole house even with rooms selected; it now cleans the selected rooms.

### Security
- Two read-only security reviews of the new code: https-only shop links, a push-service allow-list with a timeout, no secrets in any response, Origin checks on every write.

## 0.1.0 - 2026-12-07

The foundation release: from a one-person script to something anyone can install.

### Added
- **Setup wizard** in the browser, protected by a one-time setup code printed where Dustboard starts.
- **Access code and cookie login**; the old token in the address is accepted once and moved to a cookie.
- **Settings** (connection, access, notifications, Empty bin room, diagnostics, reset).
- **Docker image**, `docker-compose.yml`, `pipx` install, a Raspberry Pi installer, tests and CI.
- Clean rooms, Pause, Dock, Find, Stop, live map with position, schedules, history, suction and carpet boost, and notifications, carried over from the earlier single-user "Snuffer" app.

### Changed
- Settings live in `~/.config/dustboard` (or `DUSTBOARD_HOME`); an older `config.json` and its token migrate automatically.
- Dustboard answers only on this computer by default; network access is a setting.

### Security
- Rate-limited logins, refused cross-site writes, secrets kept out of every response and log.
