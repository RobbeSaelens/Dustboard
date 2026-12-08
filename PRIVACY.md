# Privacy and data protection

Dustboard is software you run yourself, on your own computer, Raspberry Pi or server. This page says what data it handles, where
that data lives, who else receives any of it, and how to delete it. It is written for people who install Dustboard and for anyone
who wants to check it against the GDPR (the EU data protection law). It is not legal advice.

## The short version

- **The maintainer receives nothing.** No telemetry, no analytics, no crash reports, no accounts, no advertising, no tracking
  cookies. Your data stays on the computer that runs Dustboard.
- **Dustboard talks to iRobot's cloud with your own iRobot account**, the same cloud the iRobot app uses. That is how it works.
- **Everything else is off unless you turn it on**, including the update check: if you switch it on in Settings, About,
  Dustboard asks GitHub once every four hours whether a newer version exists (see below).
- **You can delete everything yourself** (see "Deleting your data").

## Who is responsible for the data

- **For a private home**, you run Dustboard for yourself and your household. The GDPR does not apply to purely personal or
  household use (Article 2(2)(c)), and you are the only one who holds the data.
- **If you run Dustboard for other people** (tenants, customers, employees, a shared office), you decide why and how their data is
  used, so you are the controller and have the GDPR duties: tell them, keep it secure, answer their requests, and sign a data
  processing agreement with any service you connect (see "Who else receives data").
- **The maintainer of this project** does not collect or store your data, so is neither your controller nor your processor. This
  page is the information the project publishes about its own software. For problems with the software, use the issue tracker;
  for security problems, the private vulnerability report described in [SECURITY.md](SECURITY.md).

## What Dustboard handles and where it is stored

The settings folder is `~/.config/dustboard` (or the folder named in `DUSTBOARD_HOME`; `/data` in Docker).

| Data | Where | Notes |
|---|---|---|
| iRobot email, country, robot id (BLID), robot name and model | `config.json` (mode 600) | Needed to sign in to your iRobot account and find the robot. |
| iRobot password | macOS Keychain, or a private file `password` (mode 600) | Never in `config.json`. Sent only to iRobot. |
| Access code (as a scrypt hash), session key | `config.json` | The code itself is never stored. |
| Floor plans, room and map names, schedules, cleaning history | Fetched from iRobot, held in memory | Shown in the app. Not written to disk, except as below. |
| Schedule backups | `backups/` | A copy is written before every schedule change. Kept until you delete them. |
| Robot paths (where it drove, with times) | `trails/` | The newest 60 cleans are kept, then older ones are deleted. |
| Log of events | `dustboard.log` for the service, or the terminal / `docker logs` | Contains events such as "Cleaning finished". It is not rotated by Dustboard. |
| Optional integrations | `config.json` | ntfy topic, Telegram bot token and chat id, Discord webhook, MQTT broker and login, web push keys and subscriptions, webhook token. Only if you set them up. |
| Browser | `dustboard_session` cookie (30 days), language and view choices in local storage, a cache of the app's static files | The cookie keeps you signed in and is strictly necessary. No third-party cookies. |

This is personal data. A floor plan, room names and the times the robot runs can show when people are at home. Treat the settings
folder like any other private file: do not share it, post it, or commit it to a repository.

## Who else receives data

Only the services below, and only as described.

| Service | When | What it receives |
|---|---|---|
| **iRobot** (the cloud you already use) | Always | Your email and password to sign in; commands; the robot's state. iRobot's own privacy policy applies. Dustboard is not made or approved by iRobot, and using the cloud this way may not be allowed by iRobot's terms (see the README). |
| **GitHub** | Only if you turn on the update check (every 4 hours) | A request for the latest release number. GitHub sees the IP address of the computer. No personal data and no robot data are sent. Off by default; switch on or off in Settings, About. |
| **ntfy.sh** | Only if you set a topic | The text of each notification (for example room names and results). Anyone who knows the topic name can read it, so choose a long random one. |
| **Telegram, Discord** | Only if you add them | The text of each notification. |
| **Browser push services** (Google, Mozilla, Apple, Microsoft) | Only if you turn on push | A notification message and the browser's push address. |
| **Your MQTT broker / Home Assistant** | Only if you set it up | Robot state, battery and map-derived values, and your broker login. Use TLS if the broker is not on a trusted network. |
| **PyPI, GitHub, the Docker registry** | When you install or update | The usual download request, under their own policies. |

Some of these providers are outside the EU (iRobot, GitHub, Telegram, Discord and the push services have servers in the United
States and elsewhere). Using them is your choice, and each provider's own transfer safeguards apply.

## What Dustboard does not do

It does not send usage statistics, it does not phone home to the maintainer, it has no user accounts of its own, it does not load
fonts, scripts or images from other websites, and it does not put your data in logs sent anywhere.

## Your rights

Under the GDPR you may ask a controller for access to your data, correction, erasure, restriction, portability, and you may object.
Because Dustboard keeps your data only on your own computer, you can exercise these yourself by looking at, changing or deleting
the files above. Requests about data held by iRobot, GitHub, ntfy, Telegram, Discord or a push service go to that provider. If
you run Dustboard for other people, their requests go to you. You may complain to your national data protection authority (in
Belgium: the Gegevensbeschermingsautoriteit / Autorité de protection des données).

## Deleting your data

- **Forget the robot:** Settings, About, "Forget this robot and reset". This removes your iRobot login, the password and all
  saved settings, and returns Dustboard to setup.
- **Everything on this computer:** stop Dustboard, then delete the settings folder (`~/.config/dustboard`, or the Docker volume with
  `docker volume rm dustboard-data`). On a Mac also delete the Keychain items `dustboard-irobot` and `dustboard-menubar` in
  Keychain Access.
- **At other services:** delete the ntfy topic's messages with ntfy, remove the bot or webhook in Telegram or Discord, turn push
  off in Dustboard, and remove retained messages on your MQTT broker.
- **At iRobot:** delete your robot's data or account in the iRobot app.

## Other people in the home

Cleaning times and floor plans can reveal who is at home and when. Tell the people you live with that Dustboard is in use, share the
access code only with people who should control the robot, and change the code (Settings, General) when someone should lose access.

## Security

Passwords and secrets are stored in the Keychain or in files only you can read; the access code is hashed; sessions use signed
cookies; Dustboard listens only on the computer itself unless you turn on network access. Plain HTTP on a home network can be read
by others on that network: for anything beyond your own Wi-Fi use https (for example Tailscale). Details and how to report a
problem: [SECURITY.md](SECURITY.md).

## Changes

This page changes with the software. The in-app manual (Privacy and your data) has the same short version for the version you run.
Last updated: December 2026, for Dustboard 0.6.x.
