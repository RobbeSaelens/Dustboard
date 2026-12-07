"""One-time setup: log in to your iRobot account and save the login locally.

Run it yourself in a terminal:

    cd ~/projects/dustboard
    .venv/bin/python setup_login.py

- Your email and country go into config.json (this folder).
- Your password goes into the macOS Keychain (service "dustboard-irobot"),
  never into a file.
- It then reads the robot's current state and settings (read-only, the robot
  does not move) and writes them to probe.json so the app can be tuned to
  your exact model.
"""

import asyncio
import getpass
import json
import sys
from pathlib import Path

import aiohttp
from creds import get_password, set_password
from roombapy_prime import CloudAccount

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
PROBE = HERE / "probe.json"
KEYCHAIN_SERVICE = "dustboard-irobot"


def _reported(payload):
    if not isinstance(payload, dict):
        return payload
    return payload.get("state", {}).get("reported", payload)


async def main() -> None:
    cfg = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    email = input(f"iRobot account email [{cfg.get('email', '')}]: ").strip() or cfg.get("email", "")
    country = (input(f"Country code [{cfg.get('country', 'BE')}]: ").strip() or cfg.get("country", "BE")).upper()
    password = get_password(email) if email else None
    if password and input("Use the saved password? [Y/n]: ").strip().lower() in ("", "y", "yes"):
        pass
    else:
        password = getpass.getpass("iRobot account password (not shown): ")
    if not email or not password:
        sys.exit("Email and password are required.")

    print("Logging in to iRobot cloud...")
    async with aiohttp.ClientSession() as session:
        account = await CloudAccount.login(session, email, password, country)
        where = set_password(email, password)
        print(f"Password saved in {where}.")

        robots = account.robots
        print(f"Login OK. Robots on this account: {len(robots)}")
        for blid, entry in robots.items():
            print(f"  {blid}  {entry}")

        blid = cfg.get("blid") or account.login_result.primary_blid()
        CONFIG.write_text(json.dumps({**cfg, "email": email, "country": country, "blid": blid}, indent=2))  # keeps token and other settings
        print(f"Saved config.json (robot {blid}).")

        probe: dict = {"blid": blid, "robots": {b: repr(e) for b, e in robots.items()}}
        robot = await account.prime_robot(blid)
        await robot.connect()
        try:
            print("Connected to your robot via iRobot cloud. Reading state (robot will not move)...")
            for name, call in (
                ("state", robot.get_state),
                ("settings", robot.get_settings),
                ("currentstate", lambda: robot.get_named_shadow("ro-currentstate")),
            ):
                try:
                    resp = await call()
                    probe[name] = _reported(resp.payload)
                    print(f"  {name}: OK")
                except Exception as exc:  # keep going, record what failed
                    probe[name] = f"ERROR: {type(exc).__name__}: {exc}"
                    print(f"  {name}: {probe[name]}")
        finally:
            await robot.disconnect()

    PROBE.write_text(json.dumps(probe, indent=2, default=str))
    print(f"\nDone. Wrote {PROBE.name}. Tell Claude it's finished.")


if __name__ == "__main__":
    asyncio.run(main())
