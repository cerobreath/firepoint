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
   hysteresis grows each seed over the connected warm region, so large objects are found whole.
3. Warm movers: per-pixel EMA background with selective update (foreground does not leak into the model).
4. Blob merge: touching (gap <= 12 px) or nested blobs are one object (body + feet).
5. Camera ego-motion: phase correlation, accepted only if the shift explains most tiles of the frame
   (a large moving person is not a camera move); alerts pause and the scene model resets.
6. Tracker: IoU with a size gate (no identity switch onto a smaller imprint), N-of-M confirmation,
   re-identification within 3 s, 60 s alert cooldown per image region, operator ignore zones.
7. Decisions per confirmed track:
   - moving -> alert, unless it is a **reflection**: weaker (<0.6 of a brighter track) and motion-locked
     to it, mirror allowed (LWIR glass/mirror reflections are specular: Liu & Vondrick 2023);
   - static -> observed 3 s, suppressed as **residual heat** if a Newton-cooling fit of ln(contrast) shows
     >10% loss, or if it was born where a person stood within 120 s and is not warming (provenance rule:
     imprints can only cool, often too slowly to measure in 3 s);
   - anything weaker than z = 5 is shown in the preview but never alerts.

Why "relative anomaly" is legitimate: ASTM E1934 distinguishes **qualitative** thermographic surveys
(anomalies without temperatures) from quantitative ones, and ANSI/NETA MTS rates findings by delta-T
between similar components. The node performs a qualitative survey and reports contrast above the scene.

Measured on the team Pi 5 (8 GB, no cooler) with the live camera: **~10 fps processed, 15-17 ms p50 per
frame**, ~30% of one core. Recorded clips: 6 alerts each, all z >= 6; 7 imprints suppressed on clip60b;
0 false camera moves on static clips.

## Install on the Pi

```sh
./firepoint/edge/deploy/deploy.sh pi@raspberrypi.local   # rsync code, install unit, start, health check
```

- Code: `/opt/firepoint`; config: `/etc/firepoint-edge/edge.toml` (template `deploy/edge.example.toml`);
  secrets: `/etc/firepoint-edge/secrets.env` (`FIREPOINT_EDGE_TOKEN=…`, mode 600); state: `/var/lib/firepoint-edge`.
- systemd unit `firepoint-edge`: dedicated `firepoint` system user, `ProtectSystem=strict`, `NoNewPrivileges`,
  `PrivateDevices` (it reads MediaMTX over RTSP, not the device), memory and CPU caps, `Restart=always`.
- Dependencies come from apt (`python3-opencv`, `python3-numpy`): prebuilt for aarch64 with FFmpeg.

## Position (R6)

There is no GNSS receiver on the bench rig, so `[site]` holds an **entered** position with `source = "fixed-site"`
and an uncertainty radius covering the camera's viewing range. Every evidence item carries `position_source`.
With a Galileo receiver the same fields take `source = "gnss"` (or `"galileo-osnma"` when authenticated).

## Local endpoints (`:8090`, LAN, no internet needed)

| Path | What |
|---|---|
| `/preview.mjpg`, `/preview.jpg` | live annotated view (boxes, fps, latency, link state) |
| `/api/v1/status` | fps, latency p50/p95, alerts, suppressed repeats, queue depth, link state, site |
| `/api/v1/evidence` | last 100 evidence items incl. unsynced |
| `/metrics` | Prometheus text |
| `/healthz` | 200 if a frame arrived in the last 5 s |

## Sync protocol (server side: dashboard backend)

`POST {server}/api/v1/evidence:batch` with `{"device_id", "items": [Evidence + optional crop_jpeg_b64]}` →
`200 {"accepted": [evidence_id, ...]}`. The server upserts on `evidence_id`, so retries and replays are safe.
Without a server the node runs store-only and keeps everything for later.

## Development

```sh
PYTHONPATH=firepoint/src:firepoint/edge/src firepoint/.venv/bin/python -m firepoint_edge.cli replay clip.mp4 --out annotated.mp4
cd firepoint/edge && ../.venv/bin/pytest -q && ../.venv/bin/ruff check src tests
```

The replay command is also how the fallback demo video is produced (R7).
