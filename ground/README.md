# firepoint-ground

Ground station for the Fire Point challenge. It takes evidence from the edge thermal nodes (Raspberry Pi) and from
Copernicus screening runs (`firepoint-eo screen`), fuses everything into a single inspection queue and shows it to the
operator on a Sentinel-2 map. Reviews, live updates and the audit trail are included.

```
Pi (firepoint-edge) ──evidence:batch──▶ Caddy ─▶ API (FastAPI, N replicas) ──▶ Postgres/PostGIS
firepoint-eo screen ──screens:import──▶            │  crops, runs ──▶ S3 (SeaweedFS / any S3)
                                                    └─ outbox ──▶ NATS JetStream ──▶ fusion worker
                                       browser ◀── SSE ◀────────────┘
```

## Run

```bash
cd firepoint/ground
cp .env.example .env            # then replace every change-me
docker compose up -d --build
open http://localhost:8080      # dashboard; Grafana http://localhost:3000
```

`bootstrap` runs once per deploy: it applies migrations (under an advisory lock), creates the bucket and the JetStream
stream. `api` and `worker` start only after it succeeds.

## Frontend development

Owners: Denys (frontend, `web/`), Andrii (backend, everything else under `ground/`).

```bash
cd firepoint/ground
make dev     # .env with random local secrets + full stack + Vite with HMR in a container
make seed    # synthetic screen run (8 incidents around Kyiv, S1/S2/S3, 4 sites) through screens:import
open http://localhost:5173   # edit web/src, the browser updates live; /api and SSE are proxied to Caddy
```

| Target | What it does |
|---|---|
| `make dev` | `compose.yaml` + `compose.dev.yaml`: one API replica, `web` service runs `vite --host` on :5173 |
| `make web` | Vite on the host instead of the container, proxied to `http://localhost:8080` |
| `make seed` | idempotent; re-running imports nothing new (deterministic evidence IDs) |
| `make logs` / `make ps` | api, worker and web logs / service status |
| `make down` / `make reset` | stop / stop and drop all volumes (database, S3, node_modules) |
| `make verify` | typecheck, lint, unit + architecture tests of `web/` |

Reviewing candidates in the UI needs the operator token: `grep FP_OPERATOR_TOKENS .env` (part after `operator:`).
The seed data is synthetic, for layout and interaction work only; real runs come from `firepoint-eo screen`.

## Wire up data

```bash
# EO screening run (operator token from FP_OPERATOR_TOKENS)
.venv/bin/firepoint-ground import-screen ../../data/firepoint/screen/example-site --api http://localhost:8080 --token <op>

# edge node: issue a per-device token (shown once)
docker compose run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig"
# on the Pi: /etc/firepoint-edge/edge.toml  server = "http://<laptop-lan-ip>:8080"
#            /etc/firepoint-edge/secrets.env FIREPOINT_EDGE_TOKEN=<token>
```

## Guarantees

| Property | How |
|---|---|
| Idempotent ingest | Deterministic UUIDv5 `evidence_id`, `ON CONFLICT DO NOTHING`. Retries from the edge outbox are harmless |
| Poison items don't block the edge | Invalid items go to `ingest_rejects` and are still returned in `accepted` |
| No lost events | Transactional outbox in the same TX, relayed with `FOR UPDATE SKIP LOCKED` + `Nats-Msg-Id` dedup |
| Operator decisions survive re-fusion | `identity.assign` maps fresh clusters onto persisted `candidate_key`s; reviewed candidates win merges |
| Rejected but new evidence arrives | Reopened to `pending_review`, system entry in the audit |
| Concurrent reviews | Optimistic concurrency (`expected_revision`, HTTP 409) |
| Audit | `review_actions` is append-only (trigger refuses UPDATE/DELETE) |
| Blobs | Content-addressed sha256 keys, immutable; presigned GET with TTL for the browser |
| Auth | Per-device argon2id tokens (revocable one by one, verify cached 5 min); operator tokens compared in constant time |
| Horizontal scale | API is stateless (2 replicas in compose); worker replicas serialise on `pg_advisory_xact_lock` |

## Limits and roadmap

- Fusion re-runs over the whole window (`FP_FUSION_WINDOW_DAYS`) because `fuse()` normalises scores per run.
  This is fine up to ~50k evidence items. Beyond that: H3 partitioning and an absolute score.
- Edge → ground over plain HTTP on the field LAN. Next: mTLS (per-node certs), then OIDC for operators instead of static tokens.
- MinIO stopped publishing images, so the stack uses SeaweedFS. Any S3 endpoint works (AWS S3, CDSE, Ceph RGW).
- k8s/Helm, retention policies and multi-tenancy are not built yet.
- Confidence values are heuristic, not calibrated (see firepoint-eo README).

## Tests

```bash
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -e .. -e ".[dev]"
.venv/bin/pytest -q && .venv/bin/ruff check src tests
```
