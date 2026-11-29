# firepoint-edge: onboard thermal anomaly detection on Raspberry Pi 5

The ground half of the Fire Point challenge (R2 onboard processing, R4 offline-first, R5 human review).
It reads the thermal camera, flags anomalies, and emits the same `Evidence` contract as the satellite
screening (`firepoint_eo.contract`, kind `thermal_anomaly`, sensor `thermal-ground`), so the dashboard
fuses ground and space observations without adapters.

```mermaid
flowchart LR
  CAM[USB thermal 640x512@50<br/>/dev/thermal] --> MTX[MediaMTX<br/>RTSP :8554]
  MTX --> DET[Detector<br/>AGC compensation<br/>static + motion]
  DET --> TRK[Tracker<br/>N-of-M confirm<br/>region cooldown]
  TRK --> OB[(SQLite WAL outbox<br/>idempotent)]
  OB --> SY[Syncer<br/>backoff + jitter] -->|POST /api/v1/evidence:batch| SRV[Ground server]
  DET --> HTTP[Local HTTP :8090<br/>preview, status, metrics]
```

## What the camera can and cannot do

The module (USB `5474:ffff`, 640x512, 8-bit YUYV) is **not radiometric**: in-camera AGC rescales every frame
and DDE sharpens edges (intel `f272add2`). Pixel values are not temperatures. The detector therefore reports
**contrast above the scene** (`magnitude` in robust z units, `relative_only: true`), and the UI must say
"relative anomaly", never °C.

## Detector

1. AGC compensation on **background pixels only** (Yalcin, Collins & Hebert, CVIU 2007): last frame's
   foreground and clipped pixels are excluded, percentiles come from a blurred frame (DDE is local); an
   abrupt gain change between frames is an AGC jump and that frame is skipped.
2. Static hotspots: seeds = robust z against the frame (median/MAD) **and** white top-hat contrast;
   hysteresis grows each seed over the connected warm region, so large objects are found whole. A grown
   region larger than 25% of the frame (warm ground under a cold sky) is treated as scene: hotspots inside
   it are searched against the region's own median/MAD, so the frame is not dropped as an AGC shock.
3. Warm movers: per-pixel EMA background with selective update (foreground does not leak into the model).
4. Blob merge: touching (gap <= 12 px) or nested blobs are one object (body + feet).
5. Camera ego-motion: phase correlation, accepted only if the shift explains most tiles of the frame
   (a large moving person is not a camera move); alerts pause and the background model resets. Once the
   camera has been still for 2 s, a net displacement up to 32 px (a shake or a bump) keeps tracks, alert
   cooldown regions and the record of where people stood. Tracks follow detections throughout the pause,
   with the camera displacement removed from their histories, so people who keep walking retain their
   identities. Decisions stay paused. A larger move is a new view: image state resets and objects in view
   alert again. A resolution change also resets the detector, tracks and image state; ground dedupe survives.
6. Tracker: IoU with a size gate (no identity switch onto a smaller imprint), N-of-M confirmation,
   re-identification within 3 s gated on similar size and peak contrast (a new object appearing where a
   track ended gets its own track), 60 s alert cooldown per image region, operator ignore zones. The
   cooldown counts an alert of the other kind (static after moving, or the reverse) as a repeat only when
   its contrast is within 1.1x of the alerted one (the same person standing still or walking off); a
   fire started near where an intruder was alerted is hotter than the person and alerts. Moving-after-moving
   repeats must also share the track identity; a different intruder nearby gets its own alert. A static alert
   near an alerted hotspot is a repeat unless its track was born by merging with that hotspot's track
   (a fire joining it). An already-alerted static track is checked for growth: bbox area at least 1.5x or
   per-frame peak contrast at least 1.25x its alert baseline, sustained for `verify_s` (3 s), triggers one
   further verification and can alert once more. Mean contrast must remain at least 0.6x the baseline to
   exclude segmentation bloating into background. The ratios are configurable as `static_growth_ratio`
   and `static_contrast_rise_ratio`; the existing detector thresholds are unchanged.
   Merges and splits: when a track loses its blob because it merged with a nearby warm object or split
   off from it, the new track born there inherits the "already alerted mover" identity (a split passes
   one per fragment, largest first; a merge carries all). A moving fragment that carries it is not
   alerted again, nor is a static one whose peak contrast stays below 1.1x the person's (the person
   standing still); hotter static fragments (a fire left behind) are judged by the rules below.
