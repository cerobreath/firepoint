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

# designated delivery and emergency-response sites (DEMO points near the Kyiv bench rig)
.venv/bin/firepoint-ground import-sites ../configs/designated-sites-demo.geojson --api http://localhost:8080 --token <op>

# edge node: issue a per-device token (shown once)
docker compose run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig"
# on the Pi: /etc/firepoint-edge/edge.toml  server = "http://<laptop-lan-ip>:8080"
#            /etc/firepoint-edge/secrets.env FIREPOINT_EDGE_TOKEN=<token>
```

## Offline basemap

The map loads nothing from the internet: every tile, glyph and sprite comes from local files that Caddy serves
read-only at `/basemap/` (`file_server`, HTTP range requests). The console keeps working with the uplink down, as the
challenge requires for intermittent connectivity.

| File under the basemap directory | What | Source and licence |
|---|---|---|
| `kyiv-oblast.pmtiles` | vector basemap, bbox 29.5,49.5,31.5,51.0, z0-15 (overzoom above), ~116 MB | Protomaps daily build 20261127, `pmtiles extract`; OpenStreetMap data, ODbL. Credit: "Protomaps © OpenStreetMap" |
| `s2-mosaic-2026q3.pmtiles` | JPEG imagery, z5-11 for the oblast, z12-14 for 31.21,50.07,31.91,50.39 (overzoom above) | Copernicus Sentinel-2 L3 quarterly mosaic 2026 Q3 from CDSE, built by `deploy/basemap/build_s2_mosaic.py`. Credit: "Contains modified Copernicus Sentinel data 2026 (Sentinel-2 L3 quarterly mosaic, CDSE)" |
| `assets/fonts/`, `assets/sprites/v4/` | glyphs and sprites for `@protomaps/basemaps` 5.x | `deploy/basemap/fetch_assets.sh`, pinned `protomaps/basemaps-assets` commit; fonts SIL OFL (`fonts/OFL.txt`), sprites MIT (`sprites/LICENSE.tangrams-icons.md`) |

The directory is `../../data/firepoint/basemap` relative to `firepoint/ground` (outside Git, `data/` holds the
rasters). Point Caddy elsewhere with `FP_BASEMAP_DIR=/abs/path` in the shell or in `.env` before `docker compose up`.

```bash
deploy/basemap/fetch_assets.sh             # fonts + sprites into $FP_BASEMAP_DIR/assets (needs internet once)
curl -sI -H 'Range: bytes=0-126' http://localhost:8080/basemap/kyiv-oblast.pmtiles   # expect 206
```

The two basemap options share these files. **Satellite** draws the Protomaps ground layers (dark flavour), the
Sentinel-2 mosaic over them and Protomaps labels on top; **Streets** is the full Protomaps light style. A missing
archive does not blank the map: the other layers still render and the browser console gets one warning per archive.
Vite in `make dev` proxies `/basemap` to Caddy like `/api`.

The EOX Sentinel-2 cloudless 2023 layer is gone (CC BY-NC-SA, and EOX counts government users as commercial), and so
is `tile.openstreetmap.org` (the OSMF tile policy forbids bulk use).

## API

Auth: **device** = per-device bearer token (`firepoint-ground device add`); **reader** = operator token, or nobody when
`FP_PUBLIC_READ=true`; **writer** = operator token.

| Method and path | Auth | What |
|---|---|---|
| `POST /api/v1/evidence:batch` | device | edge evidence, idempotent on `evidence_id` |
| `POST /api/v1/devices/heartbeat` | device | edge diagnostics every 10 s (body ≤ 4 KiB, unknown fields refused); reply `{device_id, received_at, interval_s, stream_fps}` |
| `POST /api/v1/devices/{id}/frames` | device | live preview JPEG from the node, see «Live camera relay» |
| `GET /api/v1/devices/{id}/live.mjpg` | reader | `multipart/x-mixed-replace` live stream; registers a watcher while open |
| `GET /api/v1/devices/{id}/frame` | reader | latest live still as `image/jpeg`, 404 if none |
| `GET /api/v1/devices/{id}/stream-status` | reader | `{device_id, watchers, requested_fps, last_frame_at, last_frame_seq, frames_per_s_recent}` |
| `POST /api/v1/screens:import` | writer | `firepoint-eo screen` run; evidence already stored keeps its row, but a re-import that carries new road context (`attrs.access`, `attrs.camera_task`) replaces those two keys and triggers a re-fusion |
| `GET /api/v1/candidates`, `/api/v1/candidates/{key}` | reader | inspection queue, one candidate with evidence and its review history |
| `GET /api/v1/camera-tasks` | reader | satellite-first camera tasks for pending candidates in rank order, `?limit=1..200` → `{generated_at, tasks}`. A suspect road segment from `firepoint-eo` gives a `road_check` (`look_at`, `road_bearing_deg`, `corridor` polygon, `check_for`, `sites`, `obstruction_likelihood`); other satellite candidates give a `site_check` (`look_at`, `radius_m`). Each task reports `camera_evidence` and `camera_last_observed`; candidates with only thermal evidence get none |
| `GET /api/v1/devices/{id}/camera-tasks` | device | the same task list for a node, authenticated with its device token |
| `POST /api/v1/candidates/{key}/review` | writer | status change with `expected_revision` (409 on a stale revision) |
| `POST /api/v1/candidates/{key}/passability` | writer | `{passability: "passable" \| "passable_with_difficulties" \| "not_passable" \| null, note, expected_revision}` → `{candidate_key, passability, revision, passability_changed_at}`; 409 on a stale revision, 422 when the candidate has no `access_obstruction` evidence; `null` clears the assessment (undo) |
| `GET /api/v1/sites` | reader | designated and OSM sites as a GeoJSON FeatureCollection (`site_id`, `name`, `kind`, `weight`, `source`) |
| `GET /api/v1/surface` | reader | H3 probability surface |
| `GET /api/v1/devices` | reader | devices with `last_heartbeat_at`, `heartbeat_age_s` and `state` (`online` / `degraded` / `offline` / `revoked`); operators also get the last heartbeat `status` (it holds the site position), anonymous readers do not |
| `GET /api/v1/feeds` | reader | freshness of Sentinel-1/2/3: `last_observed_at`, `observations_in_window`, `last_import_at`, `expected_revisit_h`, `timeliness_h`, `state` |
| `GET /api/v1/stats` | reader | evidence, active candidates, `pending` / `confirmed` / `rejected`, rejects, outbox depth |
| `GET /api/v1/reviews` | reader | global audit feed, newest first: `?before=<seq>&limit=1..500&actor=&candidate=&to_status=&event_type=review\|passability` → `{items, next_before}` |
| `GET /api/v1/reviews/head` | reader | `{seq, hash}` of the newest audit entry, for anchoring outside the database |
| `GET /api/v1/reviews/verify` | writer | replays the chain from genesis over a cursor → `{ok, checked, first_bad_seq, anchored}`; `?anchor_seq=&anchor_hash=` checks it against a head recorded elsewhere |
| `GET /api/v1/stream` | reader | SSE: candidate, review, passability, surface and Monte Carlo updates |

### Access obstructions and passability

The ground node reports `access_obstruction` evidence (sensor `thermal-ground`, Point at the corridor, magnitude =
seconds static at alarm, unit `s`, `attrs.corridor_id/corridor_name/site_name/position_source/relative_only/...`).
Ground accepts the kind through `firepoint_ground.evidence.parse_evidence` even before `firepoint_eo.contract` lists
it, and only from the `thermal-ground` sensor. It fuses like any other ground evidence; the candidate view adds
`nearest_site` to each obstruction (closest row of `sites`, geodesic metres).

The operator grades the route as in Logistics Cluster access maps: `passable`, `passable_with_difficulties`,
`not_passable`. The grade is stored on the candidate (`passability`, migration `008_passability.sql`) and every change
is appended to the same hash chain as status reviews with `event_type: "passability"`, `from_status`/`to_status`
holding the previous and new grade (`unassessed` when none). It bumps the candidate `revision`, so a status review
and a passability change made from stale views refuse each other with 409. `GET /api/v1/candidates/{key}` returns
status reviews in `reviews` and grades in `passability_history`. Satellite evidence near a corridor is context only:
no Sentinel product shows that a single road is blocked.

### Audit chain

Every status change (operator review or system reopen) goes through `audit.append_review`, which takes a
transaction-scoped advisory lock, reads the head and writes the row with:

```
seq_i       = seq_{i-1} + 1                                   (1 for the first row)
hash_i      = SHA-256(prev_hash_i || JCS(record_i))           prev_hash_1 = 32 zero bytes
record_i    = {seq, event_type, candidate_key, from_status, to_status, actor, note, at}   event_type ∈ {review, passability}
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

