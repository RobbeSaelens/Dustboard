#!/usr/bin/env bash
# Run once on a Raspberry Pi (or any Debian/Ubuntu box), inside the Dustboard folder:  ./install_pi.sh
set -euo pipefail
cd "$(dirname "$0")"

sudo apt-get update
sudo apt-get install -y python3-venv python3-pip
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install .

# Start on boot, restart if it ever stops. It listens on the whole network so your phone can reach it.
# Settings (and your iRobot password) live in ~/.config/dustboard.
sudo tee /etc/systemd/system/dustboard.service >/dev/null <<UNIT
[Unit]
Description=Dustboard robot dashboard
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
Environment=DUSTBOARD_HOST=0.0.0.0
ExecStart=$PWD/.venv/bin/dustboard
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now dustboard

echo
echo "Installed and started. Next:"
echo "  1. journalctl -u dustboard -n 20       (shows the first-run setup code)"
echo "  2. Open http://$(hostname).local:8799/ on your phone or computer and follow the setup."
