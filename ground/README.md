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

Upgrading a running stack: run `bootstrap` (the migrations) first, then roll `api` and `worker`. From migration 005 on,
`review_actions.seq`, `prev_hash` and `hash` are `NOT NULL`, so an old replica that still inserts reviews without them
fails every review until it is replaced. The runner logs a warning when it applies a file that sorts before one that
is already applied (a branch merged with a lower number); such a file runs after the newer ones.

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

## API

Auth: **device** = per-device bearer token (`firepoint-ground device add`); **reader** = operator token, or nobody when
`FP_PUBLIC_READ=true`; **writer** = operator token.

| Method and path | Auth | What |
|---|---|---|
| `POST /api/v1/evidence:batch` | device | edge evidence, idempotent on `evidence_id` |
| `POST /api/v1/devices/heartbeat` | device | edge diagnostics every 10 s (body ≤ 4 KiB, unknown fields refused) |
| `POST /api/v1/screens:import` | writer | `firepoint-eo screen` run |
| `GET /api/v1/candidates`, `/api/v1/candidates/{key}` | reader | inspection queue, one candidate with evidence and its review history |
| `POST /api/v1/candidates/{key}/review` | writer | status change with `expected_revision` (409 on a stale revision) |
| `GET /api/v1/surface` | reader | H3 probability surface |
| `GET /api/v1/devices` | reader | devices with `last_heartbeat_at`, `heartbeat_age_s` and `state` (`online` / `degraded` / `offline` / `revoked`); operators also get the last heartbeat `status` (it holds the site position), anonymous readers do not |
| `GET /api/v1/feeds` | reader | freshness of Sentinel-1/2/3: `last_observed_at`, `observations_in_window`, `last_import_at`, `expected_revisit_h`, `timeliness_h`, `state` |
| `GET /api/v1/stats` | reader | evidence, active candidates, `pending` / `confirmed` / `rejected`, rejects, outbox depth |
| `GET /api/v1/reviews` | reader | global audit feed, newest first: `?before=<seq>&limit=1..500&actor=&candidate=&to_status=` → `{items, next_before}` |
| `GET /api/v1/reviews/head` | reader | `{seq, hash}` of the newest audit entry, for anchoring outside the database |
| `GET /api/v1/reviews/verify` | writer | replays the chain from genesis over a cursor → `{ok, checked, first_bad_seq, anchored}`; `?anchor_seq=&anchor_hash=` checks it against a head recorded elsewhere |
| `GET /api/v1/stream` | reader | SSE: candidate, review, surface and Monte Carlo updates |

### Audit chain

Every status change (operator review or system reopen) goes through `audit.append_review`, which takes a
transaction-scoped advisory lock, reads the head and writes the row with:

```
seq_i       = seq_{i-1} + 1                                   (1 for the first row)
hash_i      = SHA-256(prev_hash_i || JCS(record_i))           prev_hash_1 = 32 zero bytes
record_i    = {seq, event_type: "review", candidate_key, from_status, to_status, actor, note, at}
at          = UTC, ISO-8601 with milliseconds, e.g. 2026-11-28T09:30:15.123Z
```

The record holds only strings, integers and null, so `audit.canonical_json` implements RFC 8785 for exactly that
shape (UTF-16 key order, ECMAScript string escaping, integers within ±2^53) and refuses floats. Fusion appends its
reopen entries after it has finished updating candidate rows, so a review and a re-fusion always take row locks
before the audit lock and cannot deadlock on each other.

Migration `005_audit_chain.sql` adds `seq`, `prev_hash` and `hash`. Existing rows are **backfilled**, not left
unhashed: the migration runner calls `audit.backfill_chain` in the same transaction as the SQL file, which numbers
legacy rows by `id`, hashes them from genesis, and only then sets the columns `NOT NULL`. The append-only trigger is
disabled for that one UPDATE and re-enabled before commit; if anything fails, the whole migration rolls back with the
trigger intact. Leaving legacy rows with a NULL hash would leave the oldest decisions outside verification and
make every verifier special-case them.