7. Decisions per confirmed track:
   - moving -> alert, unless it is a **reflection**: weaker than a brighter track and motion-locked to it
     (LWIR glass/mirror reflections are specular: Liu & Vondrick 2023). Mirrored motion (one axis
     flipped) allows up to 0.6 of the source contrast; same-direction motion only up to 0.35, because two
     people walking side by side move the same way and have similar contrast, while glass reflects only
     ~5-15% in LWIR;
   - static -> observed 3 s, suppressed as **residual heat** if a Newton-cooling fit of ln(contrast) shows
     >10% loss, or if it was born where a person stood within 120 s and is not warming (provenance rule:
     imprints can only cool, often too slowly to measure in 3 s). The provenance rule applies only to a
     patch whose peak contrast is below 0.8 of the contrast that person had there: an imprint cannot be
     hotter than the body that heated it, while a fire or device left behind usually saturates;
   - anything weaker than z = 5 is shown in the preview and kept under watch: once its median per-frame
     peak stays at z >= 5 for 1 s it is verified again (same rules as above) and can alert;
   - a track that disappears before its decision keeps its place in the queue while it can still be
     re-identified, and is decided when it comes back.

Why "relative anomaly" is legitimate: ASTM E1934 distinguishes **qualitative** thermographic surveys
(anomalies without temperatures) from quantitative ones, and ANSI/NETA MTS rates findings by delta-T
between similar components. The node performs a qualitative survey and reports contrast above the scene.

Measured on the team Pi 5 (8 GB, no cooler) with the live camera, at commit d48855a (before the
2026-11-28 review fixes): **~10 fps processed, 15-17 ms p50 per frame**, ~30% of one core. Recorded clips:
6 alerts each, all z >= 6; 7 imprints suppressed on clip60b; 0 false camera moves on static clips.
The review fixes were checked on synthetic scenes only (`tests/test_edge.py`); re-run `replay` on the
recorded clips to refresh these numbers. On x86 the fixes left detector latency unchanged on normal
frames and add ~1.4 ms on frames where a warm region covers more than 25% of the view.

## Access obstruction detector

Optional fixed-camera monitoring flags stationary objects in delivery/emergency-access corridors, including at
night. With no corridors it is off. Uncomment the `[[corridor]]` example in `deploy/edge.example.toml`, or append:

```toml
[[corridor]]
id = "gate-north"
name = "North gate driveway"
site_name = "Aid point A"
polygon_px = [[180, 250], [470, 250], [600, 511], [60, 511]]
lat = 49.7425
lon = 30.6771
position_uncertainty_m = 20.0
min_area_px = 120
alarm_s = 30.0
clear_s = 10.0
```

Polygons use full-resolution pixels (640×512). Lat/lon and uncertainty locate the ground corridor;
`position_source` inherits `[site].source` unless overridden. `min_area_px` defaults to `[detector].min_area` (40);
set it from object size at the corridor's image scale. Multiple `[[corridor]]` tables are supported.

