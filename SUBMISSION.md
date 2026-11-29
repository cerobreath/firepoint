# Emergency Sky: Space-to-Ground Thermal Intelligence on Raspberry Pi 5 + Kurbas-640

Submission of team **Warhammer NASA 40k** to the Fire Point challenge, 12th CASSINI Hackathon, Ukraine (27-29.11.2026).
State described here: repository commit `4a35580` (29.11.2026, ~03:00 Kyiv) plus the branches named where they matter.

## Product in one paragraph

Emergency Sky tells an operator **where to send a thermal camera first, and what it saw there**. After a disruption,
Copernicus data (Sentinel-3 fire radiative power, Sentinel-2 active fire, burn scars and road-surface change,
Sentinel-1 radar change) is screened around designated civilian delivery and emergency-response sites. The access
routes to each site are computed from OpenStreetMap, satellite changes on those routes become **camera tasks** (look
here, along this road axis, check for these things), and everything is fused into one ranked inspection queue. A
Raspberry Pi 5 with the Kurbas-640 runs thermal detection onboard, keeps working without a link and syncs when the
link returns. The operator sees satellite and ground observations on one offline-capable map with timestamps,
position source and uncertainty radius, and decides: every item starts `pending_review`, every decision and every
route passability grade goes into a hash-chained audit log. Nothing is decided automatically.

## Architecture

```mermaid
flowchart LR
  subgraph EO["firepoint-eo (laptop or server)"]
    S3[Sentinel-3 SLSTR FRP<br/>day and night, ~1 km]
    S2[Sentinel-2 L2A<br/>active fire, dNBR, road-surface change]
    S1[Sentinel-1 GRD<br/>PWTT change, multi-track]
    OSM[OSM roads + designated sites<br/>access routes per site]
    PL[Placebo control<br/>fake event date]
    S3 & S2 & S1 & OSM --> FU[Fusion<br/>noisy-OR, two-tier clustering]
    PL -. down-weights .-> FU
    FU --> Q[candidates.geojson<br/>camera_tasks.geojson]
  end
  subgraph EDGE["firepoint-edge (Raspberry Pi 5)"]
    CAM[Kurbas-640 USB<br/>640x512, 8-bit AGC] --> MTX[MediaMTX RTSP]
    MTX --> DET[Detector + tracker<br/>relative contrast]
    DET --> OUT[(SQLite outbox<br/>store-and-forward)]
  end
  subgraph GROUND["firepoint-ground (Docker Compose)"]
    API[FastAPI x2 behind Caddy] --> DB[(Postgres/PostGIS)]
    API --> S3O[(S3: crops, runs)]
    API --> NATS[NATS JetStream] --> W[Fusion worker<br/>H3 surface, Monte Carlo ranks]
    BM[Offline basemap<br/>Protomaps + S2 mosaic PMTiles]
  end
  Q -- screens:import --> API
  OUT -- evidence:batch, heartbeat, live frames --> API
  API -- camera tasks --> TASKS[GET /api/v1/camera-tasks]
  API -- SSE --> UI[Operator console<br/>React, map, queue, review, audit]
  BM --> UI
```

One contract binds the three packages: `firepoint/src/firepoint_eo/contract.py` (Evidence: kind, sensor, UTC time,
WGS84 geometry, `position_uncertainty_m`, `confidence`, deterministic UUIDv5 id; schema 1.1).

| Package | Path | Detail |
|---|---|---|
| Satellite screening | `firepoint/src/firepoint_eo` | `firepoint/README.md` |
| Edge node (Pi 5) | `firepoint/edge` | `firepoint/edge/README.md` |
| Ground station and console | `firepoint/ground`, `firepoint/ground/web` | `firepoint/ground/README.md` |

## Requirement coverage

Status words: **done** (built and shown working on real inputs), **partly** (built, with a stated gap), **simulated**
(works on synthetic or entered inputs only), **not proven** (no evidence yet). Numbers are measured unless marked.

