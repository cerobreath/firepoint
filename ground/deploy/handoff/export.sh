#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
GROUND="$(cd "$HERE/../.." && pwd)"
ROOT="$(cd "$GROUND/../.." && pwd)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_BASE="${1:-$ROOT/data/firepoint/handoff}"
OUT="$OUT_BASE/firepoint-ground-$STAMP"
DC=(docker compose --project-directory "$GROUND" -f "$GROUND/compose.yaml")

mkdir -p "$OUT/inputs"
echo "-> $OUT"

"${DC[@]}" exec -T postgres pg_dump -U firepoint -d firepoint -Fc --no-owner --no-privileges \
  --exclude-table-data=devices --exclude-table-data=event_outbox >"$OUT/firepoint.pgdump"
"${DC[@]}" exec -T postgres psql -U firepoint -d firepoint -v ON_ERROR_STOP=1 -Atc \
  "COPY (SELECT device_id, label, '!reissue' AS token_hash, created_at, now() AS revoked_at, last_seen_at, NULL::inet AS last_ip FROM devices ORDER BY device_id) TO STDOUT WITH (FORMAT csv, HEADER true)" \
  >"$OUT/devices.sanitized.csv"
"${DC[@]}" exec -T postgres psql -U firepoint -d firepoint -Atc \
  "SELECT json_build_object(
     'evidence', (SELECT count(*) FROM evidence),
     'evidence_device', (SELECT count(*) FROM evidence WHERE source LIKE 'device:%'),
     'evidence_screen', (SELECT count(*) FROM evidence WHERE source LIKE 'screen:%'),
     'candidates_active', (SELECT count(*) FROM candidates WHERE active),
     'review_actions', (SELECT count(*) FROM review_actions),
     'screen_imports', (SELECT count(*) FROM screen_imports),
     'devices', (SELECT count(*) FROM devices),
     'migrations', (SELECT count(*) FROM schema_migrations))" >"$OUT/db_counts.json"

"${DC[@]}" exec -T api python - >"$OUT/s3.tar" <<'PY'
import io, sys, tarfile
import boto3
from firepoint_ground.settings import get_settings
s = get_settings()
c = boto3.client("s3", endpoint_url=s.s3_endpoint, region_name=s.s3_region,
                 aws_access_key_id=s.s3_access_key.get_secret_value(), aws_secret_access_key=s.s3_secret_key.get_secret_value())
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
    for page in c.get_paginator("list_objects_v2").paginate(Bucket=s.s3_bucket):
        for o in page.get("Contents", []):
            obj = c.get_object(Bucket=s.s3_bucket, Key=o["Key"])
            body = obj["Body"].read()
            info = tarfile.TarInfo(o["Key"])
            info.size = len(body)
            info.mtime = int(o["LastModified"].timestamp())
            info.pax_headers = {"FP.content_type": obj.get("ContentType", "application/octet-stream")}
            tar.addfile(info, io.BytesIO(body))
PY

for d in cache screen runs thermal; do
  [ -d "$ROOT/data/firepoint/$d" ] && cp -R "$ROOT/data/firepoint/$d" "$OUT/inputs/"
done

cp "$HERE/restore.sh" "$HERE/README.md" "$OUT/"
git -C "$ROOT" rev-parse HEAD >"$OUT/git_commit.txt"
(cd "$OUT" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 shasum -a 256 >SHA256SUMS)
tar -czf "$OUT.tar.gz" -C "$OUT_BASE" "$(basename "$OUT")"
echo "archive: $OUT.tar.gz ($(du -h "$OUT.tar.gz" | cut -f1))"
cat "$OUT/db_counts.json"; echo
