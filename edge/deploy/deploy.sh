#!/usr/bin/env bash
set -euo pipefail
HOST="${1:-pi@raspberrypi.local}"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
ssh "$HOST" 'sudo install -d -o $(id -un) /opt/firepoint/src/firepoint_eo /opt/firepoint/edge'
rsync -a --delete --exclude __pycache__ "$ROOT/firepoint/edge/src/firepoint_edge" "$ROOT/firepoint/edge/deploy" "$HOST:/opt/firepoint/edge/"
rsync -a "$ROOT/firepoint/src/firepoint_eo/__init__.py" "$ROOT/firepoint/src/firepoint_eo/contract.py" "$HOST:/opt/firepoint/src/firepoint_eo/"
ssh "$HOST" 'bash /opt/firepoint/edge/deploy/install.sh'