Method: an EMA adaptation of [Porikli, Ivanov & Haga (2008), DOI 10.1155/2008/197875](https://doi.org/10.1155/2008/197875).
Compare the frame against both backgrounds **before** updating either. Long foreground AND short background
accumulates capped evidence in seconds; other pixels decay. Default short time constant is 3 s and long is
90 s (30:1); therefore alarm time includes short-model assimilation plus `alarm_s`, rather than exactly
30 s from placement. Updates use `alpha = 1-exp(-dt/tau)`. Timestamp-based updates and contextual removal
checks follow [Tian et al. (2011), DOI 10.1109/TSMCC.2010.2065803](https://doi.org/10.1109/TSMCC.2010.2065803).
These papers use richer models and classifiers; this implementation does not reproduce their accuracy claims.
[PETS 2006](https://publications.idiap.ch/downloads/papers/2006/smith-PETS-2006.pdf) supplies a 30 s
unattended-luggage alarm precedent, not a universal obstruction threshold.

A 5 s temporal-median warm-up emits no alarms. For a known empty corridor, commission a grayscale image
from the same camera, resolution and viewpoint before starting the node:

```bash
firepoint-edge commission-corridors edge.toml empty-corridors.png
```

This HTTP-free command saves each corridor's polygon and empty-scene reference in the existing SQLite store;
matching references load on restart. Use an empty, stable image, preferably a temporal median. Without a
commissioned reference, startup removal is rejected when a component's spatial contrast falls substantially
relative to its saved background and surrounding ring. This is a conservative heuristic: startup occupancy and
new objects cannot always be distinguished from one thermal view. Warm-up alone cannot certify an empty route.

Compensation fits **current intensity against paired pixels in the fixed reference**, then inverts that fit.
The fit starts from the previous gain/offset, trims residual outliers, requires at least 50% of sampled pixels
to remain inliers and rejects saturation, invalid gains and abrupt gain changes. The reference never receives
the fitted image, avoiding gain attenuation feedback. A valid gain jump updates the estimate but skips that
frame. Rejected fits and gaps preserve models and evidence without adding time. Thermal hotspot area is not
an AGC-pause signal. Foreground thresholds are `noise_k × max(noise_floor, 1.4826 × MAD(fit residuals))`,
not a fixed number of gray levels.

`[obstruction]` parameters:

| Parameter | Default | Meaning |
| --- | --- | --- |
| `long_term_s` | 90 | Long EMA time constant; short is this / 30 |
| `noise_k`, `noise_floor` | 4, 0.75 | Robust noise multiplier and compensated-level noise floor |
| `decay_rate` | 2 | Evidence seconds removed per elapsed second outside a static foreground |
| `process_hz` | 2 | Obstruction sampling frequency, independent of camera frame rate |
| `warmup_s` | 5 | Temporal-median warm-up duration without a commissioned reference |
| `max_gap_s` | 1 | Longer input or processing gaps add no time |
| `max_gain_jump` | 0.2 | Relative gain change that skips one fitted frame |
| `removal_hold_s` | 2 | Minimum sustained contrast-drop window, also subject to corridor `clear_s` |
| `max_latch_age_s` | 300 | Re-check interval: clear low-contrast latches; retain visible ones |
| `roi_padding_px` | 64 | Context around the bounding box of all enabled corridors |

Processing uses the common bounding-box ROI, float32 evidence and OpenCV masked updates. Connected components
run only after evidence reaches an alarm threshold. Components retain their full shape, including pixels outside
the polygon; their bottom-centre pixel must lie in the corridor. This is a ground-contact approximation, not a
3D projection. Components cut off by an internal ROI boundary are rejected; enlarge `roi_padding_px` for tall
objects. Ignore zones are excluded from corridor masks and foreground candidates. Empty masks and polygons with
vertices outside the frame log errors and disable that corridor. A resolution change disables every corridor until
restart with recalibrated polygons. Every detected camera displacement is treated as a new view: drop latches,
invalidate commissioned references, re-warm, and log that corridor calibration needs checking.

Long-background updates resume for foreground with no evidence growth after at least `max(long_term_s,
2 × largest alarm_s)` seconds, so traffic and undersized regions do not freeze the model forever.
Raised regions retain saved backgrounds and a dilated mask, expanded when their static component grows.
A contrast drop below half the recorded peak starts removal confirmation; it persists while contrast remains below
75% of that peak. After `max(removal_hold_s, clear_s)` seconds, clear the entire region's evidence and rebase both
models to the current image. Gradual departures and fading footprints can therefore clear. At each maximum-age
re-check, a low-contrast region also clears. `EdgeNode.clear_obstructions(corridor_id=None)` exposes the same
rebase operation for later operator controls; it has no HTTP endpoint.

Each component emits the existing `access_obstruction` / `thermal-ground` Point contract at the corridor's
lat/lon, with magnitude/persistence rounded to milliseconds, unit `s`, and `first_seen` in UTC. The same
corridor/site, image geometry, method and latch attributes accompany a boxed full-scene JPEG. A latch is
acknowledged only after SQLite confirms the evidence exists; failed writes retain the event and its original
payload for retry. Confidence is a fixed conservative **0.5**, an uncalibrated review priority, not object-class
probability. Ground fusion retains obstruction evidence with the candidate but excludes it from fire/strike
confidence and size scoring. Status and Prometheus expose latched counts per corridor.

Limits: stationary people also qualify. Dense moving traffic is rejected while the short model still sees
motion, but a long queue stopping beyond the static interval can alarm. Thermal crossover, cold debris,
non-affine/local AGC, occlusion and wet optics can hide objects. A fading object and actual removal may be
indistinguishable: clearing is permission to re-check, not proof of passability. There are no temperatures or
guaranteed clearances. Validate event misses, false alarms per hour and time to alarm on the actual installation.

Evaluate recorded video with ground-truth event intervals in seconds from the first frame:

```json
[{"corridor_id":"gate-north","start_s":12.0,"end_s":80.0,"bbox_xywh":[250,300,60,80]}]
```

```sh
PYTHONPATH=firepoint/src:firepoint/edge/src firepoint/edge/.venv/bin/python \
  firepoint/edge/tests/replay_obstructions.py access.avi --config edge.toml --truth events.json --fps 10
```

Matching is one-to-one by corridor, time interval and optional overlapping `bbox_xywh`. Output: alarms,
time-to-alarm, detected/missed counts, false alarms/hour, duration and sample size; no pixel F-measure.
Use `[]` truth for a verified negative clip. Tests are synthetic; real-site rates and added Pi latency are unmeasured.

## Install on the Pi

```sh
./firepoint/edge/deploy/deploy.sh pi@raspberrypi.local   # rsync code, install unit, start, health check
```

- Code: `/opt/firepoint`; config: `/etc/firepoint-edge/edge.toml` (template `deploy/edge.example.toml`);
  secrets: `/etc/firepoint-edge/secrets.env` (`FIREPOINT_EDGE_TOKEN=…`, mode 600); state: `/var/lib/firepoint-edge`.
- systemd unit `firepoint-edge`: dedicated `firepoint` system user, `ProtectSystem=strict`, `NoNewPrivileges`,
  `PrivateDevices=true`, memory and CPU caps, `Restart=always`. This unit is **RTSP-only**: MediaMTX owns
  `/dev/video*` or `/dev/thermal`; the node has no camera-device access. `ExecStartPre` rejects direct-device,
  numeric-camera and file sources with an actionable error. Drone telemetry must use network MAVLink or a
  pose replay, with `mavlink-router` owning any serial device. The CLI supports direct cameras when run
  outside this unit by an account with access to that camera. Keep the unit's device sandbox enabled.
- Dependencies come from apt (`python3-opencv`, `python3-numpy`): prebuilt for aarch64 with FFmpeg.

## Position (R6)

There is no GNSS receiver on the bench rig, so `[site]` holds an **entered** position with `source = "fixed-site"`
and an uncertainty radius covering the camera's viewing range. Every evidence item carries `position_source`.
With a Galileo receiver the same fields take `source = "gnss"` (or `"galileo-osnma"` when authenticated).

## On a drone: pixel -> ground (`[platform] kind = "drone"`)

A fixed `[site]` is wrong as soon as the camera flies. With `kind = "drone"` every alert is projected onto the
ground from the vehicle pose at the **exposure** time, and the evidence becomes a footprint polygon with a
propagated 95 % radius (typically 5-15 m at 50-100 m AGL), so fusion treats the thermal camera as a sharp
locator instead of a 150 m blob.

```
FC (ArduPilot/PX4) --MAVLink--> mavlink-router --UDP 14550--> MavlinkPoseSource --> PoseBuffer (interpolated)
camera --RTSP--> detector --> decision frame (t_mono - frame_latency) --> Geolocator --> Evidence(Polygon, r95)
```

- Pose: `ATTITUDE` + `GLOBAL_POSITION_INT` (+ `GPS_RAW_INT` for fix and `h_acc`, + `GIMBAL_DEVICE_ATTITUDE_STATUS` /
  `MOUNT_ORIENTATION` with `gimbal = "mavlink"`). Rates are requested with `MAV_CMD_SET_MESSAGE_INTERVAL`.
  No 3-D fix = no pose.
- Time: FC `time_boot_ms` is mapped onto the edge monotonic clock with a sliding minimum-delay estimator; frames are
  shifted back by `frame_latency_ms` (USB + MediaMTX; **measure it**: point the camera at a blinking LED next to an
  LED driven by the FC, or film a stopwatch). At 30 deg/s yaw, 100 ms of skew = 3 deg = ~50 m at 1 km.
- Geometry: pinhole from `[camera] hfov_deg`, flat ground at AGL, rays shallower than `min_depression_deg` or longer
  than `max_range_m` are refused. Uncertainty = first-order propagation of GNSS, height, attitude, yaw, mount and
  time-skew sigmas (`sigma_*`), reported as `uncertainty_m` plus the error ellipse in `attrs.geo`.
- Never dropped, always labelled (`attrs.position_source`): `drone-projected` -> `drone-position` (ray misses
  ground) -> `drone-last-pose` (telemetry gap) -> `launch-site`.
- Repeats: alerted ground spots are remembered for `alert_cooldown_s` across camera moves (`ground_dedup_m`),
  using the same kind, contrast, identity and growth rules as image-region cooldowns.
- Flight log: `data_dir/poses/*.jsonl` at 10 Hz (audit + replay). Bench demo without a vehicle:
  `firepoint-edge replay clip.mp4 --config drone.toml --pose flight.jsonl [--pose-offset s]`.

Install `pymavlink` on the Pi (`pip install 'firepoint-edge[mavlink]'`). Prefer UDP from `mavlink-router` over a
direct serial port: the GCS keeps its link, and the systemd unit's `PrivateDevices=yes` stays intact.

Limits (honest): flat-terrain assumption (relief and roofs go into `sigma_alt_m`; a DEM lookup is the next step);
lens distortion ignored; the detector still pauses alerts while the image moves, so detection happens in hover or
slow survey, which is how an operator inspects a candidate anyway. The wire sensor stays `thermal-ground` for
contract compatibility; `attrs.platform = "drone"` tells them apart.

## Local endpoints (`127.0.0.1:8090` by default, no internet needed)

`http_bind` defaults to `"127.0.0.1"`; set it to the Pi's LAN address (or `"0.0.0.0"` for all IPv4 interfaces)
in `edge.toml` to reach preview and status from the LAN. Cross-origin access is disabled by default.
Set `http_allowed_origin = "https://ground.example.test"` to allow exactly that browser origin, including
its port if non-default. Wildcards, credentials and URL paths are rejected. CORS applies to the JPEG/MJPEG
previews as well as JSON endpoints. All local endpoints are read-only; state-changing HTTP methods are rejected.

| Path | What |
|---|---|
| `/preview.mjpg`, `/preview.jpg` | live annotated view (boxes, fps, latency, link state); the same frames the ground relay receives |
| `/api/v1/status` | fps, latency p50/p95, alerts, suppressed repeats, queue depth, link state, site |
| `/api/v1/evidence` | last 100 evidence items incl. unsynced |
| `/metrics` | Prometheus text |
| `/healthz` | 200 if a frame arrived in the last 5 s |

## Sync protocol (server side: dashboard backend)

`POST {server}/api/v1/evidence:batch` with `{"device_id", "items": [Evidence + optional crop_jpeg_b64]}` →
`200 {"accepted": [evidence_id, ...], "rejected": [{"evidence_id": "...", "reason": "..."}]}` (`rejected` is optional).
The server upserts on `evidence_id`, so retries and replays are safe. Explicit per-item rejections become local
dead letters even when their IDs also appear in `accepted` (the ground's quarantine acknowledgement).
Without a server the node runs store-only and keeps everything for later.

An HTTP 400, 409, 413, 415 or 422 rejection causes the syncer to bisect the batch. Valid sub-batches are
acknowledged immediately; individually rejected items remain in SQLite with `dead_letter_at` and an HTTP-status
reason in `last_error`, and no longer block pending items. Auth, routing, rate-limit, timeout and server failures
remain retryable. Partial acknowledgements sync only the named IDs. Duplicate inserts preserve the original
payload and delivery state. `/api/v1/evidence` exposes `_dead_letter_at` and `_last_error`, status includes
`queue.dead_letter`, and metrics includes `firepoint_edge_queue_dead_letter`. Dead letters require operator
investigation; the local HTTP service has no requeue or delete endpoint.

Evidence `bbox_xywh`, the boxed image, `observed_at` and drone projection refer to the decision frame. The
historical peak-contrast box is retained separately as `peak_bbox_xywh`; absent tracks wait until seen again.

## Heartbeat

Every 10 s a separate thread (`heartbeat.py`) posts a subset of `/api/v1/status` to
`POST {server}/api/v1/devices/heartbeat` with the same `X-Device-Id` and bearer token as evidence sync:
`device_id, version, fps, latency_ms_p95, link, queue_pending, camera_moves, active_tracks, last_frame_age_s,
sync_online, site, platform, suppressed{repeats, residual_heat, reflection, weak, ground_repeats}`. The ground keeps
the last one and marks the node `online` (< 30 s), `degraded` (30-50 s) or `offline` (≥ 50 s), following Kubernetes
node heartbeats (sources in the ground README, «Standards behind the operator features»). So the operator sees fps,
latency, queue depth and link state without reaching the node's LAN port, and a dead node shows up within 50 s even
when it has nothing to report.

Failures back off like evidence sync (exponential with full jitter, capped at 60 s, never shorter than the interval)
and are visible in `/api/v1/status` under `heartbeat`; the thread never touches the frame loop.

The heartbeat also carries `preview_url`, the node's LAN `/preview.mjpg`: `preview_url` from `edge.toml` if set,
else `http://<http_bind>:<http_port>/preview.mjpg` when bound to one address, else the address of the interface
that routes to the ground server (no DNS lookup, no packet sent). It is left out when only loopback is found.

## Live view through the ground (R2, R4)

In the field the Pi is behind NAT, so the operator console cannot open `/preview.mjpg`. The ground relays it on
demand: each heartbeat reply carries `stream_fps`, `0` while nobody watches and 4 by default while somebody does.

`live.py` runs a `frame-pusher` thread that, while `stream_fps > 0`, takes the same annotated frame
`/preview.mjpg` serves, scales it to at most 640 px wide (JPEG quality 70) and posts it to
`POST {server}/api/v1/devices/{device_id}/frames` with `Content-Type: image/jpeg`, `X-Captured-At` (the frame's
capture time, UTC) and `X-Frame-Seq`. It never queues: each push sends the newest frame, frames produced while a
push is in flight are skipped (`live.skipped` in `/api/v1/status`), and the same frame is never sent twice. The
frame loop only swaps the preview bytes under the existing lock, so a slow or dead link cannot stall detection.
Failures back off exponentially (0.5 s doubling to 30 s, half jitter). The reply of every push carries the
current `requested_fps`, so the node stops within one push after the last viewer leaves instead of waiting up to
10 s for the next heartbeat; at `0` the thread sleeps until a heartbeat asks again. With no watcher the link
carries no video at all (R4).

Metrics: `firepoint_edge_live_requested_fps`, `firepoint_edge_live_frames_sent_total`,
`firepoint_edge_live_push_errors_total`.

## Development

```sh
cd firepoint/edge
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[desktop,dev]'
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests
PYTHONPATH=../src .venv/bin/python -m firepoint_edge.cli replay clip.mp4 --out annotated.mp4
```

The replay command runs offline as fast as possible, samples fractional source/target FPS ratios without time
compression, and produces the fallback demo video (R7). `run` with a file source plays at its native FPS while
processing at `target_fps`; `loop_file = true` repeats it at the same rate. An unreadable looping file backs off.

Compare the existing synthetic node scenes before and after a change (retain a copy of the old `src/` first):

```sh
.venv/bin/python tests/compare_scenes.py record /tmp/edge-before.json --source /path/to/old/src
.venv/bin/python tests/compare_scenes.py record /tmp/edge-after.json
.venv/bin/python tests/compare_scenes.py compare /tmp/edge-before.json /tmp/edge-after.json
```

This compares every node scene in `tests/test_edge.py`, reporting changed scenes and changes to decisions
separately from corrected box positions. It does not substitute for replaying the recorded Pi clips.
