# Plan: make Dustboard work for everyone

Status today: built and tested for one robot (iRobot Prime/V4, SKU Y351040) on one Mac. Setup is a
terminal script, config is a hand-edited JSON file, and a few personal defaults are baked in.

## Progress

**v0.1 built** (Phases 0, 1, the Connection/Access/Notifications/Robot parts of Phase 2, the default-bind and cookie-login
parts of Phase 5, and Docker, pipx and CI from Phase 6). Not yet done: capability-driven UI beyond the Prime check (Phase 3),
multiple robots (Phase 4), Classic read-only mode, display settings and translations, PyPI and GHCR publishing, and a
Docker run against a real account. Wizard sign-in with a real iRobot account has only been covered by tests with a fake
login, so it is the first thing to try on a clean install.

**v0.2 features built:** the twelve "handy features" (last cleaned, care, presets, webhook, DND, notifications, error help,
time estimate, stats, Home Assistant bridge, map tools, installable app and push). See the verification table in the release notes.

## 1. Audit: what is single-user today

| Area | Today | Problem for other users |
|---|---|---|
| Setup | `setup_login.py` in a terminal, writes `config.json`; app exits if it is missing | Non-technical users cannot do this |
| Settings | Only by editing `config.json` (`port`, `host`, `ntfy_topic`, `mac_notifications`, `empty_bin_room`) | No UI, no validation, no hot reload |
| Personal defaults | `empty_bin_room` defaults to map "Huis", room "Inkom"; country default "BE" | Wrong for everyone else; Empty bin fails with a confusing error |
| Notifications | macOS-only (`osascript`); browser notifications need https/localhost; ntfy optional | Pi/Linux/Docker users get none |
| Robot support | One robot (`blid`), `prime_robot()` only | Classic (older) robots are not controllable; multi-robot accounts ignored |
| Capabilities | Features assume this robot's behaviour (no dock evac, autoevac, maps, bin sensor) | Other models: buttons that do nothing, or missing features |
| Auth | Random token in the URL, stored in localStorage; plain http | Token leaks via history/screenshots; no logout, no rotation, no https |
| Network | Binds `0.0.0.0`; LAN IP found by probing `192.168.0.1` | Exposes robot control to the whole LAN by default; wrong IP on other networks |
| Credentials | Keychain or a mode-600 file | Fine, but nothing tells the user where it went or how to remove it |
| Distribution | Copy folder, make venv, run | No package, no Docker, no tests, no CI |
| Language/units | English, m² | Fine for v1, but not configurable |

Library facts (roombapy-prime 0.9.6): `account.robots` lists every robot with `sku`, `name`, `cap`;
`is_prime_sku()` tells Prime from Classic; Classic has REST only (maps, history), no MQTT control.
A second MQTT connection on the same account kicks the first, so one server process per account.

## 2. Target experience

1. Install in one command (Docker, pipx, or the Pi script).
2. Open the page. If there is no config, a **setup wizard** appears: sign in to iRobot, pick the
   robot, set how to be notified, choose an access code. Done in under two minutes.
3. A **Settings** page afterwards for everything the JSON file did.
4. Buttons that the robot cannot do are hidden or explained, not dead.

## 3. Phases

### Phase 0: foundations (do first)
- One `config` module: schema with defaults, validation, version number, atomic write, file mode 600.
- Config and data directory: `DUSTBOARD_HOME`, default `~/.config/dustboard`, `/data` in Docker.
  Migrate the existing `config.json` and the old Keychain entry automatically.
- Remove personal defaults. `empty_bin_room` becomes unset until chosen in Settings.
- Environment overrides for Docker (`DUSTBOARD_PORT`, `DUSTBOARD_HOST`, `DUSTBOARD_PASSWORD`).
- Replace the `192.168.0.1` probe with a standard LAN-address lookup that lists all interfaces.
- Tests with a fake robot (no network) and a CI workflow (lint, tests).

### Phase 1: first-run setup wizard (in the browser)
- No config means the server starts in **setup mode**: only `/setup` routes, no robot control.
- A one-time **setup code is printed in the terminal** (or the container log). Without it, nobody else
  on the LAN can claim an unconfigured instance.
- Steps: (1) sign in: email, password, country picked from a list; (2) choose the robot from
  `account.robots` showing name, SKU and a "supported / limited / not supported" badge;
  (3) test connection (read-only, robot does not move); (4) set the access code; (5) notifications;
  (6) done, then redirect to the dashboard.
- Clear error messages for wrong password, rate limiting, no robots on the account, network down.
- Password goes to Keychain or the 600 file, never to the browser, logs or API responses.

