from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cv2

from .config import ConfigError, EdgeConfig, SiteConfig, load
from .node import EdgeNode, annotate
from .obstruction import ObstructionDetector
from .store import Outbox


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="firepoint-edge")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("config", type=Path)
    check = sub.add_parser("check-service-source")
    check.add_argument("config", type=Path)
    commission = sub.add_parser("commission-corridors")
    commission.add_argument("config", type=Path)
    commission.add_argument("empty_image", type=Path)
    rp = sub.add_parser("replay")
    rp.add_argument("video", type=Path)
    rp.add_argument("--out", type=Path, default=None, help="annotated MP4")
    rp.add_argument("--data-dir", type=Path, default=Path("data/firepoint/edge-replay"))
    rp.add_argument("--site", default="49.7425,30.6771", help="lat,lon used for evidence (fixed-site)")
    rp.add_argument("--fps", type=float, default=10.0)
    rp.add_argument("--config", type=Path, help="edge.toml to take [platform]/[camera]/[detector]/[tracker]/[site] from")
    rp.add_argument("--pose", type=Path, help="JSONL pose log aligned with the video (drone replay); needs a drone --config")
    rp.add_argument("--pose-offset", type=float, default=0.0, help="video time (s) of the first pose in --pose")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        if a.cmd == "commission-corridors":
            cfg = load(a.config)
            frame = cv2.imread(str(a.empty_image), cv2.IMREAD_GRAYSCALE)
            if frame is None or not cfg.corridors:
                raise ConfigError("commissioning requires an empty-corridor image and configured corridors")
            detector = ObstructionDetector(cfg.corridors, cfg.obstruction, cfg.ignore_zones)
            detector.process(frame, 0)
            if detector.disabled:
                raise ConfigError(f"invalid corridor calibration: {detector.disabled}")
            outbox = Outbox(cfg.data_dir / "outbox.sqlite")
            try:
                for corridor in cfg.corridors:
                    outbox.save_corridor_reference(corridor.id, corridor.polygon_px, frame)
            finally:
                outbox.close()
            return 0
        if a.cmd == "check-service-source":
            cfg = load(a.config)
            if not cfg.source.startswith("rtsp://"):
                raise ConfigError("the sandboxed systemd service requires an RTSP source; use MediaMTX for /dev/video cameras")
            if cfg.platform.kind == "drone" and not cfg.platform.replay_pose and not cfg.platform.mavlink.startswith(("udpin:", "udpout:", "udp:", "tcp:")):
                raise ConfigError("the sandboxed systemd service requires network MAVLink; use mavlink-router for serial telemetry")
            return 0
        if a.cmd == "run":
            EdgeNode(load(a.config)).run()
            return 0
        if a.config:
            base = load(a.config)
            platform = dataclasses.replace(base.platform, replay_pose=str(a.pose) if a.pose else base.platform.replay_pose, pose_log=False)
            cfg = dataclasses.replace(base, device_id="replay", source=str(a.video), data_dir=a.data_dir, target_fps=a.fps, server=None, platform=platform)
        else:
            if a.pose:
                raise ConfigError('--pose needs --config with [platform] kind = "drone" and [camera] hfov_deg')
            lat, lon = (float(x) for x in a.site.split(","))
            cfg = EdgeConfig(
                device_id="replay", source=str(a.video), site=SiteConfig(lat, lon, 150.0, "fixed-site", "replay"), data_dir=a.data_dir, target_fps=a.fps
            )
        return replay(cfg, a.out, a.pose_offset)
    except ConfigError as e:
        logging.error("%s", e)
        return 2


def replay(cfg: EdgeConfig, out: Path | None, pose_offset_s: float = 0.0) -> int:
    node = EdgeNode(cfg)
    node.start_pose_source(t0_mono=pose_offset_s)
    cap = cv2.VideoCapture(cfg.source)
    src_fps = cap.get(cv2.CAP_PROP_FPS)
    if not 0 < src_fps < float("inf"):
        src_fps = 25.0
    output_fps = min(src_fps, cfg.target_fps)
    next_sample = 0
    writer = None
    t0 = datetime.now(UTC)
    i = 0
    alerts = []
    wall = time.perf_counter()
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        ts = i / src_fps
        i += 1
        if ts + 1e-9 < next_sample / output_fps:
            continue
        next_sample += 1
        alerts += node.step(frame, t0 + timedelta(seconds=ts), ts, keep_preview=False)
        if out is not None:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            img = annotate(
                gray,
                list(node.trk.tracks.values()),
                cfg.target_fps,
                node.lat[-1],
                "replay",
                corridors=cfg.corridors,
                obstructions=node.obstruction.active if node.obstruction is not None else [],
            )
            if writer is None:
                out.parent.mkdir(parents=True, exist_ok=True)
                writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), output_fps, (img.shape[1], img.shape[0]))
            writer.write(img)
    cap.release()
    if writer is not None:
        writer.release()
    lat = sorted(node.lat)
    summary = {
        "frames_read": i,
        "frames_processed": node.processed,
        "wall_s": round(time.perf_counter() - wall, 2),
        "latency_ms_p50": round(lat[len(lat) // 2], 2) if lat else None,
        "latency_ms_p95": round(lat[int(len(lat) * 0.95)], 2) if lat else None,
        "alerts": [
            {
                "kind": str(e.kind),
                "track": e.attrs.get("track_id"),
                "label": e.attrs.get("label", e.attrs.get("corridor_name")),
                "corridor_id": e.attrs.get("corridor_id"),
                "magnitude": e.magnitude,
                "magnitude_unit": e.magnitude_unit,
                "z": e.magnitude if e.magnitude_unit == "z" else None,
                "conf": e.confidence,
                "bbox": e.attrs["bbox_xywh"],
                "position": [round(e.centroid[1], 6), round(e.centroid[0], 6)],
                "uncertainty_m": e.position_uncertainty_m,
                "position_source": e.attrs["position_source"],
                "t": e.observed_at[11:19],
            }
            for e in alerts
        ],
        "outbox": node.outbox.counts(),
        "placements": node.locator.counts,
    }
    node.outbox.close()
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
