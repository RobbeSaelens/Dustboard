#!/usr/bin/env bash
# Install Dustboard from PyPI on a Raspberry Pi (or any Debian/Ubuntu computer) and keep it running.
# Run it as your normal user, not as root (it uses sudo only where it must):
#   curl -fsSL https://raw.githubusercontent.com/RobbeSaelens/Dustboard/main/install_pi.sh | bash
# Update later with:  pipx upgrade dustboard && systemctl --user restart dustboard
set -euo pipefail

if [ "$(id -u)" = 0 ]; then
  echo "Run this as your normal user, not as root." >&2
  exit 1
fi

sudo apt-get update
sudo apt-get install -y python3 python3-venv pipx

# Dustboard needs Python 3.11 or newer (Raspberry Pi OS Bookworm has it).
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "Dustboard needs Python 3.11 or newer; this system has $(python3 --version 2>&1)." >&2
  echo "Use Raspberry Pi OS Bookworm or newer, or run Dustboard with Docker instead." >&2
  exit 1
fi

pipx ensurepath >/dev/null 2>&1 || true
export PATH="$HOME/.local/bin:$PATH"

# Settings (and your iRobot password) live in ~/.config/dustboard, outside the package.
pipx install --force dustboard

if [ "${DUSTBOARD_SKIP_SERVICE:-}" = "1" ]; then
  echo "Installed Dustboard $(dustboard --version). Skipped the service step."
  exit 0
fi

# A user service needs the user manager to keep running after you log out (and to start at boot).
sudo loginctl enable-linger "$USER"
# Listens on the whole network so your phone can reach it; starts at boot and restarts if it stops.
dustboard service install --lan

echo
echo "Installed and started. Next:"
echo "  1. journalctl --user -u dustboard -n 20       (shows the first-run setup code)"
echo "  2. Open http://$(hostname).local:8799/ on your phone or computer and follow the setup."