| Spec requirement | What we built (paths) | Evidence | Status and limits |
|---|---|---|---|
| Use a Raspberry Pi 5 and the Kurbas-640 | Bench rig: Pi 5 (8 GB) + the Kurbas-640 from the Fire Point kit, `firepoint/edge/deploy/` (systemd unit, MediaMTX, deploy script) | Camera enumerates as USB `5474:ffff`, 640x512; runs live as device `fp-edge-01` | **done**. The USB stream is 8-bit with in-camera AGC: pixel values are not temperatures |
| Copernicus data establishes geographic context, assesses observable changes or prioritizes areas | `firepoint_eo`: S3 FRP (`frp.py`), S2 active fire and dNBR (`s2burn.py`), S1 PWTT (`pwtt.py`, `change.py`), fusion and ranking (`fusion.py`, `screen.py`), placebo control | Two real 2026 cases (identities withheld, see below). Case A: #1 candidate seen by S3+S2+S1, confidence 0.958, 2 S3 hotspots of 22-24 MW, 82 S2 active-fire pixels. Case B: S1 only, confidence 0.22. `tests/` 52 tests, no network | **done** on real data. Confidences are heuristic, not calibrated. On both cases the S1 placebo produced more zones than the real event (ratio 0.30-0.32), so S1 alone is down-weighted to 0.5 automatically |
| Obstructed access routes around designated sites (satellite side) | `roads.py`, `access.py` (OSM access routes per site, Dijkstra, SURE-PATH detour), `s2roads.py` (10 m road-surface change), `s1roads.py` (PWTT z on road pixels), camera tasks; ground `GET /api/v1/camera-tasks`, web «Camera task» section | Real Case A run 29.11 (commit `4a35580`): 3 sites, 12 routes, 307 corridor segments: 189 no indication, 116 possible, 2 likely obstruction; 118 camera tasks; 19.5 PU. Tests: `tests/test_roads.py`, `ground/tests/test_camera_tasks.py` | **partly**. Both road layers failed their own placebo on Case A (S2 roads real/placebo 0.21, S1 roads 0.42), so the 118 tasks are triage, not findings. No published method detects a single blocked road from Sentinel-1/2 at 10 m; the output is labelled `unverified_satellite_indication` and the operator grades passability after the camera looks. The Pi does not yet consume the task list |
| Galileo/EGNOS for positioning where equipment allows | Every evidence item carries `position_source` and an uncertainty radius; the edge accepts `gnss` and `galileo-osnma` sources (`edge/src/firepoint_edge/config.py`) | Bench rig reports `fixed-site`, ±100-150 m, entered by the operator | **not proven** (optional in the spec). No GNSS receiver on the rig; positions are labelled entered/fixed-site, which the spec allows |
| Process live or recorded thermal imagery onboard to flag potential anomalies | `edge/src/firepoint_edge/detector.py`, `tracker.py`, `node.py`: AGC compensation on background pixels, hotspot and warm-mover detection, camera-motion pause, imprint and reflection suppression | Live on the Pi: ~10 fps, 15-18 ms p50 per frame, heartbeat p95 19 ms. Edge suite on main: 192 tests | **partly**. Works live, but the live baseline on a static street scene was ~5-6 alerts/min against a target of ≤ 1-2 per 10 min, and hand-held camera motion was not recognised (see Evaluation). The rework that fixes this is on branches, measured on replay, not yet merged or measured on the Pi |
| Flag obstacles for operator review (thermal side) | Static-object detector inside operator-drawn access corridors (dual background, 30 s alarm, latch until it leaves), branch `feat/edge-access-obstruction`; ground accepts `access_obstruction` evidence and stores the operator's passability grade | Synthetic-scene tests (`test_obstruction*.py`, `test_stability_fixes.py` on the branch) | **simulated**. No recording with a real object placed in a calibrated corridor exists, so no real obstruction accuracy is claimed. Branch not merged into `main`; obstruction latency p95 on a loaded x86 host 23-44 ms against a 10 ms target |
| Including at night | S3 FRP and S1 work day and night; thermal works without light | Bench rig recordings made at night (01:25-03:23 Kyiv, 29.11): static street scenes through a window and ~100 min of continuous recording | **partly**. Night thermal operation is recorded: the Pi ran on a street and road scene all night and the offline test above was made at 03:20 Kyiv; vehicles on the night road were detected (event recall in the evaluation harness). No staged night fire or obstruction was recorded, so night accuracy for those classes is not proven. Night S3 hotspots: 0 in Case A |
| Present local observations next to satellite information on a map, with timestamps and uncertainty | `ground/web`: map with H3 probability surface, satellite and ground markers with error radius, detail pane with sensors, UTC times, confidence, position source, thermal crops; live camera relay | Console running against the local stack with the Pi syncing live; web unit and architecture tests (`make verify`) | **done**. Thermal magnitude is labelled «relative contrast», never °C. Screenshots of the console: pending capture |
| Continue processing and storing without communications, synchronise when connectivity returns | Edge SQLite WAL outbox, idempotent upsert on `evidence_id`, backoff with jitter, store-only mode (`store.py`, `sync.py`); ground idempotent ingest; offline basemap served by Caddy; console loads everything from the ground station | `edge/tests/test_edge.py::test_node_end_to_end_offline_then_sync`; live test on the Pi 29.11: every outbound link cut with nftables for 3 min (01:20:22-01:23:22 UTC), a person crossing the view at 01:20:39 was detected and queued (Pi queue 0 → 1, ground unchanged), the item reached the ground at 01:23:40, 18 s after the link returned, with its original observation time; ground marked the node offline within ~60 s and recovered by itself. Console audit: 902 requests over map, list and live camera, none to any host outside the ground station | **done**, proven live. Video of the same sequence in the console: pending |
| Support human assessment and decision-making | `pending_review` → confirmed/rejected with `expected_revision` (409 on a stale view), passability grade (passable / with difficulties / not passable), append-only SHA-256 hash chain with external anchor | `ground/tests/test_audit.py`, `test_db.py::test_review_actions_cannot_be_truncated`, `test_passability.py` (ground suite: 290 tests, part need PostGIS) | **done** |
| Out of scope: autonomous terminal guidance, target engagement, weapon control | None present. Optional drone geolocation (`edge/src/firepoint_edge/geoloc.py`) only projects an alert onto the ground for the operator | Code audit 29.11 | **done**. Drone mode is off by default and was never flown |
| End-to-end on a bench rig or simulator with real European space data and live or recorded thermal | EO run on real Sentinel data → import into ground → Pi syncs live thermal → operator reviews | Runbook below; cached Sentinel inputs replay offline | **partly**. All links run; the thermal evidence comes from a bench scene in Kyiv, not from a satellite candidate site, so a satellite candidate has never been confirmed by the camera. Fallback video of the whole flow: pending |
| Submit source code with brief documentation | This file and the three package READMEs | — | **done** |