### Phase 2: Settings page
New "Settings" view, reachable from the header. Sections:
- **Connection**: account email, robot picker, connection status, reconnect, sign out and forget
  credentials, re-login when iRobot changes the password.
- **Access**: show or regenerate the access code, QR code for the phone, sign out other devices.
- **Notifications**: browser permission (with the https hint), native desktop (macOS/Linux/none,
  detected), ntfy topic with a "send test" button, per-event toggles (done, stuck, offline, bin full).
- **Robot behaviour**: Non-stop clean thresholds, Empty bin helper room (picked from the live map, with a
  plain explanation of what it does), default suction and carpet boost.
- **Display**: units, language, 12/24 h.
- **About and diagnostics**: version, update check, a "copy diagnostics" button that redacts ids,
  emails and tokens, so bug reports are safe to paste.
- Backend: `GET /api/config` (never returns secrets), `PATCH /api/config` with validation, hot reload
  without restart where possible.

### Phase 3: capability-driven UI
- On connect, read SKU, generation and `cap` flags and store a **capabilities profile**.
- Show features only when supported: Empty bin helper only for robots without dock evac; Non-stop clean only
  when a map has no base; maps and live position only when the robot reports maps; bin sensor only when
  `binFullDetect` exists.
- Classic robots: show a clear "read-only, limited support" mode (history and maps via REST) or a
  "not supported yet" screen, instead of failing in the middle.
- Replace name-based assumptions with data from the robot. The map and room names already resolve by
  name, so remaps keep working.

### Phase 4: multiple robots
- Robot switcher in the header; per-robot state objects; one cloud connection per account, shared by
  all browsers.
- Config holds a list of robots, each with its own settings.

### Phase 5: security hardening
- Default bind to `127.0.0.1`; LAN access is an explicit setting with a warning.
- Replace the token in the URL with a login: access code in a form, then an HttpOnly, SameSite cookie.
  The token stays only for the SSE and API clients that need it.
- Rate-limit login attempts, check the `Host` header, add a Content-Security-Policy, keep secrets out of logs.
- Document safe remote access: Tailscale (including `tailscale serve` for free https) or a reverse proxy.
  Never port-forward the app to the internet.

### Phase 6: distribution
- Python package `dustboard` on PyPI with `dustboard` and `dustboard setup` commands; pipx instructions.
- Docker image plus `docker-compose.yml` with a `/data` volume; published to GHCR.
- Raspberry Pi installer (exists, needs the new paths), macOS launchd plist, Linux systemd unit.
- README rewritten as a quick start with three install paths; long docs move to `docs/`.
- GitHub Actions: tests, build, release on tag; semver and a changelog.

### Phase 7: project quality for a public repo
- Compatibility table: which models and firmware are known to work, filled by community reports.
- Issue templates ("my robot model", bug with diagnostics), CONTRIBUTING, SECURITY, CODE_OF_CONDUCT.
- No telemetry. Clear unofficial and terms-of-service disclaimer in the app's About page too.

### Phase 8: optional
Translations (Dutch first), Web Push (needs https), PWA install, Home Assistant or MQTT bridge.

## 4. Risks and unknowns

- **iRobot terms and API changes.** Unofficial cloud access can break or be blocked at any time.
- **Sign-in method.** Accounts created with Apple or Google sign-in may have no password. I have not
  verified how the library or the cloud handles that, and the wizard must explain it if it is a problem.
- **Two-factor sign-in or captchas.** The library mentions none. Unknown whether iRobot adds them.
- **I own one robot.** Support for other models cannot be tested here, so capability gating and community
  reports matter more than assumptions.
- **One connection per account.** Running the app on two machines at once kicks one off. The wizard
  and Settings must warn about this.

## 5. Suggested order

1. **v0.1 (first public release):** Phase 0, Phase 1, Phase 2 (Connection and Notifications only),
   the default-bind part of Phase 5, and Docker plus pipx from Phase 6.
2. **v0.2:** the rest of Settings, capability-driven UI (Phase 3), login with cookie (Phase 5).
3. **v0.3:** multi-robot (Phase 4), Classic read-only mode, compatibility table.
4. Later: Phase 8.

## 6. Decisions (made)

- **Install paths:** Docker and pipx in v0.1. The Pi installer stays as a third option.
- **Access:** one access code set in the wizard, then a login form with an HttpOnly cookie. No token in the URL.
- **Robots:** Prime/V4 only in v0.1. The wizard says "not supported yet" for other models; Classic read-only comes later.
- **Language:** English only in v0.1; translations later.
