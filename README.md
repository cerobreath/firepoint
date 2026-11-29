<p align="center">
  <img src="docs/images/readme/logo-light.svg#gh-light-mode-only" width="300" alt="Fire Point">
  <img src="docs/images/readme/logo-dark.svg#gh-dark-mode-only" width="300" alt="Fire Point">
</p>

<h3 align="center">where to look first after a strike</h3>

<p align="center">
  Copernicus Sentinel-1, Sentinel-2, Sentinel-3 · Raspberry Pi 5 with a Kurbas-640 thermal camera · operator console
</p>

<p align="center">
  <a href="LICENSE#gh-light-mode-only"><img alt="Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-1A1914?style=for-the-badge&labelColor=1A1914"></a><a href="LICENSE#gh-dark-mode-only"><img alt="Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-E6DCC3?style=for-the-badge&labelColor=E6DCC3"></a>
  <a href="https://github.com/AndryS0/firepoint/actions/workflows/ci.yml#gh-light-mode-only"><img alt="CI build status" src="https://img.shields.io/github/actions/workflow/status/AndryS0/firepoint/ci.yml?style=for-the-badge&label=CI&labelColor=1A1914&color=1A1914"></a><a href="https://github.com/AndryS0/firepoint/actions/workflows/ci.yml#gh-dark-mode-only"><img alt="CI build status" src="https://img.shields.io/github/actions/workflow/status/AndryS0/firepoint/ci.yml?style=for-the-badge&label=CI&labelColor=E6DCC3&color=E6DCC3"></a>
  <a href="https://taikai.network/cassinihackathons/hackathons/space-for-peace-resilience#gh-light-mode-only"><img alt="CASSINI Hackathon 2026" src="https://img.shields.io/badge/CASSINI_Hackathon-2026-1A1914?style=for-the-badge&labelColor=1A1914"></a><a href="https://taikai.network/cassinihackathons/hackathons/space-for-peace-resilience#gh-dark-mode-only"><img alt="CASSINI Hackathon 2026" src="https://img.shields.io/badge/CASSINI_Hackathon-2026-E6DCC3?style=for-the-badge&labelColor=E6DCC3"></a>
</p>

<p align="center">
  <a href="#run-the-console-on-synthetic-data"><b>Run the demo</b></a> ·
  <a href="#where-the-space-data-comes-in">Space data</a> ·
  <a href="#development">Development</a>
</p>

<p align="center">
  <a href="https://youtu.be/_89t6ZkStUM"><img src="docs/images/readme/video.jpg" width="100%" alt="Preview of the Fire Point promo video: the title Where to look first after a strike next to a live thermal frame from the Raspberry Pi 5, with green boxes around a warm moving person and two hot spots, and the line Sentinel-1/2/3 plus Pi 5 thermal."></a>
</p>

<p align="center">
  <a href="https://youtu.be/_89t6ZkStUM"><b>▶ Watch the promo video</b></a>
</p>

---

Fire Point tells a field operator where to point a thermal camera first after a strike or a fire, and keeps a record of what the camera saw there. Copernicus Sentinel-1, Sentinel-2 and Sentinel-3 screen the area around designated aid and emergency sites; a Raspberry Pi 5 with a thermal camera detects heat on the spot; a ground station merges both into one ranked queue that a person reviews. It never decides on its own: every item starts as `pending_review`, and it does not measure temperature, guide anything or engage targets.

