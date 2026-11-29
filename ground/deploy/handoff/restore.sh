#!/usr/bin/env bash
set -euo pipefail

SNAP="${1:?usage: restore.sh <snapshot dir or .tar.gz>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
GROUND="$(cd "$HERE/../.." && pwd)"
ROOT="$(cd "$GROUND/.." && pwd)"
DC=(docker compose --project-directory "$GROUND" -f "$GROUND/compose.yaml")

if [[ "$SNAP" == *.tar.gz ]]; then
  TMP="$(mktemp -d)"
  tar -xzf "$SNAP" -C "$TMP"
  SNAP="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)"
fi
(cd "$SNAP" && shasum -a 256 -c SHA256SUMS --quiet) || { echo "checksum mismatch: snapshot is damaged" >&2; exit 1; }

echo "1/6 postgres: start and recreate the database"
"${DC[@]}" up -d --wait postgres
"${DC[@]}" stop api worker caddy 2>/dev/null || true
"${DC[@]}" exec -T postgres psql -U firepoint -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS firepoint WITH (FORCE)" -c "CREATE DATABASE firepoint TEMPLATE template0"

echo "2/6 postgres: schema, sanitized devices, data, constraints"
"${DC[@]}" exec -T postgres pg_restore -U firepoint -d firepoint --no-owner --no-privileges --section=pre-data <"$SNAP/firepoint.pgdump"
"${DC[@]}" exec -T postgres psql -U firepoint -d firepoint -v ON_ERROR_STOP=1 -c "COPY devices (device_id, label, token_hash, created_at, revoked_at, last_seen_at, last_ip) FROM STDIN WITH (FORMAT csv, HEADER true)" <"$SNAP/devices.sanitized.csv"
"${DC[@]}" exec -T postgres pg_restore -U firepoint -d firepoint --no-owner --no-privileges --section=data --disable-triggers <"$SNAP/firepoint.pgdump"
"${DC[@]}" exec -T postgres pg_restore -U firepoint -d firepoint --no-owner --no-privileges --section=post-data <"$SNAP/firepoint.pgdump"

echo "3/6 bootstrap: migrations (no-op if current), bucket, stream"
"${DC[@]}" up -d --wait s3 nats
"${DC[@]}" run --rm -T bootstrap

echo "4/6 s3: upload objects with their keys"
UPLOAD_PY=$(cat <<'PY'
import sys, tarfile
import boto3
from firepoint_ground.settings import get_settings
s = get_settings()
c = boto3.client("s3", endpoint_url=s.s3_endpoint, region_name=s.s3_region,
                 aws_access_key_id=s.s3_access_key.get_secret_value(), aws_secret_access_key=s.s3_secret_key.get_secret_value())
n = 0
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as tar:
    for m in tar:
        if not m.isfile():
            continue
        key = m.name.removeprefix("./")
        ct = m.pax_headers.get("FP.content_type", "application/octet-stream")
        c.put_object(Bucket=s.s3_bucket, Key=key, Body=tar.extractfile(m).read(), ContentType=ct)
        n += 1
print(f"uploaded {n} objects")
PY
)
"${DC[@]}" run --rm -T --entrypoint python api -c "$UPLOAD_PY" <"$SNAP/s3.tar"

echo "5/6 inputs: Sentinel cache, screen runs, thermal clips -> data/firepoint (existing files are kept)"
mkdir -p "$ROOT/data/firepoint"
for d in "$SNAP"/inputs/*; do
  [ -d "$d" ] && rsync -a --ignore-existing "$d" "$ROOT/data/firepoint/"
done

echo "6/6 start the stack"
"${DC[@]}" up -d
cat "$SNAP/db_counts.json"; echo
cat <<'TXT'
done. Devices were restored WITHOUT their token hashes (revoked). Re-issue one per Pi:
  docker compose run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig"
and put the printed token into /etc/firepoint-edge/secrets.env on the Pi (FIREPOINT_EDGE_TOKEN=...),
then set `server` in /etc/firepoint-edge/edge.toml to this machine's LAN IP and `sudo systemctl restart firepoint-edge`.
Offline EO replay (no downloads, from the repository root):  .venv/bin/firepoint-eo --offline screen configs/cases/<case>.toml
TXT
