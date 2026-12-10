# Dustboard manual

## Getting started

Dustboard is an unofficial, self-hosted dashboard for iRobot Roomba robots that use iRobot's cloud (the Prime / V4 family). It talks to your robot through your own iRobot account, so it needs the internet but no cloud service of ours. Nothing is sent to anyone else unless you turn on an optional feature that says so.

### What you need
- An iRobot **Prime / V4** robot. Older "Classic" robots are not supported yet; the setup wizard says so.
- An iRobot account **with a password**. If you sign in to the iRobot app with Apple or Google, set a password for the account in the iRobot app first.
- A computer that stays on while you want Dustboard available: a Mac or Linux machine, a Raspberry Pi, or a server that runs Docker.
- Only **one** Dustboard may be signed in to the same iRobot account at a time. A second copy kicks the first one offline. Close any other copy before starting.

### Try it without a robot (demo mode)
Run `dustboard --demo` (or `.venv/bin/python -m dustboard --demo` from the project folder) and open `http://127.0.0.1:8800/`. You get the real dashboard with a simulated robot: made-up rooms, history, schedules, statistics and care counters. Start, pause, resume, dock and stop work, and the robot drives around the demo map; changes to schedules and settings live only until you stop it. A small note in the corner says it is a demo.
- It needs no iRobot account and no sign-in. It never contacts iRobot or GitHub, uses a new temporary settings folder instead of yours, and only answers on this computer (`127.0.0.1`), whatever `DUSTBOARD_HOST` says. Use `--port` to pick another port.
- It does not touch a real Dustboard that runs at the same time, so you can try it next to your own. Anything you change in the demo is forgotten when you stop it.

### Install
- **Docker:** run `docker compose up -d --build` in the project folder, then `docker compose logs dustboard` to see the setup code. Settings live in the `dustboard-data` volume.
- **pipx:** run `pipx install dustboard`, then `dustboard`. Settings live in `~/.config/dustboard` (change it with `DUSTBOARD_HOME`).
- **Project folder:** create a virtual environment, install with `pip install .`, then run `.venv/bin/python -m dustboard`. Stop it with Ctrl+C in that terminal.
- **Raspberry Pi:** on the Pi (Python 3.11 or newer, for example Raspberry Pi OS Bookworm) run `curl -fsSL https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/install_pi.sh | bash`. It installs Dustboard from PyPI with pipx and sets it up as a service that starts on boot and restarts if it stops. Update it later with `pipx upgrade dustboard && systemctl --user restart dustboard`.

### Start at login
After a pipx, pip or project-folder install, run `dustboard service install` once. On a Mac this adds a launchd agent, on Linux a systemd user service. Dustboard then starts when you log in, restarts if it stops, and writes its log to `dustboard.log` in the settings folder (on Linux: `journalctl --user -u dustboard`).
- Add `--lan` to also answer your phone and other devices on the network.
- `dustboard service status` shows whether it runs; `dustboard service uninstall` removes it. Your settings stay.
- On Linux, run `sudo loginctl enable-linger $USER` once to start at boot without logging in.
- Stop any copy you started by hand first: only one Dustboard may be signed in to your iRobot account.