### Live camera relay

The operator needs to see the detector at work (R2: annotated frames with boxes, track ids, fps and latency) and
must keep working when the node's link is poor (R4). The Pi sits behind NAT in the field, so the browser cannot
open it directly; the node pushes frames to the ground instead, and only while someone watches.

1. Every `live.mjpg` connection registers a watcher for its lifetime. The heartbeat reply carries
   `stream_fps`: `0` with no watcher anywhere, `FP_LIVE_STREAM_FPS` (default 4) otherwise. An unwatched node sends
   no frames at all, so a field link spends nothing on video nobody looks at (R4).
2. While `stream_fps > 0` the node posts its annotated preview, at most 640 px wide, JPEG quality 70, to
   `POST /api/v1/devices/{id}/frames`. The reply `{device_id, seq, watchers, requested_fps}` lets it stop as soon
   as the last viewer leaves, without waiting for the next heartbeat.
3. The ground keeps only the latest frame per device, in memory. Frames are never written to Postgres, S3 or
   JetStream; flagged frames already reach the evidence path as crops, so the live view adds no retention.
4. Replicas share frames on core NATS `firepoint.device.frame.<id>` and their watcher counts on
   `firepoint.device.watchers.<id>` (every 5 s while watched, dropped after 15 s of silence), so a viewer on one
   API replica sees frames posted to another, and a heartbeat landing on any replica gets the right rate. The
   `FIREPOINT` JetStream stream captures only `firepoint.{evidence,candidate,surface,mc}.>`, so live traffic is
   never persisted and never reaches the SSE feed. A device id that is not `[A-Za-z0-9_-]` is mapped to a hashed
   subject token; the real id travels in a header.
