# firepoint-eo: satellite screening for the Fire Point thermal-intelligence challenge

Copernicus data tells a field operator **where to point the thermal camera first**. Three Sentinel
missions run at three scales, they are fused into one ranked inspection queue, and nothing is decided
automatically: every candidate starts as `pending_review` (challenge requirement R5).

The workflow is satellite first, camera second. The satellite stage screens the OpenStreetMap access routes of
every designated delivery or emergency site for suspected obstructions, estimates which sites lose access and how
long the detour is, and turns each suspect road segment into a **camera task**: a look-at point on the road, the
road's axis, a 150 m corridor polygon and a checklist of what to look for. The ground station serves the tasks
(`GET /api/v1/camera-tasks`, and per device `GET /api/v1/devices/{id}/camera-tasks`) and the dashboard shows them
in the detection detail. The operator, not the satellite, grades passability after the camera has looked.

| Mission | What it sees | Scale | When | Evidence kind |
|---|---|---|---|---|
| Sentinel-3 SLSTR FRP | active fires, fire radiative power (MW) | ~1 km | ~4 passes a day, **day and night** | `frp_hotspot` |
| Sentinel-2 L2A SWIR | active fire pixels (NHI), burn scars (dNBR) | 20 m | every 2-5 days, daylight, cloud-free | `active_fire`, `burn_scar` |
| Sentinel-1 GRD | structural change (PWTT on gamma0, 3 viewing geometries) | 10 m | every 6 days, **any weather, day/night** | `backscatter_change` |
| Sentinel-1 GRD on roads | unsmoothed PWTT z on road pixels (debris, collapse onto the carriageway) | 10 m | same passes, no extra cost | `backscatter_change`, `attrs.scope = "road"` |
| Sentinel-2 L2A on roads | road-surface spectral change, B02-B12 | 10 m | every 2-5 days, daylight, cloud-free | `road_surface_change` |

```mermaid
flowchart LR
  S3[S3 FRP hotspots<br/>OData + S3 eodata] --> S2[S2 burn / active fire<br/>Process API]
  S3 --> F
  S2 --> F[Fusion<br/>two-tier clustering<br/>noisy-OR confidence]
  S1[S1 PWTT multi-track<br/>Process API] --> F
  P[Placebo control<br/>fake event date] -. down-weights S1 .-> F
  OSM[OSM + designated sites] --> F
  R[OSM road network<br/>access routes per site] --> S2R[S2 road-surface change]
  R --> S1R[S1 z sampled on roads]
  S1 --> S1R
  S2R --> A[Access stage<br/>suspect segments, detours]
  S1R --> A
  S1 --> A
  S2 --> A
  A --> F
  A --> T[camera_tasks.geojson<br/>look-at, corridor, checklist]
  F --> Q[candidates.geojson<br/>ranked queue, pending_review]
  Q --> G[Ground station<br/>/api/v1/camera-tasks]
  T --> G
  G --> D[Operator dashboard]
  G -. task list, edge integration pending .-> P[Pi thermal node]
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
[roads]      enabled = true  margin_m = 1500  gateway_min_m = 1000  max_routes = 4  site_ring_m = 300  max_sites = 8
             s1_sampling = true  s2_change = true  s2_pre_days = 60  s2_post_days = 25
[validation] placebo_days = 30  min_real_to_placebo = 2.0  failed_weight = 0.5
```

## Outputs (`<out>/`)

- `candidates.geojson`: the inspection queue. Each feature has `rank`, `score` (0-100, relative within the run),
  `confidence` (0-1), `sensors`, `first_observed`/`last_observed`, `position_uncertainty_m`, `nearest_site`,
  `rationale` (why it ranks where it does) and the full `evidence` list with scene IDs. Contract: `contract.py`, `SCHEMA_VERSION`.
- `screen_manifest.json`: status per stage, errors, placebo verdict, config + digest, git commit/dirty flag,
  metrics (cache hits/misses, HTTP codes, estimated processing units, stage timings).
- `s1/`, `s2/`, `s3_hotspots.geojson`, `s1_placebo/`: per-sensor artefacts (GeoTIFF, GeoJSON, quicklook PNG).
  `s1/point_z.tif` is the unsmoothed per-pixel z that the road sampler reads.
- `s2_roads/`: `road_change.geojson` (road-surface change components), `road_change_z.tif`, `s2_roads_manifest.json`
  (scenes used, road-pixel cloud-free fractions, leave-last-out placebo).