### Menu-bar helper (Mac)
An optional status-bar icon for macOS. Install it with `pip install "dustboard[menubar]"`. With pipx, add it to the existing install: `pipx inject dustboard rumps` (or `pipx install --force "dustboard[menubar]"`). Keep Dustboard running as usual, then run `dustboard menubar`.
- The icon shows what the robot does and its battery, for example "▶ 87%" while cleaning or "⚡ 100%" on the dock. "⦸" means no cloud connection, "🔒" that you are not signed in and "—" that the helper cannot use Dustboard; the first menu line says why (not running, certificate not trusted, not set up yet, wrong address, a proxy error, no answer in time). If no poll finishes for 20 seconds the menu switches its actions off rather than show an old state.
- The menu has **Clean** (it asks you to confirm), **Pause** (it turns into **Resume** while paused), **Dock**, **Find**, **Open Dustboard** and **Quit**. Items that do not apply to the current state are greyed out. If a command fails or the robot does not confirm it, a macOS notification says so; if macOS does not deliver notifications for the helper, a message window appears instead.
- **Signing in:** the helper never opens the access-code prompt by itself. It shows 🔒 and "Not signed in"; choose **Sign in…** and enter your access code (a code with spaces is sent as typed). It is the same after a new access code or after 30 days: the icon goes back to 🔒 and you choose Sign in… again. Only sign in when Dustboard is really running at the address shown in the prompt: if Dustboard is stopped, another program on your Mac could be listening on that port and would receive what you type.
- The code is sent only to the Dustboard address (never to a proxy). The session cookie is kept in the macOS keychain (service `dustboard-menubar`, one entry per address, `localhost` and `127.0.0.1` are separate) and only there: the helper always uses the macOS keychain, whatever other keyring settings you have, and if the keychain refuses it keeps the session in memory only. It is never written to a file. Dustboard's answers are size-limited, and the helper gives up on slow ones.
- **Sign out** in the menu (available whenever the helper holds a session) forgets the saved session on this Mac. It does not cancel the session on the server (a session is a signed cookie valid for 30 days): if you think it leaked, change the access code (`dustboard reset-code`), which signs every device out.
- `dustboard menubar --logout` removes the saved session for the address it would use (add `--url` for another one; it needs no `--allow-http`, since it sends nothing). It prints one of: forgot it, nothing was saved, or could not remove it. A helper that is already running keeps its session until you restart it; use **Sign out** in its menu instead.
- It talks to the Dustboard that is already running (found from your settings, normally `http://127.0.0.1:8799`; use `--url` or `DUSTBOARD_URL` for another address, written as just `scheme://host:port`, with no path, query, user name or password). Plain `http://` is accepted only for this computer. For a Dustboard on another machine use its `https://` address (for example Tailscale serve); `--allow-http` overrides that, at your own risk, since anyone on the network can then read the access code.
- It does not connect to iRobot by itself, so it never competes with Dustboard for your account's one cloud connection.
- To start it at login run `dustboard menubar --install-login-item` (add the same `--url` / `--allow-http` you use by hand); `--remove-login-item` undoes it. It writes `~/Library/LaunchAgents/io.github.robbesaelens.dustboard.menubar.plist` and logs to `dustboard-menubar.log` in the settings folder (neither holds a secret) and refuses to install if the extra package is missing. launchd restarts the helper only if it crashes (killed by a signal), never after Quit or after an error exit such as a refused address. Do not add `dustboard` to System Settings, Login Items: that cannot pass `menubar` and would start a second Dustboard server.
- Dustboard works the same without the helper: nothing of it is loaded unless you run `dustboard menubar`.

### First run and the setup wizard
When there are no saved settings, Dustboard starts in setup mode and prints a **setup code** in the terminal (or the container log). Open the address it shows, then:
1. Enter the setup code. It proves you are the person who installed Dustboard; nobody else on your network can claim a fresh install.
2. Sign in with your iRobot email and password, and pick your country. The password is stored on this computer only, in the system keychain or in a private file, never in the settings file.
3. Choose your robot. Models Dustboard does not support yet appear greyed out.
4. Choose an **access code** (8 or more characters) and decide about notifications. You can change everything later in Settings.

### Signing in
You sign in with the access code. Wrong codes are rate-limited (5 wrong tries a minute per device, 30 in total). A sign-in lasts 30 days on that browser. Changing the access code signs out every other device, and ends their open live-update connections too.

### Opening Dustboard from your phone
By default Dustboard only answers on the computer it runs on (`localhost`). To use it from a phone, turn on network access in **Settings, General, Access** and restart Dustboard, then open `http://<computer address>:8799/`. Anyone on your Wi-Fi can reach the sign-in page, so keep the access code private. For use away from home, see "Reaching Dustboard from anywhere".