5. A viewer that cannot keep up skips to the newest frame instead of queueing (`fp_live_frames_dropped_total`).

`POST /api/v1/devices/{id}/frames`, device auth:

| Request | |
|---|---|
| `Authorization: Bearer <device token>` | the token is verified against `X-Device-Id` when present, else against `{id}` |
| `X-Device-Id` | optional; if it names another device than `{id}` the push is refused with 403 |
| `Content-Type: image/jpeg` | anything else is 415; a body that does not start with `FF D8 FF` and end with `FF D9` is 415 |
| `X-Captured-At` | required, ISO 8601 with an offset (stored as UTC); missing or naive is 400 |
| `X-Frame-Seq` | optional non-negative integer; 400 if malformed |
| body | ≤ 256 KiB; a larger `Content-Length` is refused with 413 before authentication, a chunked body is cut off at the limit |

An older frame (by `X-Captured-At`) never replaces a newer one.

`GET /api/v1/devices/{id}/live.mjpg` streams `multipart/x-mixed-replace; boundary=fpframe`. Each part:

```
--fpframe\r\n
Content-Type: image/jpeg\r\n
Content-Length: <n>\r\n
X-Captured-At: 2026-11-28T19:22:05.250000+00:00\r\n
X-Frame-Seq: 42\r\n            (only when the node sent one)
\r\n
<n bytes of JPEG>\r\n
```

