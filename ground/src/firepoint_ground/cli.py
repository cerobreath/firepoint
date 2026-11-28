from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

_STD = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()) | {"message", "asctime", "taskName", "color_message"}


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        d = {"ts": datetime.fromtimestamp(r.created, UTC).isoformat(timespec="milliseconds"), "level": r.levelname, "logger": r.name, "msg": r.getMessage()}
        d.update({k: v for k, v in vars(r).items() if k not in _STD})
        if r.exc_info:
            d["exc"] = self.formatException(r.exc_info)
        return json.dumps(d, default=str)


def setup_logging(level: str) -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    logging.basicConfig(level=level.upper(), handlers=[h], force=True)


def _api(args, s) -> None:
    import uvicorn

    from .api import create_app

    uvicorn.run(create_app(s), host=args.host, port=args.port, proxy_headers=True, forwarded_allow_ips="*", log_config=None, access_log=False)


def _worker(args, s) -> None:
    from .fusion import run_worker

    asyncio.run(run_worker(s))


def _bootstrap(args, s) -> None:
    from . import bus
    from .db import migrate
    from .storage import ObjectStore

    applied = asyncio.run(migrate(s.database_url))
    ObjectStore(s).ensure_bucket()

    async def _nats():
        nc, js = await bus.connect(s.nats_url, "firepoint-bootstrap")
        await bus.ensure_stream(js, s.nats_stream, s.nats_max_age_s)
        await nc.drain()

    asyncio.run(_nats())
    logging.getLogger("bootstrap").info("bootstrap done", extra={"migrations_applied": applied, "bucket": s.s3_bucket, "stream": s.nats_stream})


def _device(args, s) -> None:
    import asyncpg

    from .auth import hash_token, new_token

    async def run():
        conn = await asyncpg.connect(s.database_url)
        try:
            if args.action == "add":
                token = new_token()
                await conn.execute(
                    """INSERT INTO devices(device_id, label, token_hash) VALUES ($1, $2, $3)
                       ON CONFLICT (device_id) DO UPDATE SET token_hash = EXCLUDED.token_hash, label = EXCLUDED.label, revoked_at = NULL""",
                    args.device_id,
                    args.label,
                    hash_token(token),
                )
                print(json.dumps({"device_id": args.device_id, "token": token, "note": "shown once; put it in FIREPOINT_EDGE_TOKEN on the node"}))
            elif args.action == "revoke":
                n = await conn.execute("UPDATE devices SET revoked_at = now() WHERE device_id = $1 AND revoked_at IS NULL", args.device_id)
                print(n)
            else:
                for r in await conn.fetch("SELECT device_id, label, created_at, revoked_at, last_seen_at FROM devices ORDER BY device_id"):
                    print(json.dumps(dict(r), default=str))
        finally:
            await conn.close()

    asyncio.run(run())


def _import_screen(args, s) -> None:
    d = Path(args.dir)
    body = {"run_name": args.name or d.name, "candidates": json.loads((d / "candidates.geojson").read_text())}
    for key, fname in (("manifest", "screen_manifest.json"), ("sites", "sites.geojson")):
        if (d / fname).is_file():
            body[key] = json.loads((d / fname).read_text())
    if args.sites:
        body["sites"] = json.loads(Path(args.sites).read_text())
    _post_import(args, body)


def _post_import(args, body: dict) -> None:
    import httpx

    r = httpx.post(args.api.rstrip("/") + "/api/v1/screens:import", json=body, headers={"Authorization": f"Bearer {args.token}"}, timeout=120)
    print(r.status_code, r.text)
    r.raise_for_status()


def sites_only_import(path: Path, name: str | None) -> dict:
    sites = json.loads(path.read_text())
    if sites.get("type") != "FeatureCollection":
        raise SystemExit(f"{path} is not a GeoJSON FeatureCollection")
    return {"run_name": name or f"sites-{path.stem}", "candidates": {"type": "FeatureCollection", "features": []}, "sites": sites}


def _import_sites(args, s) -> None:
    _post_import(args, sites_only_import(Path(args.file), args.name))


def main(argv: list[str] | None = None) -> None:
    from .settings import get_settings

    p = argparse.ArgumentParser(prog="firepoint-ground")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("api")
    a.add_argument("--host", default="0.0.0.0")
    a.add_argument("--port", type=int, default=8000)
    sub.add_parser("worker")
    sub.add_parser("bootstrap")
    dv = sub.add_parser("device")
    dv.add_argument("action", choices=["add", "list", "revoke"])
    dv.add_argument("device_id", nargs="?")
    dv.add_argument("--label")
    im = sub.add_parser("import-screen", help="push a firepoint-eo screen run into the ground station")
    im.add_argument("dir")
    im.add_argument("--api", default="http://localhost:8080")
    im.add_argument("--token", required=True)
    im.add_argument("--name")
    im.add_argument("--sites", help="extra sites GeoJSON (Point features: name, kind, weight, source)")
    si = sub.add_parser("import-sites", help="load designated delivery and emergency-response sites without a screen run")
    si.add_argument("file", help="sites GeoJSON (Point features: name, kind, weight, source)")
    si.add_argument("--api", default="http://localhost:8080")
    si.add_argument("--token", required=True)
    si.add_argument("--name", help="run name recorded in screen_imports (default: sites-<file stem>)")
    args = p.parse_args(argv)

    s = get_settings()
    setup_logging(s.log_level)
    if args.cmd == "device" and args.action != "list" and not args.device_id:
        p.error("device_id is required")
    commands = {"api": _api, "worker": _worker, "bootstrap": _bootstrap, "device": _device, "import-screen": _import_screen, "import-sites": _import_sites}
    commands[args.cmd](args, s)


if __name__ == "__main__":
    main()
