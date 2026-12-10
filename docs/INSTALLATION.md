# Installation

Every method below is documented in the in-app manual and used by the maintainer or built by the project's CI. Where a method has not been run on real hardware yet, it says so.

## Requirements

- An iRobot **Prime / V4** robot and an iRobot account with a password (see [COMPATIBILITY.md](COMPATIBILITY.md)).
- Python **3.11 or newer** for pipx, pip and the project folder. Docker needs no Python.
- A computer that stays on while you want the dashboard. It needs internet (Dustboard talks to iRobot's cloud) but no open ports to the internet.
- **Only one Dustboard may be signed in to the same iRobot account at a time.** Stop any other copy first.

## Docker and Docker Compose

Status: the image is built and published by the release pipeline for amd64 and arm64 (`ghcr.io/robbesaelens/dustboard`). Not yet reported from a real NAS or Pi.

```bash
docker compose up -d               # uses the published image; add --build to build from the project folder
docker compose logs dustboard      # shows the setup code
```

The [docker-compose.yml](https://github.com/RobbeSaelens/Dustboard/blob/main/docker-compose.yml) publishes port 8799 and keeps settings in the `dustboard-data` volume (`/data`, set by `DUSTBOARD_HOME`). Open `http://localhost:8799/` or the machine's address.

## pipx (Mac or Linux)

Status: used daily on macOS.

```bash
pipx install dustboard
dustboard
```

Settings live in `~/.config/dustboard` (change it with `DUSTBOARD_HOME`).

## pip or the project folder

```bash
git clone https://github.com/RobbeSaelens/Dustboard.git
cd Dustboard
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/python -m dustboard
```

`pip install dustboard` also works inside a virtual environment of your own.

## Raspberry Pi

Status: the script and the steps exist and use the same pipx and service code as the Mac, but have **not yet been run on a real Pi**. Please report how it went.

On the Pi (Raspberry Pi OS Bookworm or newer has Python 3.11):

```bash
curl -fsSL https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/install_pi.sh | bash
```

It installs Dustboard with pipx, enables linger and installs a user service that starts at boot and restarts if it stops. Read the [script](https://github.com/RobbeSaelens/Dustboard/blob/main/install_pi.sh) first if you like. Then open `http://<hostname>.local:8799/` and follow the setup wizard; the setup code is in `journalctl --user -u dustboard -n 20`.

## First start

With no saved settings Dustboard starts in setup mode, prints a one-time **setup code** and shows the setup wizard (see [QUICKSTART.md](QUICKSTART.md)). The code proves you are the person who installed it, so nobody else on your network can claim a fresh install.

## Configuration and environment variables

| Variable | Meaning | Default |
|---|---|---|
| `DUSTBOARD_HOME` | Folder for settings, backups and recorded paths | `~/.config/dustboard` (`/data` in Docker) |
| `DUSTBOARD_HOST` | Address it listens on | `127.0.0.1` (this computer only) |
| `DUSTBOARD_PORT` | Port | `8799` |

Everything else is set in the app under Settings. Settings never contain your iRobot password: it goes in the macOS Keychain, or in a private file (`password`, mode 600) next to the settings when there is no keychain.

## Reaching it from your phone

By default only the computer it runs on can open it. Turn on "other devices on my network" in Settings and restart, start it with `DUSTBOARD_HOST=0.0.0.0 dustboard`, or install the service with `dustboard service install --lan`. Anyone on your Wi-Fi can then reach the sign-in page, so keep the access code private. For use away from home, see "Reach it from anywhere with Tailscale" in the [README](https://github.com/RobbeSaelens/Dustboard#reach-it-from-anywhere-with-tailscale).

## Start at login

```bash
dustboard service install          # launchd on a Mac, a systemd user service on Linux
dustboard service status
dustboard service uninstall        # removes the service, keeps your settings
```

On Linux run `sudo loginctl enable-linger $USER` once to start at boot without logging in.

## Updating

| Installed with | Command |
|---|---|
| Docker | `docker compose pull && docker compose up -d` |
| pipx | `pipx upgrade dustboard`, then restart (below) |
| Project folder | `git pull && .venv/bin/pip install .`, then restart |
| pip | `pip install --upgrade dustboard`, then restart |

A running Dustboard keeps the old code until it restarts. From 0.6.6 on, Settings, About shows a **Restart now** button once the new files are installed. To restart by hand: `launchctl kickstart -k gui/$(id -u)/io.github.robbesaelens.dustboard` (Mac) or `systemctl --user restart dustboard` (Linux).

Dustboard can tell you when a new version is out (Settings, About; off until you turn it on). It never installs anything by itself.

## Uninstalling

1. Stop it: `dustboard service uninstall` (if you installed the service), or `docker compose down` for Docker, or quit the terminal it runs in.
2. Remove the program: `pipx uninstall dustboard`, or `pip uninstall dustboard`, or delete the project folder.
3. Remove your data (optional): in the app, Settings, About, "Forget this robot and reset" first, then delete the settings folder (`~/.config/dustboard`) or, for Docker, `docker compose down -v`. On a Mac also delete the Keychain items `dustboard-irobot` and `dustboard-menubar` in Keychain Access.
