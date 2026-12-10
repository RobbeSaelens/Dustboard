<p align="center"><img src="https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/dustboard/static/logo.svg" width="96" alt="Dustboard logo"></p>

# Dustboard

**An unofficial, fast dashboard for iRobot Roomba robots that use the iRobot cloud (V4 / "Prime" models).**

**Who it is for:** owners of a Roomba V4 / Prime robot who want a fast dashboard of their own, on a Raspberry Pi, NAS, server or
Mac, instead of waiting for the official app. **What it gives you:** clean rooms, live map and position, schedule editing, clean
history and statistics, Non-stop clean, notifications (ntfy, Telegram, Discord, push) and [Home Assistant / MQTT](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/HOME_ASSISTANT.md),
in one small self-hosted web app. Your iRobot password is stored only on your own machine. See [Tested robots](#tested-robots) before you
install: it was developed on one robot and other models need your report.

<p align="center"><img src="https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/docs/img/dashboard.png" alt="Dustboard dashboard: robot status, rooms, non-stop clean and quick controls (demo data)" width="900"></p>

<p align="center"><img src="https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/marketing/assets/videos/dustboard-tour.gif" alt="A short tour: dashboard, picking rooms, history, map, schedule, statistics and settings (demo data)" width="900"></p>

> **Unofficial.** Not affiliated with, endorsed by, or sponsored by iRobot. "iRobot" and "Roomba"
> are trademarks of iRobot Corporation and are used here only to say which robots this works with.
> This app talks to iRobot's private cloud, which is not a public API: iRobot can change or block it
> at any time, and their terms of service may not allow it. Use it on your own account and your own
> robot, at your own risk. No warranty (see [LICENSE](https://github.com/RobbeSaelens/Dustboard/blob/main/LICENSE)).

## Quick start

**No robot? Try the demo:** `pipx install dustboard && dustboard --demo`, then open `http://127.0.0.1:8800/`. It is the real dashboard with a simulated robot; nothing is sent to iRobot.

Guides: [Quick start](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/QUICKSTART.md), [Installation](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/INSTALLATION.md), [Troubleshooting](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/TROUBLESHOOTING.md), [Compatibility](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/COMPATIBILITY.md).

Pick one. After any of them, open the address it shows and follow the **setup wizard** (about two minutes):
a one-time setup code is printed where you started Dustboard, then you sign in to iRobot, pick your robot,
and choose an access code.

**Docker** (a NAS, a server, a Raspberry Pi):

```bash
docker compose up -d               # uses the published image; add --build to build from this folder
docker compose logs dustboard      # shows the setup code
```

Then open `http://localhost:8799/` (or the machine's address). Settings live in the `dustboard-data` volume.

**pipx** (a Mac or Linux computer):

```bash
pipx install dustboard
dustboard
```

Settings live in `~/.config/dustboard` (change it with `DUSTBOARD_HOME`). By default Dustboard only answers
on this computer (`127.0.0.1`). To open it from your phone, turn on "other devices on my network" in
Settings and restart, or start it with `DUSTBOARD_HOST=0.0.0.0 dustboard`.

**Start at login** (pipx, pip or project folder): run `dustboard service install` once. It adds a launchd agent (Mac) or systemd
user service (Linux), so Dustboard starts when you log in and restarts if it stops. Add `--lan` to reach it from your phone.
`dustboard service status` and `dustboard service uninstall` do what they say. On Linux, `sudo loginctl enable-linger $USER`
makes it start at boot without logging in.

**Raspberry Pi / always on**: see [Running it all the time](#running-it-all-the-time-on-a-raspberry-pi-and-reaching-it-from-anywhere).

Requirements: an iRobot **Prime / V4** robot (older "Classic" robots are not supported yet), an iRobot account
with a **password** (if you sign in to the iRobot app with Apple or Google, set a password in the iRobot app
first), and Python 3.11 or newer for the pipx route. Only **one** Dustboard may be signed in to the same iRobot
account at a time: a second copy kicks the first one offline.

## Tested robots

Only evidence counts here. [Tell us](https://github.com/RobbeSaelens/Dustboard/issues/new?template=compatibility_report.yml) whether it works on yours.

| Robot | Status |
|---|---|
| Prime / V4, SKU Y351040 | Works. The maintainer's robot, used every day. |
| Other Prime / V4 robots | Untested. The setup wizard accepts the Prime family; please report. |
| Older "Classic" robots | Not supported yet. |

## Screenshots

<table>
<tr>
<td width="50%"><img src="https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/docs/img/map.png" alt="Map view with room shapes, path controls and robot details (demo data)"><br><sub>Live map, path replay and details</sub></td>
<td width="50%"><img src="https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/docs/img/schedule.png" alt="Week calendar with routines (demo data)"><br><sub>Week calendar and routines</sub></td>
</tr>
<tr>
<td width="50%"><img src="https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/docs/img/stats.png" alt="Statistics page with weekly chart (demo data)"><br><sub>Statistics</sub></td>
<td width="50%" align="center"><img src="https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/docs/img/phone.png" alt="The dashboard on a phone (demo data)" width="220"><br><sub>On a phone</sub></td>
</tr>
</table>

All screenshots use demo data.

Newer firmware switched local control off, so the app goes through iRobot's cloud using
[roombapy-prime](https://github.com/johnnyh1975/roombapy-prime) (MIT).

## Updates and releases

The dot on the version number in the top bar means a newer release exists. Click the version for the update command that fits how you
installed Dustboard (Docker, pipx, project folder or pip). Dustboard only tells you; it never installs anything itself. The check is
one small request to GitHub at most every four hours, with nothing about you in it, and can be switched off in Settings, About.
Maintainers: [docs/RELEASING.md](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/RELEASING.md) (push a `v*` tag and the release workflow does the rest).

## Manual and changelog

The app has its own **Manual** (search, table of contents, a heading for every feature, troubleshooting and limits) and
**Changelog** (a summary per version). Open the manual with the book icon in the top bar; the version number next to the logo opens
the changelog. The same text lives in `dustboard/docs/manual.md` and `dustboard/docs/CHANGELOG.md` (the `CHANGELOG.md` in the project
root is a link to it). When you release, add a changelog entry first: a test fails if the newest entry is not the current version.

## More features

- **Last cleaned, overdue rooms, time estimate:** every room chip shows when it was last cleaned. "Select overdue (n)" picks
  the rooms that were not cleaned for a while (7 days by default, change it in Settings, Rooms). Pick rooms and an estimate
  appears under the button when iRobot has one for that map. Only finished runs count, and runs on a map that has since
  been remapped cannot be matched to rooms.
- **Stats tab:** finished cleans, success rate, area and hours, area per week, who started the runs, where it gets stuck.
- **Care tab:** how worn the filter, brushes and pads are, with a buy link and "Mark as replaced" (this resets the counter at
  iRobot; it asks first and cannot be undone).
- **Quick clean presets:** select rooms, "Save selection as preset", then start it with one tap from the dashboard. Presets
  store map and room names, so they survive a remap. Nothing is written to iRobot.
- **Webhook:** Settings, Webhook gives a private address for Shortcuts, NFC tags or Home Assistant:
  `POST /hook/<token>/dock` (or start, pause, resume, stop, find, `preset/<name>`). GET never starts anything, calls are limited to 12 a minute, and changing the access code also replaces the token.
  Needs network access turned on if the caller is another device.
- **Notifications:** choose which events notify, set quiet hours, add Telegram and Discord. Finished cleans say how much and
  how long; a stuck robot says in which room (best guess from the floor plan).
- **Better error help:** short steps for what to try, also when iRobot has no text for the error.
- **Robot quiet hours:** the robot's own Do Not Disturb at iRobot (may not be available on every account).
- **Map tools:** Rotate button on the map (this view only), rename maps in Settings (changes the name at iRobot too, and
  Empty bin and presets follow), heat map and replay of where the robot drove: see [docs/TRAILS.md](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/TRAILS.md).
- **Today card:** the card under Non-stop clean shows the next scheduled run, the last clean, overdue rooms and worn parts.
- **Home Assistant / MQTT:** see [docs/HOME_ASSISTANT.md](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/HOME_ASSISTANT.md).
- **Install as an app and push notifications:** see [docs/INSTALL_AS_APP.md](https://github.com/RobbeSaelens/Dustboard/blob/main/docs/INSTALL_AS_APP.md). Needs https.
- **Menu-bar helper (macOS):** a small status-bar icon with the robot's battery and state, and Clean (after a confirmation), Pause,
  Dock, Find and Open Dustboard in its menu. Install the extra (`pipx inject dustboard rumps`, or `pip install "dustboard[menubar]"`),
  then run `dustboard menubar`. It signs in once with your access code, keeps the session only in the macOS Keychain, never uses a
  proxy, and refuses plain `http://` to other computers. `dustboard menubar --install-login-item` starts it at login.
- **English and Dutch:** Settings, General, Language (Automatic follows your browser). A new language is one file in
  `dustboard/static/i18n/`.

## Settings

**Settings** is its own page (left menu, or the Settings button on a phone), sorted into five groups:

- **General:** connection (update the iRobot password), access code and network access, maps (rename).
- **Notifications:** desktop and ntfy, plus which events notify, quiet hours, Telegram and Discord.
- **Robot:** the Empty bin room, the robot's own quiet hours, the overdue-rooms threshold, quick-clean presets.
- **Integrations:** webhook, Home Assistant / MQTT, install as an app and push.
- **About:** version, diagnostics (hides your email, robot id and codes), and **Reset** (forget the robot, back to setup).

Each page in the left menu also has a row of **quick settings** at the top, so you do not have to open Settings:
Log (filter by level, desktop alerts, "tell me when a clean ends / it is stuck"), History (last 15 or 45 cleans, filter by result
and by who started it), Schedule (the robot's quiet hours), Stats (period, overdue threshold), Care (when to flag a part as
worn) and Options (Empty bin room, battery level below which non-stop clean lets the robot go home to charge).

## Features

- Clean / Pause / Resume / Dock / Stop / Find
- **Rooms**: pick one or more rooms (per map: Huis, Boven) and clean just those. Room ids are read from
  the cloud on every map change, so a remap in iRobot's app needs no change here.
- **Map**: switch the stage from Robot to Map for the floor plan of the selected map, with the base and
  The robot's live position and trail while it works. Click rooms on the map to select them. The position
  comes from iRobot's live-map stream, which is only opened during a mission (it needs a keep-alive).
- **History** tab: the last 15 cleans grouped by day, with room names, result, who started it, duration and area.
- **Schedule** tab: switch a routine on or off, change its days and start time, **add a routine** (name, map, rooms,
  days, time) or delete one. Day 0 is Sunday. Edits send everything else back as the cloud gave it, and your routines as
  they were are saved to `backups/` first. New routines use your current suction and carpet boost, and are limited to
  20 routines. Routines that share a group with others can only be deleted in the iRobot app.
- **Options** tab: suction level (Low to Turbo) and carpet boost. These apply to cleans started here
  (rooms, Empty bin); a schedule keeps its own per-room settings.
- **Empty bin**: this robot cannot empty on command (see "Things learned"). The button runs a quick vacuum
  of one small room (you choose it in Settings, Robot); the base empties by itself on its own schedule after
  finished jobs, so emptying is not guaranteed. The room is looked up by name on every press.
- Live status, battery, and errors shown in plain text
- **Non-stop clean** (formerly "Upstairs mode"): for floors without a base. Normally the robot heads home mid-clean to
  empty its bin, which is useless when the base is on another floor. With this on, if the robot heads home with 25%
  battery or more it is sent straight back to cleaning, so it keeps going until the job is done or it needs to charge.
  At most 6 times per mission. It switches on by itself when you clean rooms on a map without a base (such as Boven),
  "Start non-stop clean" cleans all rooms of that map, and it switches itself off when the robot is on a dock again
  or after 4 hours.
- Notifications: desktop notifications from the computer running Dustboard, browser notifications
  ("Enable notifications", needs https or `http://localhost`), and optional phone push via
  [ntfy](https://ntfy.sh) (set a topic in Settings, off by default).

## Forgot the access code?

Run this on the computer where Dustboard is installed (that is the proof it is yours):

```bash
dustboard reset-code              # asks for a new code
dustboard reset-code --generate   # makes a random code and prints it
docker compose exec dustboard dustboard reset-code   # Docker
```

All devices are signed out, and a running Dustboard uses the new code straight away. If you installed from this
folder without pipx, use `.venv/bin/python -m dustboard reset-code`.

## Files and environment

| What | Where |
|---|---|
| Settings (no password) | `$DUSTBOARD_HOME/config.json`, mode 600 |
| iRobot password | macOS Keychain, or `$DUSTBOARD_HOME/password` (mode 600) when there is no keychain |
| Schedule backups | `$DUSTBOARD_HOME/backups/` |

`DUSTBOARD_HOME` defaults to `~/.config/dustboard` (`/data` in Docker). `DUSTBOARD_HOST` and `DUSTBOARD_PORT`
override the address Dustboard listens on. The access code is stored only as a hash. If you used an earlier
version that kept `config.json` next to the app, it is moved to the new home automatically on first start
and your old links and bookmarks keep working.

## Running it all the time on a Raspberry Pi (and reaching it from anywhere)

The app keeps a live connection to iRobot's cloud, so it can't live on free web hosts that sleep
or only run short requests (Vercel, Netlify, Render's free tier). A Raspberry Pi at home is the
right size: always on, about 3 W. **Tailscale** (free) then makes it reachable from your phone
anywhere without putting it on the public internet.

Only one copy may run at a time. A second copy logged in to the same iRobot account kicks the
first one offline.

### Set up the Pi (once)

1. **SD card.** In Raspberry Pi Imager choose Raspberry Pi 3, Raspberry Pi OS Lite (64-bit).
   Under Edit settings set the hostname `dustboard`, a username and password, your Wi-Fi, country BE,
   time zone Europe/Brussels, and tick Enable SSH. Write the card, put it in the Pi, power it on.
2. **Install** on the Pi: `ssh youruser@dustboard.local`, then run the installer (it needs Python 3.11 or newer, which
   Raspberry Pi OS Bookworm has):
   ```bash
   curl -fsSL https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/install_pi.sh | bash
   ```
   It installs Dustboard from PyPI with pipx and sets it up as a service that starts on boot and restarts if it stops
   (`sudo loginctl enable-linger` plus `dustboard service install --lan`). To read the script first, open it on GitHub.
3. **Set up**: open `http://dustboard.local:8799/` and follow the wizard. The setup code is in `journalctl --user -u dustboard -n 20`.
   With no Keychain on the Pi the iRobot password goes in `~/.config/dustboard/password` (mode 600).
4. **Only one copy may run**: stop Dustboard on your Mac first (`dustboard service uninstall`, or quit it), because a second copy signed in
   to the same iRobot account kicks the first one offline. Logs: `journalctl --user -u dustboard -f`.
   Restart: `systemctl --user restart dustboard`.

### Reach it from anywhere with Tailscale

On the Pi: `curl -fsSL https://tailscale.com/install.sh | sh`, then `sudo tailscale up` and sign in
with the link it prints. Install Tailscale on your phone and Mac with the same account. The app is
then at `http://dustboard:8799/` from anywhere. You sign in with your access code. For https, run
`sudo tailscale serve --bg 8799` on the Pi and use the `https://` address it prints; that also makes
browser notifications work on your phone.

### Update the Pi

```bash
ssh youruser@dustboard.local 'pipx upgrade dustboard && systemctl --user restart dustboard'
```

## Things learned about this robot

- Local control (port 8883) is off, so everything goes through iRobot's cloud.
- The base only empties after a finished job, and the robot ignores a direct empty command, so
  Empty bin runs a short clean of one room next to the base. The room is looked up by name each time,
  because every remap in iRobot's app changes the map and room ids. A start sent for a map that
  no longer exists is accepted and silently ignored.
- A second connection with the same login (another script or app) kicks the first. Scripts that only
  read mission history over REST are safe.
- The battery gauge once froze at 1% on the dock. Taking the battery out and putting it back reset it.
- **No direct "empty now".** The robot reports `dock.known: false` and no `dock.cap.evac`, so it never
  identifies its base as able to empty on command. `evac`, `querydock` and `stopevac` are accepted by the
  broker and then ignored, with nothing on the rejected topic. The official app has no such button either.
- **Emptying is automatic.** `cap.autoevac = 1` means the robot empties after every, every 2nd or every 3rd
  *finished* routine (`autoevacFreq` 0, 1, 2; not readable on this robot, writable with `set_setting`).
  `binFullDetect = 0`: it cannot sense a full bin. A cancelled job (done `cncl`) never empties the base.
  Telltale: after an emptying run the phase stays `hmPostMsn` for about 2 minutes before `charge`;
  after a run that did not empty it is 20 to 40 seconds.
- **Ad-hoc zones work.** A temporary square sent as `{"type": "tid", "region_id": "160"}` plus
  `"id_multipolys": [{"id": "160", "poly": [[x, y], ...]}]` (map metres) started within 3 seconds and
  finished as `ok` in 2 to 3 minutes. Dock position and rooms come from the map bundle
  (`dockPose.geojson`, `rooms.geojson`). One of three such runs ended in error 69 (could not find its
  way home); `dock` brought it back.
- Spot clean is ignored while the robot sits on the base.

## Status and next ideas

Working: live status and dashboard (desktop and phone), notifications, Find / Clean / Dock / Pause / Stop,
room cleaning, map with live position, history, schedule editing, suction and carpet boost, Empty bin as a
short clean, Pi installer (`install_pi.sh`, tested in a Debian Bookworm container but not yet on a real Pi), start at login (`dustboard service install`).

Non-stop clean: the guard logic passes its offline tests, and on the real robot `resume` was confirmed to
bring the robot back from "heading home" to cleaning within 3 seconds (tested from `hmUsrDock`; the real
trigger is `hmMidMsn`). Not yet tested with the robot actually upstairs on Boven.

Open:
- Raspberry Pi 3 B+ is found; flash it, run the installer, then Tailscale (steps above).
- Carry the robot upstairs and run "Start non-stop clean" once to see the whole flow.
- Ideas: ntfy phone push, a short 'tid' zone next to the base for a faster Empty bin (only useful if the
  base empties after it; depends on `autoevacFreq`, which this robot does not expose).


## Security

The app can drive a physical robot. Keep it on your home network or behind Tailscale. Do not expose it
to the open internet.

- By default it only answers on the computer it runs on. LAN access is an explicit switch in Settings.
- You sign in with an access code (stored only as a scrypt hash). Login cookies are HttpOnly, SameSite=Strict
  and signed; changing the code signs every device out. Wrong codes are rate-limited.
- Writes from other websites are refused (Origin check). First-run setup needs a one-time code that is only
  printed where you started Dustboard.
- Your iRobot password lives in the macOS Keychain (or a mode-600 file), never in `config.json` or the repo.
- Plain http on a home network is readable by anyone on that network. Use Tailscale (or a reverse proxy
  with https) for anything beyond your own Wi-Fi.

## Privacy

Dustboard sends nothing to the maintainer: no telemetry, no accounts. Your data stays on the computer that runs it, apart from the services you choose to connect (iRobot always; GitHub for the update check unless you switch it off). What is stored, who receives what, your GDPR rights and how to delete everything: [PRIVACY.md](https://github.com/RobbeSaelens/Dustboard/blob/main/PRIVACY.md).

## Your data stays yours

Your settings folder (`~/.config/dustboard`, or the Docker volume) holds your login email, robot id, access-code
hash and schedule backups. It lives outside the project, and `config.json` is also in `.gitignore`. Don't commit it, and don't post screenshots that show your floor plan or
robot id.

## Contributing and security

[CONTRIBUTING.md](https://github.com/RobbeSaelens/Dustboard/blob/main/CONTRIBUTING.md) has the short version for pull requests; report vulnerabilities privately as described in [SECURITY.md](https://github.com/RobbeSaelens/Dustboard/blob/main/SECURITY.md).

## Licence

MIT for the code, see [LICENSE](https://github.com/RobbeSaelens/Dustboard/blob/main/LICENSE). The bundled IBM Plex fonts are under the SIL Open Font
License 1.1, see [static/fonts/OFL.txt](https://github.com/RobbeSaelens/Dustboard/blob/main/dustboard/static/fonts/OFL.txt).