The latest frame is sent at once on connect. With no new frame for 5 s the last frame is sent again with its
original headers (a keep-alive the player can recognise by `X-Frame-Seq`); after `FP_LIVE_IDLE_CLOSE_S` (default
30 s) without a new frame the stream ends and the watcher is released, as it is on disconnect. At most
`FP_LIVE_MAX_VIEWERS` (default 8) streams per device per replica; the next one gets 429 with `Retry-After: 5`.
`GET /frame` returns the same still with `X-Captured-At`, `X-Frame-Seq` and `Cache-Control: no-store`.

The heartbeat may carry `preview_url`, the node's own LAN `/preview.mjpg`. It is stored with the rest of the
heartbeat, so only operators see it (`GET /api/v1/devices`, `status.preview_url`); a browser on the node's network
can play it directly for the lowest latency and fall back to the relay otherwise. Deploy the ground before edge
nodes that send it: an older ground refuses unknown heartbeat fields.

Metrics: `fp_live_frames_received_total{origin=device|bus}`, `fp_live_frame_bytes_total{origin}`,
`fp_live_viewers`, `fp_live_frames_dropped_total`, `fp_live_frames_rejected_total{reason}`,
`fp_live_viewers_refused_total`.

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
| Auth | Per-device argon2id tokens (revocable one by one, verify cached 5 min); operators sign in with Microsoft Entra ID (server-side sessions, see below); static operator tokens compared in constant time |
| Horizontal scale | API is stateless (2 replicas in compose); worker replicas serialise on `pg_advisory_xact_lock` |

## Operator sign-in (Microsoft Entra ID)

The API is a backend-for-frontend: it runs the OpenID Connect Authorization Code flow with PKCE as a confidential
client, keeps the session in Postgres and gives the browser only an opaque HttpOnly cookie. Entra tokens never reach
the browser and are not stored: the ID token is validated once at sign-in and dropped.

```
browser ── GET /api/v1/auth/login?return_to=/x ──▶ API: state, nonce, PKCE verifier → auth_pending (10 min, single use)
        ◀── 302 Entra /authorize  + __Host-fp_login cookie (binds the flow to this browser)
browser ── Entra sign-in ──▶ GET /api/v1/auth/callback?code&state
        API: consume auth_pending, compare state, redeem code with the client secret, validate ID token, map app roles
        ◀── 302 /x  + __Host-fp_session cookie        (failure: 302 /sign-in?error=access_denied|not_assigned|state_mismatch|server_error)
```

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/auth/config` | `{"entra": bool}`, public |
| `GET /api/v1/auth/login?return_to=/path` | starts the flow; `return_to` must be a same-origin relative path, anything else becomes `/` |
| `GET /api/v1/auth/callback` | Entra redirect URI |
| `POST /api/v1/auth/logout` | deletes the session, returns `{"logout_url": ...}` (Entra end-session URL) for the browser to navigate to |
| `GET /api/v1/whoami` | `{"name", "email", "roles", "via": "entra"\|"token", ...}`, 401 when not signed in |

### Register the app in Entra

1. Entra admin center → App registrations → New registration. Supported account types: this organisational directory
   only (single tenant), or any organisational directory (multi-tenant, see below). Redirect URI, platform **Web**:
   `https://<host>/api/v1/auth/callback`.
2. Authentication → add a second Web redirect URI `https://<host>/sign-in` (the post-logout redirect has to be a
   registered redirect URI). Leave implicit grant (access and ID tokens) unchecked.
3. Certificates & secrets → New client secret. Copy the secret **Value** straight into the deployment's secret store as
   `FP_ENTRA_CLIENT_SECRET`; never commit it or paste it into chat or tickets. Note the expiry and rotate before it.
4. App roles → create two roles, allowed member types **Users/Groups**: value `Operator` (review candidates) and value
   `Viewer` (read-only). The values must match `FP_ENTRA_WRITER_ROLE` / `FP_ENTRA_READER_ROLE`.
5. Enterprise applications → the same app → Properties → **Assignment required = Yes**. Users and groups → assign each
   operator the `Operator` or `Viewer` role. A user without a role is refused (`not_assigned`); with assignment
   required, Entra refuses them before the callback (`access_denied`).