It is a prototype, our entry to the Fire Point challenge of the [CASSINI Hackathon 2026](https://taikai.network/cassinihackathons/hackathons/space-for-peace-resilience): Space-to-Ground Thermal Intelligence on Raspberry Pi 5 and Kurbas-640. The operator console carries the name EmergencySky, the team's product line. Everything in this repository runs on synthetic data.

## Why

The challenge asks for a low-cost module that helps an operator "identify and document infrastructure anomalies, obstructed access routes, or hazards around designated civilian delivery and emergency-response sites, including at night and with intermittent connectivity."

A crew with one thermal camera cannot look everywhere. Satellites see a wide area but coarsely and late: Sentinel-3 fire pixels are about 1 km across, Sentinel-2 needs a cloud-free daylight pass every 2 to 5 days, Sentinel-1 radar sees through clouds but returns every 6 days. A thermal camera on the ground sees one scene, but it sees it right away. Fire Point uses the satellites to choose where the camera goes and the camera to check what the satellites suggest.

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/pipeline-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/pipeline-light.svg">
    <img src="docs/images/readme/pipeline-light.svg" width="880" alt="How Fire Point works: satellite screening with Sentinel-1, Sentinel-2 and Sentinel-3 and a Raspberry Pi 5 thermal node both feed one inspection queue at the ground station. The node keeps an offline outbox and syncs when the link returns. An operator confirms or rejects every item, and each decision goes into a hash chain.">
  </picture>
</p>

1. Satellite screening ([`src/firepoint_eo`](src/firepoint_eo)) takes an event time and an area. It looks for Sentinel-3 fire radiative power, Sentinel-2 active fire, burn scars and road-surface change, and Sentinel-1 radar change with the pixel-wise t-test (PWTT). It reruns the radar and road layers with the event date moved 30 days back. A layer that finds about as much on the fake date is down-weighted, and each item says why.
2. OpenStreetMap access routes are computed for every designated site. Suspect road segments on those routes become camera tasks: a look-at point, the road axis, a 150 m corridor and a checklist.
3. The thermal node ([`edge`](edge)) runs on a Raspberry Pi 5 with the Kurbas-640 at about 10 frames per second. It compensates the camera's automatic gain, finds hot spots and warm movers, pauses while the camera moves, and suppresses heat left behind by people and reflections. Detections go into a SQLite outbox that keeps filling without a link.
4. The ground station ([`ground`](ground)) takes screening runs and node evidence, fuses them into candidates and ranks them. Fusion uses noisy-OR confidence across independent sensors, an H3 probability surface and a Monte Carlo check of how stable each rank is.
5. The operator console ([`ground/web`](ground/web)) shows satellite and ground evidence on one offline map with time, position source and error radius. The operator confirms, rejects or grades a route as passable, passable with difficulties or not passable. Every decision is appended to a SHA-256 hash chain that the database refuses to edit or delete.

All three parts speak one evidence contract, [`contract.py`](src/firepoint_eo/contract.py). Every observation carries a kind, a sensor, a UTC time, WGS84 geometry, a position uncertainty in metres, a confidence and a deterministic UUIDv5, so retries and re-syncs never duplicate.

## Where the space data comes in

| Programme | Product | What Fire Point does with it | Code |
|---|---|---|---|
| Copernicus | Sentinel-3 SLSTR fire radiative power | Active fires day and night, about 4 passes a day, 1 km pixels that support but never merge sharper clusters | [`frp.py`](src/firepoint_eo/frp.py) |
| Copernicus | Sentinel-2 L2A | Active fire pixels by the normalised hotspot index, burn scars by dNBR, road-surface change on access routes | [`s2burn.py`](src/firepoint_eo/s2burn.py), [`s2roads.py`](src/firepoint_eo/s2roads.py) |
| Copernicus | Sentinel-1 GRD | Structural change by PWTT over several viewing geometries, in any weather; the same z sampled on road pixels | [`pwtt.py`](src/firepoint_eo/pwtt.py), [`s1roads.py`](src/firepoint_eo/s1roads.py) |
| Copernicus | Sentinel-2 quarterly mosaic | Offline satellite basemap of the console, served from the ground station | [`build_s2_mosaic.py`](ground/deploy/basemap/build_s2_mosaic.py) |
| Galileo | Position source field | Every node detection says where its position came from; the node accepts `gnss` and `galileo-osnma`. The bench rig has no receiver, so positions are entered and labelled `fixed-site` | [`config.py`](edge/src/firepoint_edge/config.py) |

Data comes from the Copernicus Data Space Ecosystem: Sentinel Hub for Sentinel-1 and Sentinel-2, the S3 `eodata` bucket for Sentinel-3. A 2.4 km PWTT run with 90 days of reference on 3 tracks costs about 100 to 150 of the 10,000 monthly free processing units, and nothing on a replay from the cache ([`cache.py`](src/firepoint_eo/cache.py)).

## Run the console on synthetic data

The ground station runs in Docker Compose and comes with a synthetic seed: eight incidents at made-up sites with Sentinel-1, Sentinel-2 and Sentinel-3 evidence, plus designated aid sites. Nothing in it is real. You need Docker with Compose and `make`; no account is needed.

```bash
git clone https://github.com/AndryS0/firepoint.git
cd firepoint/ground
make dev
make seed
```

Open http://localhost:5173 and press Sign in with Microsoft. In this mode a local mock stands in for Microsoft Entra ID and signs you in as Demo Operator. The queue ranks Energy site A first; confirm it, then open the audit log and press Verify integrity.

`make dev` writes `ground/.env` with random local secrets on first run. The map stays blank until the offline basemap is in `data/firepoint/basemap`: [`fetch_assets.sh`](ground/deploy/basemap/fetch_assets.sh) downloads the glyphs and sprites, and [`build_s2_mosaic.py`](ground/deploy/basemap/build_s2_mosaic.py) builds the satellite layer for your area with a Copernicus Data Space account. `make down` stops the stack.

<details>
<summary>Screen a real area with Copernicus data</summary>

Screening needs Python 3.12 or newer and a free [Copernicus Data Space](https://dataspace.copernicus.eu) account. Put the Sentinel Hub OAuth client in `~/.config/cdse/sentinelhub.env` (`SH_CLIENT_ID`, `SH_CLIENT_SECRET`) and the `eodata` S3 keys in `~/.config/cdse/s3.env` (`CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY`), both `chmod 600`.

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/firepoint-eo screen configs/example.toml
.venv/bin/pip install -e ./ground
.venv/bin/firepoint-ground import-screen data/firepoint/screen/example-site --api http://localhost:8080 --token "$OPERATOR_TOKEN"
```

[`configs/example.toml`](configs/example.toml) is a synthetic area and date; change `[aoi]` and `[event]` to yours. Every download lands in a content-addressed cache under `data/firepoint/cache`, so `firepoint-eo --offline screen` replays a run with no network. A run writes `candidates.geojson` (the ranked queue), `access/camera_tasks.geojson` and `screen_manifest.json` (stage status, scene ids, cache hits, processing units) to `data/firepoint/screen/<name>`. Exit code 3 means a sensor failed and the others still ran. The operator token is the part after `operator:` in `FP_OPERATOR_TOKENS` in `ground/.env`. `firepoint-eo --help` lists every command and option.

</details>

<details>
<summary>Put the thermal node on a Raspberry Pi 5</summary>

The node runs on Raspberry Pi OS with the camera behind MediaMTX. Register it with the ground station, deploy, then put the server address and site position into `/etc/firepoint-edge/edge.toml` and the token into `/etc/firepoint-edge/secrets.env`.

```bash
cd ground && docker compose run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig" && cd ..
./edge/deploy/deploy.sh pi@raspberrypi.local
```

[`edge.example.toml`](edge/deploy/edge.example.toml) is the fixed-site configuration; [`edge.corridor.example.toml`](edge/deploy/edge.corridor.example.toml) adds an access corridor watched for obstructions. On the Pi the node serves its own annotated view and status on `127.0.0.1:8090`. Without a camera, `firepoint-edge replay <clip> --out annotated.mp4` runs any 8-bit thermal recording through the same detector.

</details>

## Method

The thresholds below live in the code they link to. None of them is calibrated yet: that needs a labelled backtest.

<details>
<summary>Sentinel layers and fusion</summary>

- Sentinel-1 change uses the pixel-wise t-test of Ballinger (2024) per relative orbit, combined across tracks ([`pwtt.py`](src/firepoint_eo/pwtt.py), [`change.py`](src/firepoint_eo/change.py)). Two deviations from the reference are covered by tests: t is mapped to an equivalent z before Stouffer's method, because raw t with 5 to 10 degrees of freedom crosses 3.3 on pure speckle, and with one post-event scene the pooled variance uses n_pre - 1 degrees of freedom. Scenes with less than 98% of the area valid are dropped, and a track must cover 95% of it.
- The placebo run moves the event date back and repeats Sentinel-1. When it finds about as many zones as the real date, Sentinel-1 alone is not evidence: its weight is halved and every item says so.
- Sentinel-2 active fire uses the normalised hotspot index, which also lights up cloud edges and metal roofs. Guards: B12 > B8A, cloud classes 9 to 11 excluded, pixels hot before the event removed, a 3-day window ([`s2burn.py`](src/firepoint_eo/s2burn.py)). A dNBR burn scar counts only with thermal evidence within 300 m, because in autumn dNBR mostly measures harvest.
- Sentinel-3 pixels are about 1 km across. They support sharper clusters inside their circle and never merge them ([`fusion.py`](src/firepoint_eo/fusion.py)).
- Confidences per producer are in [`sources.py`](src/firepoint_eo/sources.py). Sentinel-1 at 10 to 20 m cannot see damage inside a building, a single vehicle or a pole; that is what the thermal camera is for.

</details>

<details>
<summary>Access routes and camera tasks</summary>

- The road network is OpenStreetMap ways from motorway to track, without private access, parking aisles or driveways, split at junctions ([`roads.py`](src/firepoint_eo/roads.py)).
- For each designated site, Dijkstra searches from the nearest road node with cost = length × road-class factor, 1.0 for primary up to 3.0 for track. One gateway per compass octant is taken on the arterial network; a route that shares more than 70% of its length with a shorter one is dropped ([`access.py`](src/firepoint_eo/access.py)).
- Sentinel-2 road-surface change scores each road pixel over six bands against the median and MAD of the pre-event scenes, and keeps pixels that also stand out against all road pixels of the same scene pair. Tree canopy (NDVI > 0.45) and unclear pixels are skipped; confidence is capped at 0.5 ([`s2roads.py`](src/firepoint_eo/s2roads.py)).
- Sentinel-1 on roads samples the unsmoothed z ≥ 3.3 on at least 2 connected road pixels, with confidence capped at 0.35 ([`s1roads.py`](src/firepoint_eo/s1roads.py)).
- A segment's obstruction likelihood is a noisy-OR across sensors. From 0.2 it becomes a camera task, from 0.5 it is a likely obstruction. Suspect segments are removed and the routes searched again, following HeiGIT's SURE-PATH, which gives the detour or `no_alternative_found`.
- A Sentinel-1 road-damage classifier needed 530 km of field data to reach 87% overall accuracy; a single blocked residential street is one 10 m pixel wide. So the output is `unverified_satellite_indication`, never a passability grade.

</details>

<details>
<summary>Thermal node</summary>

- The detector fits the camera's automatic gain on background pixels and skips frames where the gain jumps ([`detector.py`](edge/src/firepoint_edge/detector.py)).
- Hot spots and warm movers are tracked; heat left where a person stood is recognised by its cooling curve and where it appeared, and a weaker track that moves in lockstep with a brighter one is treated as a reflection ([`tracker.py`](edge/src/firepoint_edge/tracker.py), [`node.py`](edge/src/firepoint_edge/node.py)).
- Alerts pause while the camera moves and resume on a rebuilt scene model ([`stability.py`](edge/src/firepoint_edge/stability.py)).
- In an access corridor drawn by the operator, a static object raises an alarm after 30 s and stays latched until it leaves ([`obstruction.py`](edge/src/firepoint_edge/obstruction.py)).
- Every detection is stored in a SQLite outbox first and synced with exponential backoff and jitter; the ground station upserts on `evidence_id`, so a resend never duplicates ([`store.py`](edge/src/firepoint_edge/store.py), [`sync.py`](edge/src/firepoint_edge/sync.py)).

</details>

## Measured

The numbers below come from the team's bench rig and recordings, which are not published. The code that produced them is in the repository.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/detector-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/detector-light.svg">
    <img src="docs/images/readme/detector-light.svg" width="880" alt="Thermal detector before and after the rework, replayed on 60.6 minutes of static footage and 423 seconds of camera motion. Alerts on static scenes per 10 minutes fell from 22.3 to 10.2 against a target of 2. Alerts during camera motion fell from 68 to 18, and alerts in quiet segments from 63 to 34, both against a target of 0.">
  </picture>
</p>

The scorer in [`eval`](eval) replays 9 automatically labelled recordings through the detector and scores it against six acceptance criteria. The current detector beats the previous one on every measured criterion and still detects the same 13 of 30 reference passes of people and vehicles, but it is not yet at target. An alarm manager with persistence, deduplication and a budget of 2 alarms per 10 minutes ([`alarms.py`](edge/src/firepoint_edge/alarms.py)) is built and tested but not yet wired into the node. On the Pi 5 a frame takes 16 ms at the median and 21 ms at the 95th percentile.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/offline-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/offline-light.svg">
    <img src="docs/images/readme/offline-light.svg" width="880" alt="Live offline test on the Raspberry Pi 5. All outbound traffic was dropped for 180 seconds. A person crossing the view 17 seconds in was detected and queued on the node. The link returned at 180 seconds and the item reached the ground station at 198 seconds with its original observation time.">
  </picture>
</p>

The same behaviour is covered by [`test_node_end_to_end_offline_then_sync`](edge/tests/test_edge.py).

## Limitations

- The Kurbas-640 streams 8-bit video with in-camera gain control over USB, so the node reports contrast above the scene as a median-based z-score, never a temperature.
- The bench rig has no GNSS receiver. Ground detections sit at the entered rig position with a 100 to 150 m radius, labelled as entered.
- No published method detects a single blocked road from Sentinel-1 or Sentinel-2 at 10 m. Road layers are labelled `unverified_satellite_indication`; the operator grades passability after the camera has looked.
- Confidences are heuristic, not calibrated probabilities. The placebo run is the only built-in check until a labelled backtest exists.
- The node does not yet read its camera tasks from the ground station; they reach the operator.
- The static-object detector for access corridors is tested on synthetic scenes only. No recording with a real object in a corridor exists.
- Drone geolocation from a MAVLink pose ([`geoloc.py`](edge/src/firepoint_edge/geoloc.py)) is off by default and has never flown.

## Repository

| Path | What it is |
|---|---|
| [`src/firepoint_eo`](src/firepoint_eo) | Satellite screening: Copernicus clients with a content-addressed cache, Sentinel-1/2/3 detectors, access routes, fusion, the evidence contract. Python. |
| [`edge`](edge) | Thermal node for the Raspberry Pi 5: detector, tracker, offline outbox and sync, local status page, systemd deployment. Python, OpenCV. |
| [`ground`](ground) | Ground station: FastAPI, Postgres with PostGIS, S3, NATS JetStream, fusion worker, Caddy, Prometheus and Grafana in Docker Compose. |
| [`ground/web`](ground/web) | Operator console: React, MapLibre, TanStack Query, shadcn/ui, with architecture tests that keep its layers apart. |
| [`eval`](eval) | Reference labelling and scoring of the thermal detector on recorded clips. |
| [`configs`](configs) | Synthetic screening area and designated sites. |
| [`docs/images/readme`](docs/images/readme) | The figures in this README and the script that draws them. |

## Team

Team Warhammer NASA 40k.

| | Role |
|---|---|
| Bogdan Nahornyy | Coordinator. First build of the screening, edge and ground packages; infrastructure |
| Denys Lysenok | Operator console, design, thermal node, evaluation |
| Andrii Savenko | Backend, road and access screening |
| Mariia Chornonoh | Research and pitch |

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]' -e './edge[desktop,dev]' -e './ground[dev]' -e './eval[dev]' mypy
.venv/bin/python -m pytest -q tests
(cd edge && ../.venv/bin/python -m pytest -q)
(cd ground && ../.venv/bin/python -m pytest -q)
(cd eval && ../.venv/bin/python -m pytest -q)
.venv/bin/ruff check . && .venv/bin/mypy
(cd ground/web && npm ci && npm run verify)
```

The figures in this README are generated by [`render.py`](docs/images/readme/render.py) (`pip install fonttools brotli`; it looks for e-Ukraine and JetBrains Mono in `FONT_DIRS`).

Python tests never touch the network; the console test that compares its components with the shadcn registry does. Ground tests that need PostGIS run when `FP_TEST_DATABASE_URL` points at one and are skipped otherwise. [CI](.github/workflows/ci.yml) runs all of the above on every push and pull request.

## Data and attributions

- Screening outputs and the console basemap contain modified Copernicus Sentinel data.
- Map data © OpenStreetMap contributors; vector basemap by Protomaps.
- Typefaces: e-Ukraine and e-Ukraine Head by the Ministry of Digital Transformation of Ukraine, JetBrains Mono by JetBrains under the SIL Open Font License; the console uses B612 and Geist.
- "Sign in with Microsoft" is used under the Microsoft identity platform branding guidelines.
- Third-party notices are in [NOTICE](NOTICE).

## License

[Apache License 2.0](LICENSE). © 2026 the Fire Point authors.