### Updating
The update check is off until you turn it on in Settings, About (*Check for new versions*): it asks GitHub for the latest release number every four hours, and GitHub then sees this computer's IP address. With it on, Dustboard shows a small dot on the version number in the top bar when a newer release exists. Click the version number: the changelog page shows the new version, the command that updates your kind of install, and a link to the release notes. Run the command, then restart Dustboard. Once the new files are installed, Settings, About says so and offers a **Restart now** button (the version number in the top bar keeps its dot too). It stops Dustboard cleanly and starts it again by itself, and the page reloads when the new version is up; you stay signed in. The button is not offered on Windows. With Docker the new image replaces the container, so there is nothing to restart from the page.
To restart by hand, for a copy that runs as a login service (see Start at login), use `launchctl kickstart -k gui/$(id -u)/io.github.robbesaelens.dustboard` on a Mac or `systemctl --user restart dustboard` on Linux.
- **Docker:** `docker compose pull && docker compose up -d`
- **pipx:** `pipx upgrade dustboard`
- **Project folder:** `git pull && .venv/bin/pip install .`
- **pip:** `pip install --upgrade dustboard`
Dustboard never installs anything by itself, because a running server should not replace itself while it is looking after your robot. The check is one small request to GitHub at most every four hours; it sends no information about you or your robot. Turn it off, or check right now, in Settings, About.

### Forgot the access code
Run this on the computer where Dustboard is installed. It proves the computer is yours:
```
dustboard reset-code
```
From the project folder use `.venv/bin/python -m dustboard reset-code`, and with Docker `docker compose exec dustboard dustboard reset-code`. Add `--generate` for a random code. A running Dustboard uses the new code right away, signs out all devices (open live-update connections end too), and replaces the webhook token if you use one: the old webhook address stops working at once and the new one is not undone by later saves.

## The dashboard

A **top bar** runs across the window: the Dustboard logo, the version number (click it to read the changelog), a **book icon** that opens this manual, and the maker mark. The **left menu** has the Dashboard and one page per section; Settings and the connection status are at the bottom of the menu. On a phone the menu collapses into one column.

The Dashboard page shows the robot, its controls, your rooms and a Today card. It always fits the window.

### Status and battery
The big text is what the robot is doing (for example "Charging / on dock" or "Cleaning"). The ring around the robot shows the battery. Under the Robot and Map switch is a row of details, each with its name above its value: bin, connection, missions, runtime, suction and carpet boost. If the robot reports an error, a red notice appears with short steps to try.

### Clean, Pause, Dock, Find and Stop
- **Clean** starts a whole-house clean. If you have selected rooms and the robot is idle, the button changes to "Clean Slaapkamer" or "Clean 3 rooms" and cleans only those.
- **Pause** pauses the job; the same button resumes it.
- **Dock** sends the robot home.
- **Find** makes the robot beep so you can locate it.
- **Stop** ends the current job. A stopped job counts as cancelled.
Buttons that do not apply to the current state are disabled.

### Empty bin
This robot cannot empty its bin on command; iRobot's base empties it by itself after some finished jobs. The **Empty bin** button therefore starts a short clean of one small room next to the base (you choose which in Settings, Robot or on the Options page). When the robot returns and the job finishes, the base may empty it. That is not guaranteed: a cancelled job never empties. Dustboard asks you to confirm and says so.

### Rooms
The Rooms panel lists the rooms of the selected map. Click rooms to select them, then **Clean selected** (the label shows how many rooms and how many square metres). Each room chip shows when it was last cleaned.
- **Several maps:** up to three maps show as tabs, more become a dropdown.
- **Many rooms:** from nine rooms a filter box and All / None buttons appear.
- **Select overdue** selects the rooms that were not cleaned for a while (7 days by default, adjustable).
- **Time estimate:** under the button, "About 13 min" appears when iRobot has an estimate for that map. New maps have none yet.
- **Save selection as preset** turns the selection into a one-tap preset (see Quick clean).
The panel only works while the robot is idle (docked or stopped).

### Quick clean
Presets are named room selections, such as "Kitchen and living". They appear as buttons above Rooms. They store the map and room **names**, so they keep working after you redo a map in the iRobot app. A room that no longer exists is skipped and reported. You can keep up to 24 presets, and delete them in Settings, Robot.