6. Token configuration → Add optional claim → ID → `email`, so `whoami` can show it. Without it `email` is `null`.
7. API permissions: the delegated Microsoft Graph `openid`, `profile`, `email`, `offline_access` are enough. Grant admin
   consent if the tenant blocks user consent.
8. Overview → copy **Directory (tenant) ID** and **Application (client) ID**.

### Configuration

| Variable | Meaning |
|---|---|
| `FP_ENTRA_TENANT_ID` | Directory (tenant) GUID. Entra sign-in is off while this or the client ID is empty |
| `FP_ENTRA_CLIENT_ID` | Application (client) ID; the required ID token `aud` |
| `FP_ENTRA_CLIENT_SECRET` | client secret value, from the secret store |
| `FP_ENTRA_REDIRECT_URI` | exactly the registered redirect URI, `https://<host>/api/v1/auth/callback` |
| `FP_PUBLIC_ORIGIN` | `https://<host>`, the origin the browser uses; checked against `Origin` on cookie-authenticated writes |
| `FP_ENTRA_API_SCOPE` | optional extra scope (e.g. `api://<app-id>/<scope>`) appended to `openid profile email offline_access` |
| `FP_ENTRA_WRITER_ROLE` / `FP_ENTRA_READER_ROLE` | app role values mapped to review rights / read-only (default `Operator` / `Viewer`) |
| `FP_SESSION_TTL_S` / `FP_SESSION_IDLE_TTL_S` | absolute and idle session lifetime (default 8 h / 1 h) |
| `FP_DEV_INSECURE_COOKIES` | `true` only for plain `http://localhost` development: cookies lose `Secure` and the `__Host-` prefix |
| `FP_ENTRA_EXTERNAL_TENANTS` | empty: single tenant. `*`: any organisational directory. Comma-separated GUIDs: those tenants only. Personal Microsoft accounts are always refused |
| `FP_ENTRA_EXTERNAL_ROLE` | `reader` (default) or `writer`: the rights of users from tenants other than `FP_ENTRA_TENANT_ID` |
| `FP_ENTRA_AUTHORITY` | host only, defaults to `https://login.microsoftonline.com`; change only for a sovereign cloud. The `/organizations/v2.0` path is derived from `FP_ENTRA_EXTERNAL_TENANTS`, not set here |
| `FP_OPERATOR_TOKENS` | static operator tokens for scripts and demos; leave empty to disable them |

Start-up refuses a half-configured Entra setup: non-GUID tenant, missing secret, a non-https origin, or a redirect URI
on another origin than `FP_PUBLIC_ORIGIN` (the login cookie would never reach the callback). One deployment serves one
origin: for local work either use `https://localhost:8443` (Caddy, no dev flag) or Vite with
`FP_PUBLIC_ORIGIN=http://localhost:5173`, `FP_ENTRA_REDIRECT_URI=http://localhost:5173/api/v1/auth/callback` and
`FP_DEV_INSECURE_COOKIES=true`, registering that redirect URI in Entra as well.

### Multi-tenant sign-in

