# firepoint-ground handoff snapshot

A full copy of a running Fire Point ground station, so a teammate continues with the same queue, the same
evidence and **no Sentinel re-downloads**.

| File | What |
|---|---|
| `firepoint.pgdump` | `pg_dump -Fc` of the `firepoint` database (evidence, candidates, reviews, audit, surface, imports). Device token hashes and the event outbox are excluded |
| `devices.sanitized.csv` | device rows with the token hash replaced and `revoked_at` set: re-issue tokens after restore |
| `s3.tar` | every object of the S3 bucket (thermal crops, screen artefacts, manifests), keys and content types kept |
| `inputs/cache/` | content-addressed CDSE cache: every Sentinel-1/2/3 request already made. `firepoint-eo --offline ...` replays the validated case screenings (configs in the gitignored `configs/private/`) with no network and no CDSE account |
| `inputs/screen/`, `inputs/runs/` | screen outputs (`candidates.geojson`, manifests, per-sensor artefacts) and run images |
| `inputs/thermal/` | recorded thermal clips for `firepoint-edge replay` (they show people indoors: keep them out of Git and public channels) |
| `db_counts.json`, `git_commit.txt`, `SHA256SUMS` | what the snapshot should contain, the code it was made with, integrity check |

## Restore

```sh
git pull                                  # code at least as new as git_commit.txt
cd firepoint/ground && cp .env.example .env   # replace every change-me
deploy/handoff/restore.sh ~/Downloads/firepoint-ground-<stamp>.tar.gz
open http://localhost:8080
```

`restore.sh` verifies checksums, recreates the database (destroys the local one), uploads S3 objects, copies
`inputs/` into `data/firepoint/` without overwriting existing files, and starts the stack. Then re-issue the Pi token:

```sh
docker compose run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig"
# on the Pi: FIREPOINT_EDGE_TOKEN=<token> in /etc/firepoint-edge/secrets.env,
#            server = "http://<your LAN IP>:8080" in /etc/firepoint-edge/edge.toml, then
sudo systemctl restart firepoint-edge
```

## Make a new snapshot

```sh
firepoint/ground/deploy/handoff/export.sh        # -> data/firepoint/handoff/firepoint-ground-<UTC stamp>.tar.gz
```

Not included on purpose: `.env` (operator tokens, S3 keys), CDSE credentials (`~/.config/cdse/*.env`), the Pi's
`secrets.env`. Hand the archive over directly (USB, AirDrop, team chat), never through Git.