The chain makes edits detectable, not impossible: anyone who can write to the database can rewrite a suffix and
recompute it, or drop the newest rows, and the remaining chain still verifies. Only a head anchored **outside the
database** catches that: record `GET /api/v1/reviews/head` where the database writer cannot reach it (operator log,
a ticket, a second system) and pass it back as `verify?anchor_seq=<seq>&anchor_hash=<hash>`. A missing tail then
reports `first_bad_seq = <first missing seq>`, a rewritten history reports the anchored seq. Each append logs the head
at INFO (`audit chain head`, `seq`, `hash`) and sets the gauge `fp_audit_chain_seq`. `TRUNCATE` is refused by a
statement trigger (migration 007), alongside the row trigger that refuses UPDATE and DELETE.

Fusion locks each candidate row (`FOR UPDATE`) and re-reads its status before rewriting it, so a review committed
while a re-fusion runs is kept, and a reopen is recorded with the status it actually replaced.

### Feed freshness

The screen manifest records stage summaries and evidence counts, not per-scene sensing times, and the ground stores
it only in S3, so `/api/v1/feeds` uses the evidence table: `last_observed_at` = newest `observed_at` of that sensor's
evidence, `observations_in_window` = its evidence inside `FP_FUSION_WINDOW_DAYS`, `last_import_at` = newest
`ingested_at`. Detections are not scenes: a quiet sky produces no evidence, so `overdue` means "no detection from
this sensor for longer than one revisit plus delivery time", which is a prompt to check the screening run, not proof
the satellite missed the area.

State: `ok` when `now - last_observed_at ≤ expected_revisit_h + timeliness_h`, `overdue` otherwise, `unknown` when
the sensor never produced evidence. Defaults are overridable with `FP_FEED_S{1,2,3}_REVISIT_H` and
`FP_FEED_S{1,2,3}_TIMELINESS_H`.

### Device liveness

The edge sends a heartbeat every 10 s. `online` while the last one is younger than 30 s, `degraded` from 30 s to
50 s (3 to 5 missed beats), `offline` from 50 s or if none ever arrived, `revoked` for a revoked device regardless
of heartbeats. The last accepted body is kept in `devices.status` (migration `006_device_heartbeat.sql`), so the
dashboard sees fps, latency, queue depth, link and suppression counters without reaching the node's LAN port.

## Guarantees

| Property | How |
|---|---|
| Idempotent ingest | Deterministic UUIDv5 `evidence_id`, `ON CONFLICT DO NOTHING`. Retries from the edge outbox are harmless |
| Poison items don't block the edge | Invalid items go to `ingest_rejects` and are still returned in `accepted` |
| No lost events | Transactional outbox in the same TX, relayed with `FOR UPDATE SKIP LOCKED` + `Nats-Msg-Id` dedup |
| Operator decisions survive re-fusion | `identity.assign` maps fresh clusters onto persisted `candidate_key`s; reviewed candidates win merges |
| Rejected but new evidence arrives | Reopened to `pending_review`, system entry in the audit |
| Concurrent reviews | Optimistic concurrency (`expected_revision`, HTTP 409) |
| Audit | `review_actions` is append-only (triggers refuse UPDATE, DELETE and TRUNCATE) and SHA-256 hash-chained; `/api/v1/reviews/verify` replays it |
| Blobs | Content-addressed sha256 keys, immutable; presigned GET with TTL for the browser |
| Auth | Per-device argon2id tokens (revocable one by one, verify cached 5 min); operator tokens compared in constant time |
| Horizontal scale | API is stateless (2 replicas in compose); worker replicas serialise on `pg_advisory_xact_lock` |

## Standards behind the operator features

