# Troubleshooting

Every answer here comes from the in-app manual or from the code. If yours is not listed, open an [installation problem](https://github.com/RobbeSaelens/Dustboard/issues/new?template=install_problem.yml) or a [bug report](https://github.com/RobbeSaelens/Dustboard/issues/new?template=bug_report.yml). **Never paste your iRobot password, access code, setup code or webhook token** into an issue, and remove your robot id from logs.

Where the logs are: Docker, `docker compose logs dustboard`. Linux service, `journalctl --user -u dustboard`. Mac service, `dustboard.log` in `~/.config/dustboard`.

## Starting and installing

**`dustboard: command not found`**: it is not installed as a command here. Run `pipx install dustboard`, or from the project folder `.venv/bin/python -m dustboard`. After `pipx install` you may need to open a new terminal (`pipx ensurepath`).

**The Pi installer says it needs Python 3.11 or newer**: use Raspberry Pi OS Bookworm or newer, or run Dustboard with Docker.

**I cannot find the setup code**: it is printed where Dustboard started (terminal, container log or `journalctl --user -u dustboard -n 20`). It is new on every start while setup is not finished.

**The page does not open from my phone**: by default Dustboard only answers on the computer it runs on. See "Reaching it from your phone" in [INSTALLATION.md](INSTALLATION.md).

**The page looks old after an update**: reload it. A browser that installed Dustboard as an app may need to be closed and reopened. Also restart Dustboard itself: the old code keeps running until you do (Settings, About has a Restart now button from 0.6.6).

## Signing in and authentication

**"Sign in required" or I land on the sign-in page**: the sign-in expired (30 days) or the access code changed. Sign in again.

**Too many wrong tries**: wrong codes are limited to 5 a minute per device and 30 in total. Wait a minute.

**I forgot the access code**: run `dustboard reset-code` where Dustboard is installed (`--generate` makes a random one; Docker: `docker compose exec dustboard dustboard reset-code`). It signs out all devices.

**The iRobot sign-in in the wizard fails**: use your iRobot email and **password**. If you only ever used Apple or Google sign-in, set a password for the account in the iRobot app first. If iRobot rate-limits sign-ins, wait before trying again.

## The robot

**The robot shows offline or "No cloud connection"**: check that the robot is on Wi-Fi and the dock light is normal, then press Dock or wait a minute. If another Dustboard (or a script) is signed in to the same iRobot account it kicks this one offline: close the other copy, and after a restart check that only one process runs.

**My robot is greyed out in the wizard, or "This robot model is not supported yet"**: Dustboard supports Prime / V4 robots only. Older "Classic" robots are not supported yet. See [COMPATIBILITY.md](COMPATIBILITY.md).

**Suction or carpet boost shows "Unknown"**: right after start the robot's settings can take a few seconds to arrive. If they stay Unknown, the robot is probably offline or asleep; check the Connection detail on the dashboard.

## Maps and history

**The map shows no path or heat map**: paths are recorded only while Dustboard runs during a clean, and only for cleans it saw. A clean started while Dustboard was off has no path. The heat map needs recorded cleans on that map.

**Room names are missing in History, or "last cleaned" is empty**: cleans from before you redid a map have no room names, because room ids change with every redo. Only finished cleans on the current map count.

**No time estimate**: iRobot has no estimate for brand-new maps yet. It appears after the map has been cleaned a few times.

**The Empty bin button did not empty the bin**: it only starts a short clean, and the base empties after some finished jobs.

## Notifications

Desktop notifications need a macOS or Linux computer running Dustboard with notifications allowed. Browser notifications need `https` or `http://localhost`. On a phone use ntfy, Telegram, Discord or push. Check Settings, Notifications, the event switches and the quiet hours.

## Docker

- No setup code: `docker compose logs dustboard`.
- Settings vanished after recreating the container: they live in the `dustboard-data` volume; `docker compose down -v` deletes it.
- Reaching a service on the same machine from the container (for example an MQTT broker): `localhost` inside the container is the container itself; use the machine's real address.
- Update: `docker compose pull && docker compose up -d`.

## MQTT and Home Assistant

See [HOME_ASSISTANT.md](HOME_ASSISTANT.md) for setup. If it does not work:

- **Test connection says "Not authorized"**: wrong username or password.
- **"Could not reach host:port"**: wrong address or port, or the broker is off or blocked by a firewall. In Docker use the broker's real address, not `localhost`.
- **Connected, but nothing in Home Assistant**: the Discovery prefix must match the one in Home Assistant's MQTT integration (default `homeassistant`).
- **Entities unavailable**: Home Assistant shows them unavailable while Dustboard is not running. Only start, pause, stop, return to dock and locate work over MQTT; room cleaning and schedules do not.