### Non-stop clean
Use this on a floor without a base. Normally the robot heads home in the middle of a job to empty its bin, which is useless when the base is downstairs. With Non-stop clean on, if the robot heads home with enough battery it is sent straight back to cleaning, until the job is done or it needs to charge.
- **Battery floor:** with 25% battery or more the robot is sent back to cleaning; below that it may go home to charge. You can set the level from 10 to 50 on the Options page.
- **Limit:** at most 6 times per job. If the robot keeps trying, Dustboard stops interfering and tells you.
- **Switches off by itself** when the robot is on a base again, and after 4 hours.
- **Start non-stop clean** cleans all rooms of a map without a base. It also switches on by itself when you clean rooms on such a map.

### Today card
A summary: the next scheduled run, the last clean with its area, how many rooms are overdue, and which parts are worn.

### The map
Switch the stage from Robot to Map to see the floor plan of the selected map, with the base and, while the robot works, its live position and trail. Click a room to select it. **Rotate** turns the plan a quarter turn; this only changes your view in this browser. The live position needs a running job; it is not shown while the robot sits on its base.
- **Path** controls: show nothing, the **last clean's path**, or a **30-day heat map** of where the robot drove. **Replay** animates the last clean.
- Paths are recorded by Dustboard itself while it runs (see Troubleshooting if a map has none).

## The pages

Each page in the left menu has a **Quick settings** column on the right with the settings people change most.

You can open a page directly by adding its name to the address, for example `/#sched`, `/#stats`, `/#care` or `/#hist`, which also works in a bookmark. Adding `/#map` to the address opens the dashboard on the Map view.

### Log
The latest events: cleaning started or finished, errors, bin missing, battery low, the robot going offline. Quick settings: filter by level (All, Warnings, Problems), desktop alerts on or off, and "tell me when a clean ends" or "when it is stuck". The log shows the 20 latest events and starts empty after a restart.

### History
Your last cleans, grouped by day, with the result (Finished, Cancelled or Stuck), who started them, how long they took and the area. A summary line counts them. Quick settings: show the last 15 or 45 cleans, and filter by result and by who started it (App, Schedule, Robot). Cleans on a map that has since been redone show a generic name such as "Rooms" because their room ids no longer exist.

### Schedule
Your routines (weekly room schedules) from iRobot.
- **Week calendar:** weekdays run across and the time of day runs down. Every routine appears as a block at its start time on its days (today is highlighted and a line marks the current time; switched-off routines are dashed). Click a block to jump to that routine. A line above it tells you the next run.
- **Edit:** each routine is one row. Switch it on or off, change its days and start time, then press Save (it appears once you change something). Everything else in the routine is sent back unchanged.
- **Add routine:** press Add routine and work top to bottom: the rooms (with All and None), the days (or the Every day, Weekdays and Weekends shortcuts) and the start time. A dashed block on the calendar previews the routine, and a sentence under the form says what it will do or what is missing. The name is optional; leave it empty and Dustboard names it from the days and time. New routines use your current suction and carpet boost and start enabled. Enter adds it, Escape cancels. You can have up to 20 routines.
- **Delete:** the trash icon removes a routine after you confirm. Routines that share a group with others can only be deleted in the iRobot app.
- **Backup:** before every change Dustboard saves a copy of your routines in its settings folder (`backups`).
Quick settings: the robot's own quiet hours, when iRobot offers them for your account.

### Stats
Finished cleans, success rate, square metres and hours for the last 7, 30 or 90 days, a weekly area chart (the current week is highlighted, each bar shows its square metres), and proportional bars for who started the runs and where the robot gets stuck most. Quick settings: the period, and after how many days a room counts as overdue (1 to 60).

### Care
How worn the filter, brushes and cleaning pad are. A bar shows the percentage used; the text shows what is left. Parts at or above the wear level (80% by default, adjustable from 50 to 95) are flagged, and at 100% they say "Replace now".
- **Find in shop** opens iRobot's shop search for the part number (Belgium) or a web search (other countries). The part number is shown next to the name.
- **Mark as replaced** resets that part's counter at iRobot to 0%. It asks first and cannot be undone. Press it only after you have really replaced the part.

