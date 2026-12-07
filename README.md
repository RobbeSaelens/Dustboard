<p align="center"><img src="assets/logo.svg" width="96" alt="Dustboard logo"></p>

# Dustboard

**An unofficial, fast dashboard for iRobot Roomba robots that use the iRobot cloud (V4 / "Prime" models).**

Clean rooms, empty-bin helper, Upstairs mode, live map and position, schedule editing, suction and
carpet-boost switches, clean history and reliable notifications, in one small self-hosted web app.
Built because the official app was slow. It was developed on one robot (SKU Y351040) and may need
tweaks on others.

> **Unofficial.** Not affiliated with, endorsed by, or sponsored by iRobot. "iRobot" and "Roomba"
> are trademarks of iRobot Corporation and are used here only to say which robots this works with.
> This app talks to iRobot's private cloud, which is not a public API: iRobot can change or block it
> at any time, and their terms of service may not allow it. Use it on your own account and your own
> robot, at your own risk. No warranty (see [LICENSE](LICENSE)).

Newer firmware switched local control off, so the app goes through iRobot's cloud using
[roombapy-prime](https://github.com/johnnyh1975/roombapy-prime) (MIT).

## Setup (once)

```bash
cd ~/projects/dustboard
.venv/bin/python setup_login.py   # you type your iRobot login; the password goes in the macOS Keychain
```

## Run

```bash
cd ~/projects/dustboard && .venv/bin/python app.py
```

Open the link it prints. It also works on your phone on the same Wi-Fi; on an iPhone use Share → Add to Home Screen.
The `?token=` in the link is the app's password, so don't share the link.

## Features

- Clean / Pause / Resume / Dock / Stop / Find
- **Rooms**: pick one or more rooms (per map: Huis, Boven) and clean just those. Room ids are read from
  the cloud on every map change, so a remap in iRobot's app needs no change here.
- **Map**: switch the stage from Robot to Map for the floor plan of the selected map, with the base and
  The robot's live position and trail while it works. Click rooms on the map to select them. The position
  comes from iRobot's live-map stream, which is only opened during a mission (it needs a keep-alive).
- **History** tab: the last 15 jobs with room names, result, duration and area.
- **Schedule** tab: switch your iRobot schedule on or off, change its days and start time. Day 0 is Sunday.
  Only enabled, days and time are changed; everything else is sent back as the cloud gave it, and the
  schedules as they were are saved to `backups/` first. Create new schedules in the iRobot app.
- **Options** tab: suction level (Low to Turbo) and carpet boost. These apply to cleans started here
  (rooms, Empty bin); a schedule keeps its own per-room settings.
- **Empty bin**: this robot cannot empty on command (see "Things learned"). The button runs a quick vacuum
  of one small room (default: Inkom on map Huis); the base empties by itself on its own schedule after
  finished jobs, so emptying is not guaranteed. The room is looked up by name on every press.
- Live status, battery, and errors shown in plain text
- **Upstairs mode** (also switches on by itself when you clean rooms on a map without a base, such as Boven; "Clean upstairs now" cleans all rooms of that map): if the robot heads home mid-clean with 25% battery or more (to empty its bin at a dock that isn't upstairs), it gets sent straight back to cleaning. At most 6 times per mission. Switches itself off when the robot is on a dock again, or after 4 hours.
- Notifications: macOS notifications from the server, browser notifications ("Enable notifications"),
  and optional phone push via [ntfy](https://ntfy.sh): set `"ntfy_topic"` in `config.json` (off by default).

## Config (`config.json`)

| key | default | |
|---|---|---|
| `host` / `port` | `0.0.0.0` / `8799` | where the app listens |
| `token` | random | app password, put in the link |
| `mac_notifications` | `true` | |
| `ntfy_topic` | `""` | ntfy topic name for phone push; pick a long random one |
| `empty_bin_room` | `{"map": "Huis", "room": "Inkom"}` | room cleaned by Empty bin (names as in iRobot's app) |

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
2. **Copy the app** from the Mac (keeps `config.json`, so the same token works; the password is not copied):
   `rsync -a --exclude .venv --exclude __pycache__ ~/projects/dustboard/ youruser@dustboard.local:dustboard/`
3. **Install** on the Pi: `ssh youruser@dustboard.local`, then `cd dustboard && ./install_pi.sh`.
   It installs Python packages and a systemd service that starts on boot and restarts if it stops.
4. **Log in to iRobot** on the Pi: `.venv/bin/python setup_login.py`. You type the password yourself.
   With no Keychain on the Pi it goes in `~/.config/dustboard/password` (mode 600). `DUSTBOARD_PASSWORD`
   in the environment overrides it.
5. **Stop the copy on the Mac**, then on the Pi: `sudo systemctl start dustboard`.
   Logs: `journalctl -u dustboard -f`. Restart after a change: `sudo systemctl restart dustboard`.

### Reach it from anywhere with Tailscale

On the Pi: `curl -fsSL https://tailscale.com/install.sh | sh`, then `sudo tailscale up` and sign in
with the link it prints. Install Tailscale on your phone and Mac with the same account. The app is
then at `http://dustboard:8799/?token=...` from anywhere. Keep the token private.

### Update the Pi after changing the app

Run the rsync line from step 2 again, then `ssh youruser@dustboard.local sudo systemctl restart dustboard`.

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
short clean, Pi install files (`install_pi.sh`, `creds.py`; not yet run on a Pi).

Upstairs mode: the guard logic passes its offline tests, and on the real robot `resume` was confirmed to
bring the robot back from "heading home" to cleaning within 3 seconds (tested from `hmUsrDock`; the real
trigger is `hmMidMsn`). Not yet tested with the robot actually upstairs on Boven.

Open:
- Raspberry Pi 3 B+ is found; flash it, run `install_pi.sh`, then Tailscale (steps above).
- Carry the robot upstairs and run "Clean upstairs now" once to see the whole flow.
- Ideas: ntfy phone push, a short 'tid' zone next to the base for a faster Empty bin (only useful if the
  base empties after it; depends on `autoevacFreq`, which this robot does not expose).


## Security

The app can drive a physical robot. Keep it on your home network or behind Tailscale. Do not expose it
to the open internet. Requests need the random token from `config.json`. Your iRobot password lives in
the macOS Keychain (or a mode-600 file on a Pi), never in the repo.

## Your data stays yours

`config.json`, `probe.json` and `backups/` hold your login email, robot id, token and schedules. They
are in `.gitignore`. Don't commit them, and don't post screenshots that show your floor plan or
robot id.

## Licence

MIT for the code, see [LICENSE](LICENSE). The bundled IBM Plex fonts are under the SIL Open Font
License 1.1, see [static/fonts/OFL.txt](static/fonts/OFL.txt).
