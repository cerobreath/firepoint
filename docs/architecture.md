# Architecture

Fire Point has three packages and one wire contract. The satellite stage decides where a camera should look, the
edge node looks, the ground station fuses both into one queue, and an operator decides. This page is the map; each
package guide holds the detail.

## End-to-end flow

```mermaid
sequenceDiagram
  participant EO as firepoint-eo (laptop or server)
  participant G as firepoint-ground (API, worker)
  participant N as firepoint-edge (Pi 5)
  participant O as Operator console
  EO->>EO: screen S3 FRP, S2 fire and burn scars, S1 PWTT, OSM access routes
  EO->>G: POST /api/v1/screens:import (candidates, evidence, camera tasks)
  G->>G: outbox -> NATS -> fusion worker: clusters, H3 surface, Monte Carlo ranks
  G-->>O: SSE /api/v1/stream (candidates, surface, reviews)
  N->>N: detect and track thermal anomalies, store in the SQLite outbox
  N->>G: POST /api/v1/evidence:batch (idempotent on evidence_id)
  N->>G: POST /api/v1/devices/heartbeat every 10 s
  O->>G: POST /api/v1/candidates/{key}/review with expected_revision
  G->>G: append to the SHA-256 audit chain
```

1. **Satellite screening** (`src/firepoint_eo`, guide: [satellite-screening.md](satellite-screening.md)). Around an
   event and its area of interest, Sentinel-3 SLSTR fire radiative power (about 1 km, day and night), Sentinel-2 L2A
   active fire, burn scars and road-surface change (10-20 m, daylight, cloud-free) and Sentinel-1 GRD change (PWTT
   over several viewing geometries, any weather) are screened. A placebo run with the event date moved back checks
   every layer and down-weights the ones that fail it. OpenStreetMap access routes to each designated site turn
   suspect road segments into camera tasks. The output is `candidates.geojson`, `camera_tasks.geojson` and a run
   manifest.
2. **Ground station** (`ground/`, guide: [ground/README.md](../ground/README.md)). FastAPI replicas behind Caddy take
   screening imports and edge evidence, store them in Postgres/PostGIS and blobs in S3, and publish changes through a
   transactional outbox to NATS JetStream. The fusion worker clusters evidence into inspection candidates, keeps
   operator decisions across re-fusion, and computes an H3 probability surface and a Monte Carlo check of how stable
   each candidate and its rank are under the stated uncertainties. Camera tasks are served to the console and to each
   node (`GET /api/v1/devices/{id}/camera-tasks`); the node does not consume them yet.
3. **Edge node** (`edge/`, guide: [edge/README.md](../edge/README.md)). The Kurbas-640 stream goes through MediaMTX
   to a detector that compensates the camera's AGC, finds hotspots and warm movers, pauses while the camera moves and
   suppresses imprints and reflections. Confirmed tracks become evidence in a SQLite WAL outbox, synced with backoff
   and jitter; without a link the node keeps storing.
4. **Operator console** (`ground/web/`, design: [design/README.md](design/README.md)). React on an offline basemap
   (Protomaps vector tiles and a Sentinel-2 mosaic served by Caddy), with the detection queue, a detail pane with every
   piece of evidence, the sensors view with the live thermal camera, and the audit log.

## The evidence contract

`src/firepoint_eo/contract.py` (schema `1.1`) is imported by the satellite stage and the edge node, and the ground
station validates the same shape on ingest.

| Field | Meaning |
|---|---|
| `kind` | `backscatter_change`, `burn_scar`, `active_fire`, `frp_hotspot`, `road_surface_change`, `thermal_anomaly`; the ground also accepts `access_obstruction` from `thermal-ground` |
| `sensor` | `sentinel-1`, `sentinel-2`, `sentinel-3`, `thermal-ground` |
| `observed_at` | UTC time of the acquisition or frame that shows the effect |
| `geometry`, `centroid` | GeoJSON in WGS84, centroid as `[lon, lat]` |
| `position_uncertainty_m` | how sure the place is: the S3 pixel, the S1 zone, the entered rig position, a drone projection |
| `confidence` | how sure the claim is, 0 to 1, heuristic per producer (`sources.py`) |
| `magnitude`, `magnitude_unit` | dB, dNBR, MW, px or a robust z; thermal values are relative contrast, never °C |
| `scene_ids`, `attrs` | provenance and producer-specific detail, for example `position_source`, `access`, `camera_task` |
| `evidence_id` | UUIDv5 over kind, sensor, time, centroid and scenes: re-runs and re-syncs never duplicate |

Candidates add `rank`, `score` (0-100 within a run), fused `confidence` (noisy-OR over independent sensors),
`nearest_site`, `rationale`, and `status`, which always starts as `pending_review`.

## Ground services

`ground/compose.yaml` runs the whole station on one host.

| Service | Image | Role |
|---|---|---|
| `bootstrap` | `firepoint-ground` | applies migrations under an advisory lock, creates the bucket and the JetStream stream; `api` and `worker` wait for it |
| `api` (2 replicas) | `firepoint-ground` | stateless REST and SSE; SSE fan-out per replica from NATS |
| `worker` | `firepoint-ground` | fusion, H3 surface, Monte Carlo robustness of the queue; replicas serialise on a Postgres advisory lock |
| `postgres` | `postgis/postgis` | evidence, candidates, reviews, audit chain, sites, devices, sessions |
| `s3` | SeaweedFS | thermal crops and screening artefacts under content-addressed keys; any S3 endpoint works |
| `nats` | NATS JetStream | the event bus fed by the transactional outbox |
| `caddy` | Caddy | reverse proxy to the API replicas (which also serve the built console), security headers, the offline basemap archives |
| `prometheus`, `grafana` | | metrics and the provisioned Fire Point dashboard |

## Human decision and audit

- Every candidate starts as `pending_review`. A review or a passability grade carries `expected_revision`; a stale
  view gets HTTP 409 instead of overwriting someone else's decision.
- Reviews and grades are appended to `review_actions`, which triggers keep append-only, and each row is hashed over
  the previous hash and an RFC 8785 canonical record. `GET /api/v1/reviews/verify` replays the chain, and a head
  recorded outside the database (`GET /api/v1/reviews/head`) detects a rewritten or truncated tail.
- New evidence on a rejected candidate reopens it to `pending_review` with a system entry in the audit log.
- Operators sign in with Microsoft Entra ID through server-side sessions; edge nodes use per-device argon2id tokens
  that can be revoked one by one. A mock identity provider exists for local demos only.

## Working without a link

| Where | Mechanism |
|---|---|
| Edge | SQLite WAL outbox, store-only mode without a server, exponential backoff with full jitter, batch bisection so one bad item never blocks the queue |
| Ground ingest | upsert on `evidence_id`, rejected items quarantined and still acknowledged |
| Map | every tile, glyph and sprite served locally by Caddy; no request leaves the station |
| Screening | content-addressed cache of every Copernicus request; `firepoint-eo --offline` replays a run with no network |
| Demo hand-off | `ground/deploy/handoff/` exports and restores the database, S3 objects and the screening cache |

## Positions and uncertainty

Every observation states where its position came from and how far off it may be. Satellite evidence inherits the
sensor's footprint (about 1 km for S3, the zone extent for S1). The bench rig has no GNSS receiver, so thermal
evidence is placed at the entered site position with a 100-150 m radius and labelled `fixed-site`. On a drone,
`edge/src/firepoint_edge/geoloc.py` projects an alert onto the ground from the MAVLink pose and reports the
projection uncertainty; drone mode is off by default.
