#!/usr/bin/env bash
# Run once on the Raspberry Pi, inside the copied dustboard folder:  ./install_pi.sh
set -euo pipefail
cd "$(dirname "$0")"

sudo apt-get update
sudo apt-get install -y python3-venv python3-pip
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

# Start on boot, restart if it ever stops.
sudo tee /etc/systemd/system/dustboard.service >/dev/null <<UNIT
[Unit]
Description=Dustboard robot control
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
ExecStart=$PWD/.venv/bin/python app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable dustboard

echo
echo "Installed. Next:"
echo "  1. .venv/bin/python setup_login.py     (you type your iRobot login)"
echo "  2. sudo systemctl start dustboard"
echo "  3. journalctl -u dustboard -f            (watch it start; Ctrl+C to leave)"