### Options
**Suction** shows four tiles, Low (quiet), Medium (everyday), High (deep clean) and Turbo (maximum), each with a level indicator; the one the robot uses now is highlighted and named in the corner ("Now: Turbo"). Click a tile to change it. **Carpet boost** is a switch for extra suction when the robot detects carpet. Both apply to cleans you start from Dustboard; a routine keeps its own settings. If the robot is not reachable, the tiles are greyed out and a note says so. Quick settings: the Empty bin room, and the battery level for Non-stop clean.

## Settings

Settings is its own page with five groups.

### General
- **Connection:** who you are signed in as and which robot. **Update iRobot password** signs in again, for example after you changed the password in the iRobot app.
- **Access:** change the access code, sign out this device, and allow other devices on your network to open Dustboard (takes effect after a restart).
- **Maps:** rename a map. This also renames it at iRobot. Empty bin and presets follow the new name.
- **Language:** English or Nederlands. *Automatic* (the default) follows your browser's language list and falls back to English. The change applies at once, without reloading, and is remembered in this browser only, so each device keeps its own choice; the sign-in and setup pages have the same switch. Translated: the interface, log entries, the robot's status text, the red error card (iRobot's own error texts come in your language when iRobot has them), the names iRobot's schedule data uses (*Whole house*, *Schedule*) and browser notifications. Day and month names follow the interface language; the 12 or 24 hour clock follows your browser, and so do date order and the decimal sign when your browser speaks the same language. Names you typed yourself (rooms, maps, routines) are never translated. Not translated: this manual and the changelog, a few rare error messages (shown as the server wrote them), and everything the server sends outside the browser: desktop, ntfy, Telegram, Discord, web push and MQTT messages, including the test notification, stay English. If you leave the name empty when you add a routine, the automatic name (for example "Weekdagen 09:00") is made in the interface language and saved at iRobot, so the iRobot app shows it that way too. More languages are added by dropping one file into `dustboard/static/i18n/` (see `docs/DEVELOPING.md`).

### Notifications
- **Notifications:** desktop notifications from the computer running Dustboard (macOS or Linux, when available), the browser notification permission, and phone notifications through ntfy (a topic name; leave empty to skip).
- **Notification events:** choose which events notify (finished, stuck, error, bin missing, battery low, offline, back online, started), set quiet hours, and add Telegram or Discord. Stuck, error and bin alerts can still get through quiet hours if you allow that. The tokens and addresses are write-only: Dustboard never shows them again.
A finished clean says how much and how long. A stuck robot says in which room (a best guess from the floor plan; two floors with the same coordinates can confuse it).
Browser notifications need `https` or the address `http://localhost`; on a phone use ntfy, Telegram or push.

### Robot
- **Robot:** the Empty bin room.
- **Robot quiet hours:** the robot's own Do Not Disturb at iRobot. Dustboard's notification quiet hours are separate.
- **Rooms:** after how many days a room counts as overdue.
- **Quick clean presets:** list and delete presets.

### Integrations
Webhook, Home Assistant and the installable app: see Integrations.

### About
The version (click it in the top bar for the changelog), buttons to open this manual and the changelog, a diagnostics block for bug reports (it hides your email, robot id and codes), and **Reset**. Reset signs out of iRobot, deletes the saved password and all feature settings, and returns Dustboard to the first-run setup. It asks for your access code, and a wrong code counts toward the same limit as signing in (5 wrong tries a minute per device).

## Integrations

### Webhook
A private address for Shortcuts, NFC tags, Home Assistant buttons and other tools. Turn it on in Settings, Integrations, Webhook to get an address like `http://<computer>:8799/hook/<token>/`. Then send a **POST** to it with an action:
```
curl -X POST http://<computer>:8799/hook/<token>/dock
curl -X POST http://<computer>:8799/hook/<token>/preset/Kitchen
```
- **Actions:** start, pause, resume, stop, dock, find, or `preset/<name>`.
- **GET never does anything**, so a link preview or prefetch cannot start the robot.
- **Limits:** 12 calls a minute in total; wrong tokens are counted per caller (10 a minute).
- **Token:** it is separate from the access code. **New token** replaces it. Changing the access code also replaces it. Turn the webhook off to remove it.
- **Reach:** with the default setting Dustboard only answers on its own computer, so another device cannot reach the address. Turn on network access first.

### Home Assistant and MQTT
Dustboard can publish your robot to Home Assistant through an MQTT broker, with automatic discovery: a vacuum entity (start, pause, stop, return to base, locate), battery, last error, last clean area, bin present and robot online. Enter the broker in Settings, Integrations, Home Assistant (MQTT), use **Test connection**, then enable it. The password is write-only. Anyone who can publish to your broker can start and stop the robot, so use a broker with a username and password. See the Home Assistant guide in the project's `docs` folder for details.

### Install as an app and push notifications
On a phone or desktop browser that allows it, Dustboard can be installed like an app (Settings, Integrations). Optional Web Push sends the same notifications to the installed app. Both need `https` or `http://localhost`: on your home network use Tailscale (`tailscale serve --bg 8799`) or a reverse proxy. Push also needs the optional package: `pip install "dustboard[push]"`.

### Reaching Dustboard from anywhere
Never expose Dustboard to the open internet. Use Tailscale (free): install it on the computer running Dustboard and on your phone, then open `http://<computer name>:8799/` from anywhere. `tailscale serve --bg 8799` adds https, which also makes browser notifications and the installable app work. Another option is a reverse proxy such as Caddy with https. Run one proxy on the same computer: for the sign-in limit Dustboard identifies a visitor by the last `X-Forwarded-For` entry, the address your proxy itself saw, and ignores earlier entries a visitor could have made up.

## Security and privacy

### What is stored and where
- **Settings file:** `~/.config/dustboard/config.json` (or `DUSTBOARD_HOME`, `/data` in Docker), readable only by you. It holds your email, country, robot id, a hash of the access code and feature settings. It never holds your iRobot password.
- **iRobot password:** the macOS keychain, or a private file next to the settings when there is no keychain.
- **Menu-bar helper:** its sign-in session, only in the macOS keychain (service `dustboard-menubar`); never in a file, and never sent through a proxy. If you turn on its start at login it also writes a launchd agent file in `~/Library/LaunchAgents` and a log in the settings folder, neither with a secret.
- **Other files:** schedule backups and recorded cleaning paths, in the same folder.
- **In your browser:** the language choice and the map rotation. They are not stored on the server; the language is only passed along when the page asks for the manual, the changelog or iRobot's error text.

### What leaves your computer
Dustboard talks to iRobot's cloud (the same one the iRobot app uses) with your account. Apart from the update check (a version number request to GitHub, off until you turn it on), nothing else is contacted unless you turn on ntfy, Telegram, Discord, push or MQTT, and then only what each feature needs. Dustboard has no analytics and no telemetry.

### How access is protected
The access code is stored only as a scrypt hash. A sign-in is a signed, HttpOnly, SameSite=Strict cookie. Writes from other websites are refused. Wrong codes and wrong webhook tokens are rate-limited. First-run setup needs a code that is only printed where you started Dustboard.

### Unofficial
Dustboard is not made, endorsed or supported by iRobot. It uses iRobot's private cloud, which iRobot can change or block at any time, and iRobot's terms may not allow it. Use it on your own account and robot, at your own risk.

## Troubleshooting

### The robot shows offline or "No cloud connection"
Check that the robot is on Wi-Fi and the dock light is normal, then press Dock or wait a minute. If another Dustboard (or a script) is signed in to the same iRobot account, it kicks this one offline: close the other copy. After a restart check that only one process is running.

### Pages say "Sign in required" or I am sent to the sign-in page
Your sign-in expired or the access code changed. Sign in again. If you forgot the code, see Forgot the access code.

### The Empty bin button did not empty the bin
That is expected sometimes: it only starts a short clean, and the base empties after some finished jobs. See Empty bin.

### Room names are missing in History or "last cleaned" is empty
Cleans from before you redid a map have no room names, because room ids change with every redo. Only finished cleans on the current map count. New cleans fill it in over time.

### No time estimate appears
iRobot has no estimate for brand-new maps yet. It appears after the map has been cleaned a few times.

### Notifications do not appear
Desktop notifications need a macOS or Linux computer running Dustboard with notifications allowed. Browser notifications need `https` or `http://localhost`. On a phone use ntfy, Telegram, Discord or push. Check Settings, Notifications, the event switches and the quiet hours.

### The map shows no path or heat map
Paths are recorded only while Dustboard runs during a clean, and only for cleans it saw. A clean started while Dustboard was off has no path. The heat map needs recorded cleans on that map.

### "dustboard: command not found"
Dustboard is not installed as a command on this computer. Run it from the project folder with `.venv/bin/python -m dustboard`, or install it with `pipx install dustboard`.

### Suction or carpet boost shows "Unknown"
Right after Dustboard starts, the robot's settings can take a few seconds to arrive; Dustboard asks again by itself, so the values appear shortly. If they stay Unknown, the robot is probably offline or asleep: check the Connection detail on the dashboard.

### The page looks old after an update
Reload the page. A browser that installed Dustboard as an app may need to be closed and reopened.

## Privacy and your data

### Where your data lives
Dustboard keeps your data on the computer that runs it: your iRobot email and robot id in `config.json`, your iRobot password in the system keychain or a private file, a hash of your access code, schedule backups in `backups/`, and recorded robot paths in `trails/` (the newest 60 cleans). Floor plans, schedules and history are fetched from iRobot and held in memory. The maintainer of Dustboard receives nothing: no telemetry, no accounts, no tracking. The settings folder is `~/.config/dustboard`, or the folder in `DUSTBOARD_HOME` (`/data` in Docker). Treat it as private: floor plans and cleaning times can show when people are at home.

### Who gets data
Only iRobot (your own account, the same cloud the iRobot app uses) always. GitHub gets a request for the latest version number every four hours, which shows the computer's IP address; switch it off in Settings, About. Notification services, push, and MQTT only receive data if you turn them on: ntfy.sh, Telegram and Discord get the text of each notification, browser push services get a message, and your MQTT broker gets the robot's state. Anyone who knows your ntfy topic can read it, so use a long random one.

### Deleting your data
Settings, About, "Forget this robot and reset" removes your iRobot login, the password and all saved settings. Recorded cleaning trails and schedule backups stay in the settings folder until you delete them. To remove everything on this computer, stop Dustboard and delete the settings folder (or the Docker volume), and on a Mac the Keychain items `dustboard-irobot` and `dustboard-menubar`. Data at other services is deleted at those services: the ntfy topic, the Telegram bot or Discord webhook, push subscriptions and retained MQTT messages. The full text, including your GDPR rights and what stays English or leaves the EU, is in `PRIVACY.md` in the project.

### Sharing a robot with other people
Tell the people you live with that Dustboard is in use. Share the access code only with people who should control the robot, and change it (Settings, General) when someone should lose access. If you run Dustboard for tenants, customers or colleagues, you are responsible for their data under the GDPR.

## Limits and known issues

### What Dustboard cannot do
- It cannot empty the bin on command (see Empty bin).
- It does not support Classic robots, or more than one robot, yet.
- It cannot add a room to a map. Open the room's door and run a mapping run in the iRobot app.
- Unofficial: iRobot can change its cloud at any time.
- It does not update itself; it only tells you when an update exists (see Updating).

### Limits at a glance
- Presets: 24. Routines: 20. Webhook: 12 calls a minute.
- Sign-in: 5 wrong tries a minute per device and 30 across all devices together, sessions last 30 days.
- Non-stop clean: up to 6 resends per job, switches off after 4 hours.
- History shows 15 or 45 cleans; stats cover 7, 30 or 90 days; recorded paths keep the newest 60 cleans.
- The log shows the 20 latest events.

### Getting help
Settings, About has a diagnostics block that is safe to paste in a bug report (it hides your email, robot id and codes). The project's README and the guides in its `docs` folder go further.