### Limits we state up front

- **Non-radiometric camera.** The USB stream is 8-bit AGC with edge enhancement: the node reports contrast above the
  scene (robust z), a qualitative survey in the sense of ASTM E1934, not temperature. The camera's control UART might
  expose radiometric commands; that is unconfirmed on our unit and was not touched.
- **Fixed-site position, no GNSS.** Thermal evidence is placed at the entered rig position with a 100-150 m radius.
- **Satellites cannot prove a road is blocked.** They point the camera; the operator grades the route.
- **Confidences are heuristic.** Calibration needs a labelled backtest; the placebo control is the only built-in check.
- **Real cases are anonymised** here (Case A, Case B) under martial-law publication limits; the configs and outputs
  are kept privately and can be shown to Fire Point directly.

## How to run end to end

Requirements: Docker with Compose, Python 3.13 with `uv`, a Raspberry Pi 5 with Raspberry Pi OS for the edge.
Credentials never go into the repo; CDSE keys live in `~/.config/cdse/*.env` (see `firepoint/README.md`).

All commands run from the repository root, so the default `data/firepoint/` paths resolve.

```sh
# 1. Ground station and console
cp firepoint/ground/.env.example firepoint/ground/.env      # replace every change-me
docker compose -f firepoint/ground/compose.yaml up -d --build   # console http://localhost:8080, Grafana :3000
firepoint/ground/deploy/basemap/fetch_assets.sh              # once, needs internet; afterwards the map is offline

# 2. Satellite screening, offline replay from the cached Sentinel downloads (no network, no CDSE account)
uv venv --python 3.13 firepoint/.venv && uv pip install --python firepoint/.venv/bin/python -e './firepoint[dev]'
firepoint/.venv/bin/firepoint-eo --offline screen <case-config>.toml    # reads data/firepoint/cache
firepoint/ground/.venv/bin/firepoint-ground import-screen data/firepoint/screen/<run> --api http://localhost:8080 --token <operator>
firepoint/ground/.venv/bin/firepoint-ground import-sites firepoint/configs/designated-sites-demo.geojson --api http://localhost:8080 --token <operator>

# 3. Edge node on the Pi
docker compose -f firepoint/ground/compose.yaml run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig"   # token shown once
./firepoint/edge/deploy/deploy.sh pi@<pi-host>
#   on the Pi: /etc/firepoint-edge/edge.toml  server = "http://<ground-lan-ip>:8080", [site] lat/lon/uncertainty
#              /etc/firepoint-edge/secrets.env FIREPOINT_EDGE_TOKEN=<token>

# 4. Without the camera: replay a recorded clip through the same detector
PYTHONPATH=firepoint/src:firepoint/edge/src firepoint/edge/.venv/bin/python -m firepoint_edge.cli replay <clip>.mkv --out annotated.mp4
```

