#!/usr/bin/env bash
set -euo pipefail
sudo apt-get install -y -qq python3-opencv python3-numpy >/dev/null
id firepoint >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin firepoint
sudo install -d -m 0755 /etc/firepoint-edge
[ -f /etc/firepoint-edge/edge.toml ] || sudo install -m 0644 /opt/firepoint/edge/deploy/edge.example.toml /etc/firepoint-edge/edge.toml
[ -f /etc/firepoint-edge/secrets.env ] || { sudo install -m 0600 /dev/null /etc/firepoint-edge/secrets.env; }
sudo install -m 0644 /opt/firepoint/edge/deploy/firepoint-edge.service /etc/systemd/system/firepoint-edge.service
sudo systemctl daemon-reload
sudo systemctl enable --now firepoint-edge
sudo systemctl restart firepoint-edge
sleep 3
systemctl --no-pager --lines=5 status firepoint-edge || true
curl -fsS http://127.0.0.1:8090/healthz && echo
