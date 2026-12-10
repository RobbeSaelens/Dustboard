# Quick start

From nothing to a running dashboard in about ten minutes. You do not need to know how Dustboard works inside.

## Just looking?

No robot needed: `pipx install dustboard`, then `dustboard --demo`, and open `http://127.0.0.1:8800/`. It is the real dashboard with a simulated robot and made-up data; nothing is sent to iRobot.

## Before you start

- An iRobot **Prime / V4** robot. Older "Classic" robots are not supported yet. Only one model has been tested so far; see [COMPATIBILITY.md](COMPATIBILITY.md).
- An iRobot account **with a password**. If you sign in to the iRobot app with Apple or Google, first set a password for the account in the iRobot app.
- A computer that stays on: a Mac or Linux machine, a Raspberry Pi, or a server with Docker.
- Only **one** Dustboard may be signed in to the same iRobot account at a time. A second copy kicks the first offline.

## 1. Install it (pick one)

**Docker** (NAS, server, Raspberry Pi). Save the [docker-compose.yml](https://github.com/RobbeSaelens/Dustboard/blob/main/docker-compose.yml) from the project, then:

```bash
docker compose up -d
docker compose logs dustboard
```

**pipx** (Mac or Linux, Python 3.11 or newer):

```bash
pipx install dustboard
dustboard
```

**Raspberry Pi** (Raspberry Pi OS Bookworm or newer):

```bash
curl -fsSL https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/install_pi.sh | bash
```

More detail, updating and uninstalling: [INSTALLATION.md](INSTALLATION.md).

## 2. Open it

Open `http://localhost:8799/` on the same computer, or `http://<the computer's name or address>:8799/` from another device. The Raspberry Pi script listens on the network by default; for the other methods, see "Reaching it from your phone" in [INSTALLATION.md](INSTALLATION.md).

## 3. Follow the setup wizard

1. Enter the **setup code**. Dustboard prints it where you started it (the terminal, `docker compose logs dustboard`, or `journalctl --user -u dustboard -n 20` on a Pi).
2. Sign in with your iRobot email and password and pick your country. The password stays on this computer.
3. Choose your robot. Models Dustboard does not support yet are greyed out.
4. Choose an **access code** (8 or more characters). You use it to sign in to Dustboard from now on.

## 4. Use it

You land on the dashboard: status, rooms, and the quick controls. Open the map from the top bar, the schedule and statistics from their pages, and the book icon for the full manual.

## If something goes wrong

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md). If your robot works (or does not), please tell us which model it is: [COMPATIBILITY.md](COMPATIBILITY.md#report-your-robot).