The public example config `firepoint/configs/example.toml` is synthetic; the real case configs and the 570 MB
Sentinel cache are shared privately. `make dev` and `make seed` in `firepoint/ground` give a fully synthetic stack
for UI work. Tests at `4a35580`: `firepoint` 52 passed and `firepoint/edge` 192 passed (rerun 29.11);
`firepoint/ground` 290 collected, PostGIS-backed ones need the stack; `firepoint/ground/web` via `npm test`
(vitest incl. architecture rules).

## Evaluation method

**Thermal detector: replay harness on recorded clips.** Every detector change is replayed on the same recordings
from the bench rig (hand-held pan, continuous shake, window turn, static night street, ~100 min continuous), before
and after, then independently reviewed, then deployed. Acceptance criteria (decided 29.11 from the sources below):

| # | Criterion | Source |
|---|---|---|
| C1 | ≤ 1-2 alerts per 10 min per operator on a normal scene | EEMUA 191, ISA-18.2 |
| C2 | every hand-held pan, rotation or shake recognised as camera motion; 0 alerts during it | Saglam & Temizel 2009 |
| C3 | 0 alerts on static warm facades, windows, sky edges | local-contrast detectors (LCM, MPCM) |
| C4 | a static object in a corridor alarms ~30 s after it stops and stays latched until it leaves, also while cooling | PETS 2006, Porikli et al. 2008 |
| C5 | new or growing heat alerts; people and vehicles are a separate low-priority class | Töreyin et al. 2007 |
| C6 | ≤ 20 ms per frame on the Pi 5 | team decision |

Measured with the evaluation harness (`eval/`): 9 automatically labelled recordings (60.6 min of static camera, 423 s
of labelled camera motion, 30 reference vehicle or person passes). "Before" is the detector that ran on the Pi until
29.11 04:40 Kyiv, "after" is the version deployed then.

