# firepoint-eo: satellite screening for the Fire Point thermal-intelligence challenge

Copernicus data tells a field operator **where to point the thermal camera first**. Three Sentinel
missions run at three scales, they are fused into one ranked inspection queue, and nothing is decided
automatically: every candidate starts as `pending_review` (challenge requirement R5).

| Mission | What it sees | Scale | When | Evidence kind |
|---|---|---|---|---|
| Sentinel-3 SLSTR FRP | active fires, fire radiative power (MW) | ~1 km | ~4 passes a day, **day and night** | `frp_hotspot` |
| Sentinel-2 L2A SWIR | active fire pixels (NHI), burn scars (dNBR) | 20 m | every 2-5 days, daylight, cloud-free | `active_fire`, `burn_scar` |
| Sentinel-1 GRD | structural change (PWTT on gamma0, 3 viewing geometries) | 10 m | every 6 days, **any weather, day/night** | `backscatter_change` |

```mermaid
flowchart LR
  S3[S3 FRP hotspots<br/>OData + S3 eodata] --> S2[S2 burn / active fire<br/>Process API]
  S3 --> F
  S2 --> F[Fusion<br/>two-tier clustering<br/>noisy-OR confidence]
  S1[S1 PWTT multi-track<br/>Process API] --> F
  P[Placebo control<br/>fake event date] -. down-weights S1 .-> F
  OSM[OSM + designated sites] --> F
  F --> Q[candidates.geojson<br/>ranked queue, pending_review]
  Q --> D[Operator dashboard / Pi thermal node]
```

## Install

```sh
cd firepoint
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e '.[dev]'
```

Credentials stay outside the repo (never in configs, logs or manifests):

- `~/.config/cdse/sentinelhub.env`: `SH_CLIENT_ID=…`, `SH_CLIENT_SECRET=…` (Sentinel Hub OAuth client)
- `~/.config/cdse/s3.env`: `CDSE_S3_ACCESS_KEY=…`, `CDSE_S3_SECRET_KEY=…` (CDSE eodata S3 keys)

Both files `chmod 600`. Environment variables with the same names take precedence.

## Run

```sh
# Full screening from a config (exit 0 = ok, 3 = degraded: a sensor failed, the others still ran)
.venv/bin/firepoint-eo screen configs/example.toml

# Replay with no network (everything is in the content-addressed cache)
.venv/bin/firepoint-eo --offline screen configs/example.toml

# Single tools
.venv/bin/firepoint-eo scenes --bbox 30.660,49.725,30.715,49.758 --start 2026-08-01 --end 2026-09-11
.venv/bin/firepoint-eo fires  --bbox 30.4,49.5,30.9,50.0 --start 2026-08-10 --end 2026-08-25 --out fires.geojson
.venv/bin/firepoint-eo burn   --center 49.7415,30.6875 --radius-m 2000 --event 2026-08-15T06:00:00 --frp fires.geojson --out out/s2
.venv/bin/firepoint-eo change --center 49.7415,30.6875 --method pwtt --event 2026-08-15T06:00:00
```

Add `--log-format json` for structured logs. Run from the repo root so the default `data/firepoint/` paths resolve.

## Config (TOML, unknown keys are rejected)

```toml
name = "example-site"
[aoi]        center = [49.7415, 30.6875]   radius_m = 2000     # or bbox = [min_lon, min_lat, max_lon, max_lat]
[event]      time = "2026-08-15T06:00:00Z"
[output]     dir = "data/firepoint/screen/example-site"
[sites]      osm = true   designated = "sites.geojson"      # Point features: name, kind, weight (1.0 = delivery site)
[s1]         method = "pwtt"  before_days = 90  max_before = 15  min_coverage = 0.95
[s2]         pre_days = 60  post_days = 25  fire_days_after = 3
[s3]         hours_before = 24  days_after = 7
[validation] placebo_days = 30  min_real_to_placebo = 2.0  failed_weight = 0.5
```

## Outputs (`<out>/`)

- `candidates.geojson`: the inspection queue. Each feature has `rank`, `score` (0-100, relative within the run),
  `confidence` (0-1), `sensors`, `first_observed`/`last_observed`, `position_uncertainty_m`, `nearest_site`,
  `rationale` (why it ranks where it does) and the full `evidence` list with scene IDs. Contract: `contract.py`, `SCHEMA_VERSION`.
- `screen_manifest.json`: status per stage, errors, placebo verdict, config + digest, git commit/dirty flag,
  metrics (cache hits/misses, HTTP codes, estimated processing units, stage timings).
- `s1/`, `s2/`, `s3_hotspots.geojson`, `s1_placebo/`: per-sensor artefacts (GeoTIFF, GeoJSON, quicklook PNG).

## Method and its known limits

- **S1 PWTT** (Ballinger 2024) per relative orbit, combined across tracks. Two deliberate deviations from the
  reference, both covered by tests: t is mapped to an equivalent z before Stouffer (raw t with df~5-10
  crosses 3.3 on pure speckle), and with one post scene the pooled pre variance uses df = n_pre - 1.
  Scene QC drops acquisitions with gaps (<98% of AOI valid); tracks must cover ≥95% of the AOI.
- **Placebo control**: the same S1 run with the event moved back N days. On both validated cases
  (Case A and Case B below) the placebo produced more zones than the real event, so S1 alone is **not**
  evidence of a strike at those sites; its weight is halved automatically and the reason is in each item.
- **S2**: NHI active fire picks up cloud edges and metal roofs. Guards: B12 > B8A, SCL 9/10/11 excluded,
  pixels hot before the event removed, 3-day window. dNBR in autumn mostly measures harvest, so a scar
  only counts when thermal evidence (S2 fire or S3 FRP) is within 300 m.
- **S3 FRP** pixels are ~1 km: they *support* sharp clusters inside their circle and never merge them.
- **Confidence values are heuristic**, not calibrated probabilities. Calibrating them needs a labelled
  backtest (UNOSAT damage assessment points); see `sources.py`.
- Sentinel-1 at 10-20 m cannot see damage inside buildings, single vehicles or poles. That is the job of
  the ground thermal camera, which is the reason this module exists.

## Validated cases (real data, 2026)

Case identities, dates and coordinates are withheld under martial-law publication restrictions; the configs for these runs are kept outside the public repository, and `configs/example.toml` is a synthetic stand-in.

| Case | S3 | S2 | S1 | Result |
|---|---|---|---|---|
| Case A: industrial fire, Kyiv oblast, autumn 2026 | 2 hotspots 08:00 UTC, 22-24 MW | active fire + smoke at the complex ~09:00 UTC | 8 zones, placebo failed | #1 candidate seen by all three, confidence 0.96 |
| Case B: night event at an energy facility, Kyiv oblast, autumn 2026 | no overpass during the event | no fire | 7 zones, placebo failed | S1 only, confidence 0.22: correctly *not* confident |

## Quotas

Sentinel Hub free tier: 10,000 requests and 10,000 processing units per month. A 2.4 km PWTT run with
90 days of reference on 3 tracks costs about 100-150 PU on the first run and 0 on replays (cache).
S3 FRP reads ~0.6 MB per overpass from S3 and uses no Sentinel Hub quota. The manifest reports
`pu.estimate` per run (upper bound; the dashboard is authoritative).

## Development

```sh
.venv/bin/pytest -q          # 23 tests, no network
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests
```