With `FP_ENTRA_EXTERNAL_TENANTS` set, the API uses the `organizations` endpoints and accepts work or school accounts of
other directories (the app registration must then allow "any organisational directory"). Validation follows Microsoft's
multi-tenant rules ([access tokens, validate the issuer](https://learn.microsoft.com/en-us/entra/identity-platform/access-tokens)):
`tid` must be a GUID and an allowed tenant, `iss` must equal `https://login.microsoftonline.com/<tid>/v2.0`, the discovery
issuer must be the `{tenantid}` template, and a signing key that carries an `issuer` may only sign for that issuer.

App roles count only for users of `FP_ENTRA_TENANT_ID`. In a multi-tenant app the administrator of any other tenant
controls role assignments in their own tenant, so a `roles` claim from there is ignored and the user gets
`FP_ENTRA_EXTERNAL_ROLE`. With `*`, anyone who can create an Entra tenant can sign in with that role; list the tenant
GUIDs instead when the audience is known. Guests invited into the home tenant sign in through their own tenant on the
`organizations` endpoint, so they also get the external role.

### Security model

- Identity is the Entra object ID (`oid`) bound to its tenant (`tid`), never the e-mail or UPN, which can be reassigned
  or, in another tenant, unverified. The `operators` table is keyed by `oid`, records `tenant_id`, refuses a session when
  the same `oid` arrives from another tenant, and follows name and e-mail changes at every sign-in.
- ID token checks: RS256 only, key from the tenant's discovery JWKS, `iss` = the tenant issuer, `aud` = client ID
  (single audience), `exp`/`nbf`/`iat` with 60 s leeway, `nonce` from the pending login, `tid` = configured tenant or an allowed external one.
- JWKS and discovery: 2 s timeouts, 64 KiB response cap, one retry, refresh ahead of expiry in the background, last good
  copy kept through an Entra outage (JWKS up to 24 h), an unknown `kid` refetches at most every 30 s.
- State and PKCE: 256-bit `state`, `nonce` and flow cookie, S256 challenge; the pending row is deleted on first use,
  expires after 10 minutes and must match the browser's `__Host-fp_login` cookie (login CSRF).
- Sessions: 256-bit random ID, only its sha256 is stored; `__Host-fp_session` is HttpOnly, Secure, SameSite=Lax,
  Path=/. A new ID is issued at every sign-in and the previous session is deleted. Absolute and idle expiry are checked
  in SQL on every request, so a logout or expiry applies on every replica at once. Expired rows are purged every 10 min.
- App roles are read at sign-in. A role change or account block in Entra takes effect at the next sign-in (at most
  `FP_SESSION_TTL_S`); to cut someone off at once, `UPDATE operators SET disabled_at = now() WHERE oid = '<oid>'`.
- CSRF: writes authenticated by the cookie need `X-Requested-With: fetch` and an `Origin` equal to `FP_PUBLIC_ORIGIN`
  (or, without `Origin`, `Sec-Fetch-Site: same-origin`). Bearer-token requests are unaffected.
- Audit: sign-in success and failure and sign-out are logged as JSON (`logger=firepoint_ground.audit`, `event=auth.*`)
  with the operator display name and the last four characters of the `oid`, for security investigation. Tokens, codes,
  e-mail addresses and Entra error text never go to logs or URLs; only the Entra error code and `AADSTS` number do.
  Metrics: `fp_auth_sign_ins_total{outcome,reason}`, `fp_auth_sign_outs_total`, `fp_auth_csrf_rejected_total{reason}`.
- Entra refresh tokens are discarded: the API calls no downstream API on the user's behalf.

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
- Edge → ground over plain HTTP on the field LAN. Next: mTLS (per-node certs).
- MinIO stopped publishing images, so the stack uses SeaweedFS. Any S3 endpoint works (AWS S3, CDSE, Ceph RGW).
- k8s/Helm, retention policies and multi-tenancy are not built yet.
- Confidence values are heuristic, not calibrated (see firepoint-eo README).

## Tests

```bash
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -e .. -e ".[dev]"
.venv/bin/pytest -q && .venv/bin/ruff check src tests
```

`tests/test_session_store_pg.py` runs the migrations and the session SQL against a real database when
`FP_TEST_DATABASE_URL` points at a disposable PostGIS instance; it is skipped otherwise. Entra itself is faked: tokens
are signed with a throwaway RSA key and discovery, JWKS and the token endpoint are served by `httpx.MockTransport`.

`tests/test_db.py` needs a PostGIS server it may create and drop databases on; it is skipped otherwise. Never point it
at the compose stack:

```bash
docker run -d --rm --name fp-test-pg -e POSTGRES_USER=fp -e POSTGRES_PASSWORD=throwaway -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data postgis/postgis:16-3.5
FP_TEST_DATABASE_URL=postgresql://fp:throwaway@127.0.0.1:55432/fp .venv/bin/pytest -q tests/test_db.py
docker rm -f fp-test-pg
```
