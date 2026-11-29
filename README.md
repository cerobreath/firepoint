# Fire Point: space-to-ground thermal intelligence

Emergency Sky tells an operator **where to send a thermal camera first, and what it saw there**. After a
disruption, Copernicus data (Sentinel-3 fire radiative power, Sentinel-2 active fire, burn scars and road-surface
change, Sentinel-1 radar change) is screened around designated civilian delivery and emergency-response sites. The
access routes to each site come from OpenStreetMap, satellite changes on those routes become **camera tasks**, and
everything is fused into one ranked inspection queue. A Raspberry Pi 5 with a Kurbas-640 thermal camera detects
anomalies onboard, keeps working without a link and syncs when the link returns. The operator sees satellite and
ground observations on one offline-capable map, with timestamps, position source and uncertainty radius, and
decides: every item starts as `pending_review`, and every decision goes into a hash-chained audit log. Nothing is
decided automatically.

Built by team Warhammer NASA 40k for the Fire Point challenge of the 12th CASSINI Hackathon (Ukraine,
27-29 November 2026). [SUBMISSION.md](SUBMISSION.md) maps every challenge requirement to the code and states the
limits.

## How it fits together

```mermaid
flowchart LR
  subgraph EO["Satellite screening · src/firepoint_eo"]
    S3[Sentinel-3 SLSTR FRP] --> FU[Fusion and ranking]
    S2[Sentinel-2 L2A] --> FU
    S1[Sentinel-1 GRD PWTT] --> FU
    OSM[OSM roads and sites] --> AC[Access routes and camera tasks]
    AC --> FU
  end
  subgraph EDGE["Edge node · edge/"]
    CAM[Kurbas-640] --> DET[Detector and tracker]
    DET --> OUT[(SQLite outbox)]
  end
  subgraph GROUND["Ground station · ground/"]
    API[FastAPI] --> DB[(PostGIS)]
    API --> BUS[NATS JetStream] --> W[Fusion worker]
    UI[Operator console · ground/web]
  end
  FU -- screens:import --> API
  OUT -- evidence:batch, heartbeat, live frames --> API
  API -- SSE --> UI
```

All three packages speak one contract, `src/firepoint_eo/contract.py`: every piece of evidence carries when (UTC),
where (WGS84 geometry), how sure about the place (`position_uncertainty_m`) and how sure about the claim
(`confidence`), under a deterministic UUIDv5 id so re-runs and re-syncs are idempotent. The details are in
[docs/architecture.md](docs/architecture.md).

| Component | Path | Runs on | Guide |
|---|---|---|---|
| Satellite screening (`firepoint-eo`) | `src/firepoint_eo`, `tests`, `configs` | laptop or server, Python 3.12+ | [docs/satellite-screening.md](docs/satellite-screening.md) |
| Edge node (`firepoint-edge`) | `edge/` | Raspberry Pi 5, Raspberry Pi OS | [edge/README.md](edge/README.md) |
| Ground station (`firepoint-ground`) | `ground/` | Docker Compose | [ground/README.md](ground/README.md) |
| Operator console | `ground/web/` | browser, served by the ground station | [docs/design/README.md](docs/design/README.md) |
| Demo snapshot export and restore | `ground/deploy/handoff/` | the ground station host | [ground/deploy/handoff/README.md](ground/deploy/handoff/README.md) |

## Quick start: synthetic demo stack

Needs Docker with Compose. Everything below is synthetic and runs without Copernicus credentials.

```sh
cd ground
make dev     # .env with random local secrets, the full stack and Vite with hot reload
make seed    # a synthetic screening run (8 incidents, S1/S2/S3, 4 sites) through screens:import
open http://localhost:5173
```

`make verify` runs the console's typecheck, lint, unit and architecture tests. The production-like stack is
`docker compose up -d --build` in `ground/` (console on http://localhost:8080, Grafana on :3000); see
[ground/README.md](ground/README.md).

## End to end

Commands run from the repository root, so the default `data/firepoint/` paths resolve. `data/` is ignored by Git.

```sh
# 1. Ground station and console
cp ground/.env.example ground/.env                     # replace every change-me
docker compose -f ground/compose.yaml up -d --build
ground/deploy/basemap/fetch_assets.sh                  # once, needs internet; the map is offline afterwards

# 2. Satellite screening (Copernicus Data Space credentials in ~/.config/cdse/*.env)
uv venv --python 3.13 .venv && uv pip install --python .venv/bin/python -e '.[dev]'
.venv/bin/firepoint-eo screen configs/example.toml
uv venv --python 3.13 ground/.venv && uv pip install --python ground/.venv/bin/python -e . -e './ground[dev]'
ground/.venv/bin/firepoint-ground import-screen data/firepoint/screen/example-site --api http://localhost:8080 --token <operator>
ground/.venv/bin/firepoint-ground import-sites configs/designated-sites-demo.geojson --api http://localhost:8080 --token <operator>

# 3. Edge node on the Pi
docker compose -f ground/compose.yaml run --rm -T worker device add fp-edge-01 --label "Pi 5 bench rig"   # token shown once
./edge/deploy/deploy.sh pi@<pi-host>
```

## Data in this repository

- `configs/example.toml` and every fixture, seed and test location are **synthetic**. The repository holds no data
  from real events.
- `configs/designated-sites-demo.geojson` holds placeholder demo sites, not real facilities.
- Real screening configs go to `configs/cases/` and LAN overrides to `ground/compose.lan.yaml`; both are ignored by Git.
- Credentials stay outside the repository: Copernicus keys in `~/.config/cdse/*.env`, ground secrets in
  `ground/.env` (template `ground/.env.example`), the edge token in `/etc/firepoint-edge/secrets.env` on the Pi.

## Tests

```sh
.venv/bin/pytest -q                                   # satellite screening, no network
(cd edge && .venv/bin/python -m pytest -q)            # edge node
(cd ground && .venv/bin/pytest -q)                    # ground station; PostGIS tests need FP_TEST_DATABASE_URL
(cd ground && make verify)                            # operator console
```

## Documentation

| Document | What it covers |
|---|---|
| [SUBMISSION.md](SUBMISSION.md) | challenge requirements, evidence, evaluation method, limits, pre-weekend and weekend work |
| [docs/architecture.md](docs/architecture.md) | data flow, the evidence contract, ground services, review and audit, offline operation |
| [docs/satellite-screening.md](docs/satellite-screening.md) | the Copernicus screening: install, config, outputs, method and limits |
| [edge/README.md](edge/README.md) | the Pi node: detector, deployment, sync protocol, heartbeat, live view |
| [ground/README.md](ground/README.md) | the ground station: run, API, audit chain, sign-in, offline basemap |
| [docs/design/README.md](docs/design/README.md) | the Emergency Sky operator console: screen map, frontend brief, live camera |

## Credits

Contains modified Copernicus Sentinel data 2026, processed through the Copernicus Data Space Ecosystem. Map data
© OpenStreetMap contributors (ODbL); basemap tiles by Protomaps.

Team Warhammer NASA 40k: Bogdan Nahornyy, Denys Lysenok, Andrii Savenko, Mariia Chornonoh.
