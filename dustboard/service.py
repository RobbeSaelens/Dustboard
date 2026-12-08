"""`dustboard service install|uninstall|status`: start Dustboard at login and keep it running.

macOS uses a launchd agent, Linux a systemd user service. Nothing here needs admin rights.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

from .config import home

LABEL = "io.github.robbesaelens.dustboard"
UNIT = "dustboard.service"


def command() -> list[str]:
    """Run the same Python that is running now, so pipx, venv and pip installs all work."""
    return [sys.executable, "-m", "dustboard"]


def environment(lan: bool) -> dict[str, str]:
    env = {}
    if os.environ.get("DUSTBOARD_HOME"):
        env["DUSTBOARD_HOME"] = os.environ["DUSTBOARD_HOME"]
    if lan:
        env["DUSTBOARD_HOST"] = "0.0.0.0"
    return env


def launchd_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def systemd_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "systemd" / "user" / UNIT


def render_launchd(argv: list[str], env: dict[str, str], log: Path) -> bytes:
    plist = {
        "Label": LABEL,
        "ProgramArguments": argv,
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }
    if env:
        plist["EnvironmentVariables"] = env
    return plistlib.dumps(plist)


def _quote(arg: str) -> str:
    if arg and not any(c in arg for c in ' \t"\'\\$%'):
        return arg
    return '"' + arg.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def render_systemd(argv: list[str], env: dict[str, str]) -> str:
    lines = [
        "[Unit]",
        "Description=Dustboard robot dashboard",
        "After=network-online.target",
        "Wants=network-online.target",
        "",
        "[Service]",
        *[f"Environment={_quote(f'{k}={v}')}" for k, v in env.items()],
        "ExecStart=" + " ".join(_quote(a) for a in argv),
        "Restart=always",
        "RestartSec=5",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    return "\n".join(lines)


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, check=False)


def _launchd_domain() -> str:
    return f"gui/{os.getuid()}"


def install(lan: bool = False, run=_run) -> str:
    argv, env = command(), environment(lan)
    if sys.platform == "darwin":
        path = launchd_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        home().mkdir(parents=True, exist_ok=True)
        path.write_bytes(render_launchd(argv, env, home() / "dustboard.log"))
        run(["launchctl", "bootout", f"{_launchd_domain()}/{LABEL}"])  # replace an older copy; fine if none
        done = run(["launchctl", "bootstrap", _launchd_domain(), str(path)])
        if done.returncode:
            raise SystemExit(f"launchctl could not start it: {(done.stderr or done.stdout).strip()}")
        return (
            "Installed. Dustboard now starts when you log in and restarts if it stops.\n"
            f"Service file: {path}\nLog: {home() / 'dustboard.log'}"
        )
    if sys.platform.startswith("linux"):
        path = systemd_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_systemd(argv, env))
        for step in (["daemon-reload"], ["enable", "--now", UNIT]):
            done = run(["systemctl", "--user", *step])
            if done.returncode:
                raise SystemExit(f"systemctl --user {' '.join(step)} failed: {(done.stderr or done.stdout).strip()}")
        return (
            "Installed. Dustboard now starts when you log in and restarts if it stops.\n"
            f"Service file: {path}\nLog: journalctl --user -u dustboard\n"
            "To also start at boot without logging in, run once:  sudo loginctl enable-linger $USER"
        )
    raise SystemExit("`dustboard service` works on macOS and Linux. On Windows, use Docker or Task Scheduler.")


def uninstall(run=_run) -> str:
    if sys.platform == "darwin":
        path = launchd_path()
        run(["launchctl", "bootout", f"{_launchd_domain()}/{LABEL}"])
    elif sys.platform.startswith("linux"):
        path = systemd_path()
        run(["systemctl", "--user", "disable", "--now", UNIT])
    else:
        raise SystemExit("`dustboard service` works on macOS and Linux.")
    if not path.exists():
        return "Nothing to remove: the service was not installed."
    path.unlink()
    if sys.platform.startswith("linux"):
        run(["systemctl", "--user", "daemon-reload"])
    return "Removed. Dustboard no longer starts by itself. Your settings are untouched."


def status(run=_run) -> str:
    if sys.platform == "darwin":
        path, check = launchd_path(), ["launchctl", "print", f"{_launchd_domain()}/{LABEL}"]
    elif sys.platform.startswith("linux"):
        path, check = systemd_path(), ["systemctl", "--user", "is-active", UNIT]
    else:
        raise SystemExit("`dustboard service` works on macOS and Linux.")
    if not path.exists():
        return "Not installed. Run `dustboard service install`."
    running = run(check).returncode == 0
    return ("Installed and running." if running else "Installed, but not running right now.") + f"\nService file: {path}"
