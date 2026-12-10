# Compatibility

This page only lists what has been shown to work. "Untested" means nobody has reported it yet, not that it fails.

## Robots

| Robot | Status | Notes |
|---|---|---|
| Prime / V4, SKU Y351040 | **Works** | The maintainer's robot, used every day. All features were developed on it. |
| Other Prime / V4 robots | **Untested** | The setup wizard accepts the Prime family, so it may work. Please report. |
| Older "Classic" robots | **Not supported yet** | The setup wizard greys them out. |

Firmware: the project does not record firmware versions yet. Newer firmware turned local control off, which is why Dustboard uses iRobot's cloud (through the [roombapy-prime](https://github.com/johnnyh1975/roombapy-prime) library).

## Where it runs

| Platform | Status |
|---|---|
| macOS with pipx and a login service | Works (daily use) |
| Docker image (amd64, arm64) | Built and published by CI; not yet reported from real hardware |
| Raspberry Pi with `install_pi.sh` | Script exists; **not yet run on a real Pi** |
| Linux with pipx | Same code as macOS; not yet reported |
| Windows | Not supported (use Docker) |

Python 3.11 or newer. CI tests 3.11 and 3.13; the Docker image uses 3.15.

## Known limitations

- One Dustboard per iRobot account at a time.
- Dustboard uses iRobot's private cloud. iRobot can change or block it at any time, and its terms may not allow this use.
- It cannot add a room to a map. Use the iRobot app for mapping runs.
- Home Assistant over MQTT offers vacuum control (start, pause, stop, dock, locate) and a few sensors; not room cleaning or schedules.

The full list is in the manual (Limits and known issues).

## Report your robot

Reports from other robots are the most useful thing you can give this project, whether it works or not. Open a [robot compatibility report](https://github.com/RobbeSaelens/Dustboard/issues/new?template=compatibility_report.yml).

You need to share only: the robot's name and SKU (shown under the robot's details in the iRobot app), the firmware version if the app shows it, your Dustboard version, how you installed it, what computer it runs on, and which features work. **Do not share your iRobot password, access code, setup code, tokens, robot id (BLID), serial number, email address or floor plan.**