- `access/road_segments.geojson`: every corridor segment with `criticality`, `obstruction_likelihood`, `indication`
  (`no_indication` / `possible_obstruction` / `likely_obstruction`), `fire_nearby` and the evidence that touches it.
- `access/routes.geojson`: each site's approach routes, `baseline` and `avoiding_suspects`.
- `access/camera_tasks.geojson`: the camera task list in inspection order (corridor polygons with properties).
- `access/sites_access.json`: per site `status` (`no_indication`, `suspect_nearby`, `access_reduced`,
  `detour_needed`, `no_alternative_found`, `off_network`), length of the cheapest baseline and alternative route,
  and `detour_m`: the extra travel cost in road-class-weighted metres (never negative).
- Candidates in `candidates.geojson` carry `camera_task` (a `road_check` for suspect road segments, otherwise a
  `site_check` with look-at point and radius) and, on access routes, an `access` block. Schema version 1.1.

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

### Access routes and road obstructions

- **Road network**: OSM ways tagged `highway` = motorway … track (and `_link`), without private access, parking aisles
  or driveways, split into segments at junctions. Cached by query, so it replays offline.
- **Access routes**: for each operator-designated site (else OSM health, emergency, shelter, water and energy sites
  with weight ≥ 0.7) the network is searched from the nearest road node with Dijkstra, cost = length × road-class
  factor (1.0 primary … 3.0 track). One gateway per compass octant is taken on the arterial network
  (motorway/trunk/primary/secondary) at least `gateway_min_m` away, routes sharing more than 70 % of their length
  with a shorter one are dropped, and up to `max_routes` remain. Segment criticality = Σ over sites of site weight ×
  share of that site's routes using the segment; segments within `site_ring_m` of a site count at least half the
  site weight.
- **S2 road-surface change**: per road pixel and band (B02 B03 B04 B08 B11 B12),
  z = (post − median_pre) / max(1.4826·MAD_pre, 0.01 + 0.05·median_pre); score = RMS of the six z. A pixel is flagged
  when score ≥ 3 and its robust z against all road pixels of the same scene pair is ≥ 4, which cancels illumination
  and atmosphere differences between dates. Pixels with pre-event NDVI > 0.45 (tree canopy over the street) and
  pixels not clear in SCL (4, 5, 7) are skipped. Two or more connected flagged road pixels are one item.
  Leave-last-out placebo: the newest pre-event scene scored against the older ones gives the false-alarm count
  for this AOI and season; below `min_real_to_placebo` the items are down-weighted. Confidence is capped at 0.5.
- **S1 on roads** (PWTT method only): the unsmoothed PWTT z (before the 50-150 m smoothing, which erases road-scale change) ≥ 3.3 on
  ≥ 2 connected road pixels. Confidence is capped at 0.35. The S1 placebo run is sampled the same way and a road
  ratio below `min_real_to_placebo` down-weights these items separately from the S1 zones.
- **Obstruction likelihood** of a segment: noisy-OR across sensors (max within a sensor) of confidence × kind weight
  (road-surface change and backscatter change 1.0, S2 active fire 0.6, burn scar 0.4), × 0.7 when the footprint
  touches the carriageway buffer but not the centreline. Coarse S3 pixels only set `fire_nearby`.
  ≥ 0.2 is a possible obstruction and becomes a camera task, ≥ 0.5 a likely one.
- **Route impact** follows SURE-PATH (HeiGIT with the Logistics Cluster): suspect segments are removed and each
  affected site's routes are searched again to the same class of gateway (arterial if the baseline reached one, so a
  dead-end street never counts as an alternative), giving the detour or `no_alternative_found`.
- **Ranking**: a candidate on an access route is boosted by 1 + min(criticality, 1) × obstruction likelihood (at most
  2×, comparable to the site-proximity factor), and its
  rationale names the road and the sites it serves.
- **Limits**: no published method detects a single blocked road from Sentinel-1/2 at 10 m (S1 road damage at 87 %
  overall accuracy needed 530 km of field data; S1 flood-exposed roads reached F1 0.36). The output is therefore
  a screening indication, `status: unverified_satellite_indication`, never a passability grade. Narrow residential
  streets are one 10 m pixel wide or less, trees and shadows hide them in optical data, and S2 needs a cloud-free
  pass after the event. The thresholds are heuristic and uncalibrated until a labelled backtest exists.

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
.venv/bin/pytest -q          # 52 tests, no network
.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests
```