| Criterion | Before | After | Target |
|---|---|---|---|
| C1 alerts on static scenes, per 10 min | 22.3 | 10.2 | ≤ 2 |
| C2 alerts during labelled camera motion | 68 | 18 | 0 |
| C2 significant motion bursts recognised | 20 / 59 | 30 / 59 | all |
| C3 alerts in quiet segments (no reference mover) | 63 | 34 | 0 |
| Vehicle and person passes detected (recall) | 13 / 30 | 13 / 30 | informative |
| C6 frame time on the Pi 5 (live) | 16 ms p50, 21 ms p95 | 16 ms p50, 21 ms p95 | ≤ 20 ms p95 |

The deployed version is better on every measured criterion and lost no real event, but C1-C3 targets are not met yet:
the alarm manager (`edge/src/firepoint_edge/alarms.py`: persistence, dedupe, shelving, a 2-per-10-min operator budget;
simulated 65 → 2 alarms per 10 min on a road) is built and tested but not yet wired into the node. C4 and C5 have no
real test event in the recordings. An independent pre-deploy check of 131 injected hot sources on real backgrounds
found one case the previous version caught and this one misses: a fire that ignites within ~1.5 s after the camera
settles on a new view (a re-aim, not a bump); fixed mounting avoids it. Labels are automatic reference labels, not
human ground truth; we report event counts, not pixel F-scores.

**Satellite screening.** Each run writes a manifest (stage status, scene ids, cache hits, processing units, git
commit). The placebo control reruns S1 and both road layers with the event date moved 30 days back; a layer whose
real/placebo ratio is below 2 is down-weighted and says so in each item's rationale.

## Research basis (short)

- S1 change: Pixel-Wise T-Test (Ballinger 2024). S3 FRP: SLSTR FRP product. S2: NHI active fire, dNBR.
- Road blockage from Sentinel is unproven at 10 m: S1 road damage reached 87.1 % overall accuracy only with 530 km of
  field data (IEEE JSTARS 2022); S1 flood-exposed roads F1 0.36. Hence screening, not grading.
- Access routes and graded passability: Logistics Cluster access maps (passable / with difficulties / not passable),
  HeiGIT SURE-PATH, Warnier et al. 2020 (OR Spectrum, doi 10.1007/s00291-020-00582-0).
- Stationary-object detection: Porikli, Ivanov & Haga 2008 (doi 10.1155/2008/197875), Tian et al. 2011
  (doi 10.1109/TSMCC.2010.2065803), PETS 2006, CDnet 2014. AGC modelling: Yalcin, Collins & Hebert, CVIU 2007.
- Camera tampering and motion: Saglam & Temizel 2009 (doi 10.1109/avss.2009.29). Fire in IR: Töreyin et al. 2007
  (doi 10.1117/1.2748752).
- Alarm load: EEMUA 191, ISA-18.2. Qualitative thermography: ASTM E1934, ANSI/NETA MTS.
- Thermal limits: contrast collapses at dawn/dusk crossover and in rain on the window (CVPRW 2025 PBVS; Fraunhofer
  IOSB preprint). A CNN is optional and off the critical path: YOLO11n runs at ~7 FPS on a Pi 5 CPU and permissive
  thermal weights do not exist.

## Pre-weekend versus weekend work

| When | What |
|---|---|
| Before 27.11 | The team's existing threatmap product (Telegram parsing, alert tracking, alert bot), research notes and environment setup. None of `firepoint/` existed |
| 27-29.11 (weekend) | All of `firepoint/`: satellite screening incl. road and access layer, edge node, ground station, operator console, offline basemap, Entra ID sign-in, hash-chained audit, live camera relay, evaluation recordings. First commit 28.11 00:11 Kyiv |

## Team

Warhammer NASA 40k: Bogdan Nahornyy (infrastructure, initial EO/edge/ground build), Denys Lysenok (operator
console, design, thermal edge node), Andrii Savenko (backend, road and access screening), Mariia Chornonoh (research,
pitch). Master's students of Chernihiv Polytechnic and a student of Borys Grinchenko Kyiv Metropolitan University.
