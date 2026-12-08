# Changelog

Newest version first. Dustboard follows semantic versioning: new features raise the middle number, fixes the last one.

## 0.5.1 - 2026-12-08

A small fix for what you see right after Dustboard starts.

### Fixed
- Suction and carpet boost no longer stay on "Unknown" after Dustboard (re)starts. The first read of the robot's settings can arrive before the connection is ready; Dustboard now tries again a few seconds later.

## 0.5.0 - 2026-12-08

Dustboard can now start by itself at login, and the Schedule, Stats, Options and robot panel pages are redesigned: a week calendar with a guided Add routine form, clearer statistics, suction tiles and a tidier details row.

### Added
- **Start at login:** `dustboard service install` sets Dustboard up as a launchd agent (macOS) or systemd user service (Linux). It starts when you log in and restarts if it stops. `--lan` also opens it to your phone, `dustboard service status` checks it, `dustboard service uninstall` removes it. No admin rights needed.

### Changed
- **Tidier robot panel:** the view switch, path controls and Rotate button now sit on one toolbar, and the details (bin, connection, missions, runtime, suction, carpet boost) form an aligned grid with the label above the value. The map keeps clear of the panel at every window width.
- **Schedule:** a real week calendar (weekdays across, time of day down, today and the current time marked) shows when the robot will run; click a block to jump to its routine. Below it each routine is one slim row with its rooms, days, start time and switch, and Save appears only after you change something. The next run is written out in plain words, and an empty page explains what a routine is.
- **Stats:** larger tiles with context (such as "17 of 41 runs"), a labelled weekly chart with the current week highlighted, and proportional bars for who started runs and where the robot gets stuck.
- **Add routine:** a guided form. Pick rooms first (with a count and total area), then the days with Every day, Weekdays and Weekends shortcuts, then the time. A dashed preview block shows on the calendar while you work, a sentence says what it will do or what is still missing, and the name is optional (it is made for you, such as "Weekdays 09:00"). Enter adds the routine, Escape cancels.
- **Options:** suction is four tiles with a level indicator and a short description (Quiet, Everyday, Deep clean, Maximum) instead of a plain switch row, the current level is named, and carpet boost is its own card. A note appears when the robot cannot be reached.
- **Deep links:** `/#sched`, `/#stats` and the other page names open that page directly.

## 0.4.1 - 2026-12-08

Dustboard is now on PyPI.

### Changed
- Install with `pipx install dustboard` (or `pip install dustboard`) and update with `pipx upgrade dustboard`. No project folder needed.
- Releases now publish to PyPI automatically, next to the Docker image and the GitHub release.

## 0.4.0 - 2026-12-08

The updates release. Dustboard tells you when a newer version is out and which command updates your kind of install, and releases are
now built and published automatically.

### Added
- **Update notice:** a small dot on the version number in the top bar when a newer release exists. The changelog page then shows the new version, the exact update command for how you installed Dustboard (Docker, pipx, a project folder or pip), and a link to the release notes. Dustboard only checks and tells; it never installs anything itself.
- **Check for updates** setting under Settings, About: switch the check off, or check right now. The check is one small request to GitHub at most every four hours and sends nothing about you.
- **Release automation:** pushing a version tag builds and tests the package, publishes the Docker image for amd64 and arm64, and creates the GitHub release with the changelog text as its notes. PyPI publishing is ready but off until you switch it on.

### Changed
- `docker-compose.yml` uses the published image; `docker compose up -d --build` still builds from the project folder.

## 0.3.0 - 2026-12-08

The interface release. Dustboard now has a top bar, a left menu, one page per section, a real Settings page, a manual, and a changelog.
Everything fits the window without page scrolling.

### Added
- **Top bar** with the Dustboard logo, the version number (click it for the changelog), a **manual icon** and the "rs." maker mark, and a **left menu** with Dashboard, Log, History, Schedule, Stats, Care and Options. Settings sits at the bottom of the menu. The dashboard and every page fit the window with no page scroll.
- **Manual** with search, a table of contents and a heading for every feature, and this **Changelog**, both inside the app.
- **Quick settings** in a column beside the content on Log, History, Schedule, Stats, Care and Options (filters, alert switches, history length, quiet hours, thresholds, Empty bin room).
- **Settings page** in five groups (General, Notifications, Robot, Integrations, About) instead of a dialog.
- **Today card** under Non-stop clean: next scheduled run, last clean, overdue rooms, worn parts.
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