| Parameter | Value | Source |
|---|---|---|
| Hash chain construction | `hash_i = H(prev_hash_i ‖ record_i)` | B. Schneier, J. Kelsey, "Secure audit logs to support computer forensics", ACM TISSEC 2(2):159–176, 1999, <https://doi.org/10.1145/317087.317089> |
| Hash function | SHA-256 | NIST SP 800-131A Rev. 2, §9 "Hash Functions", Table 8: SHA-256 "acceptable for all hash function applications", <https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-131Ar2.pdf> |
| Canonical record bytes | JCS | RFC 8785 "JSON Canonicalization Scheme", <https://www.rfc-editor.org/rfc/rfc8785>; the §3.2.2 string/literal sample and the §3.2.3 sorting sample are unit tests in `tests/test_audit.py` |
| Record fields | who, what, when, on what, outcome | NIST SP 800-53 Rev. 5, AU-3 "Content of Audit Records", <https://doi.org/10.6028/NIST.SP.800-53r5> |
| Timestamp | UTC, ISO-8601, milliseconds | NIST SP 800-53 Rev. 5, AU-8 "Time Stamps" (same document) |
| Integrity of the log | hash chain + replay endpoint | NIST SP 800-53 Rev. 5, AU-9(3) "Protection of Audit Information: Cryptographic Protection" and AU-10(2) "Non-repudiation: Validate Binding of Information Producer Identity" (same document) |
| External anchoring of the head | `GET /api/v1/reviews/head` | S. A. Crosby, D. S. Wallach, "Efficient Data Structures for Tamper-Evident Logging", USENIX Security 2009, <https://www.usenix.org/legacy/event/sec09/tech/full_papers/crosby.pdf>: a log kept only by its writer can be rewritten by that writer; its commitments must be held by someone else |
| Keyset pagination of the feed | `WHERE seq < before ORDER BY seq DESC` | PostgreSQL docs, LIMIT and OFFSET: "The rows skipped by an OFFSET clause still have to be computed inside the server; therefore a large OFFSET might be inefficient", <https://www.postgresql.org/docs/current/queries-limit.html>; M. Winand, seek method, <https://use-the-index-luke.com/no-offset> |
| Sentinel-1 revisit | 144 h | Six-day exact repeat restored by Sentinel-1C and 1D as of 24 June 2026, ESA operational news on CDSE, <https://dataspace.copernicus.eu/news/2026-6-24-s1cd-final-orbital-configuration-achieved> |
| Sentinel-1 timeliness | 3 h | SentiWiki S1 mission: NRT "typically in less than 3 hours", <https://sentiwiki.copernicus.eu/web/s1-mission>; ESA SP-1322/1: within 3 h over the NRT areas of the High Level Operations Plan, within 24 h elsewhere, <https://sentinels.copernicus.eu/documents/247904/349449/s1_sp-1322_1.pdf>. Outside those areas the feed may read `overdue` while data is still within its 24 h delivery |
| Sentinel-2 revisit | 120 h | CDSE Sentinel-2: "5 days with 2 satellites", <https://documentation.dataspace.copernicus.eu/Data/SentinelMissions/Sentinel2.html> |
| Sentinel-2 L2A timeliness | 8 h | Sentinel Online, Collection-1 Level-2A: "Available within 8 hours from sensing", <https://sentinels.copernicus.eu/sentinel-data-access/sentinel-products/sentinel-2-data-products/collection-1-level-2a> |
| Sentinel-3 SLSTR FRP timeliness | 3 h | EUMETSAT S3 NRT FRP: hotspots characterised "in less than three hours since the SLSTR observation sensing time", <https://www.eumetsat.int/S3-NRT-FRP> |
| Sentinel-3 SLSTR revisit | 24 h | **Assumption.** No primary source states a 24 h revisit. SentiWiki S3 mission gives less than one day at the equator and under 0.8 day above 30° latitude for SLSTR with two satellites, <https://sentiwiki.copernicus.eu/web/s3-mission>; 24 h is a conservative round-up that tolerates one missed overpass |
| Heartbeat interval | 10 s | Kubernetes node heartbeats use Lease objects, <https://kubernetes.io/docs/concepts/architecture/nodes/>; the kubelet renews its Lease every 10 s (0.25 × the 40 s default lease duration), <https://kubernetes.io/docs/reference/config-api/kubelet-config.v1beta1/> |
| Offline after | 50 s (5 intervals) | kube-controller-manager `--node-monitor-grace-period`, default 50s since v1.32, <https://kubernetes.io/docs/reference/command-line-tools-reference/kube-controller-manager/> |
| Degraded after | 30 s (3 intervals) | Our choice between the interval and the grace period, so the dashboard warns before a node is declared lost |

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

`tests/test_db.py` needs a PostGIS server it may create and drop databases on; it is skipped otherwise. Never point it
at the compose stack:

```bash
docker run -d --rm --name fp-test-pg -e POSTGRES_USER=fp -e POSTGRES_PASSWORD=throwaway -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data postgis/postgis:16-3.5
FP_TEST_DATABASE_URL=postgresql://fp:throwaway@127.0.0.1:55432/fp .venv/bin/pytest -q tests/test_db.py
docker rm -f fp-test-pg
```
