from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

import asyncpg
from prometheus_client import Counter, Histogram
from shapely.geometry import shape

from firepoint_eo.contract import SCHEMA_VERSION, Evidence, Sensor, stable_id

from . import audit, bus
from .evidence import ACCESS_OBSTRUCTION, parse_evidence
from .heartbeat import liveness
from .schemas import BatchReply, ImportReply, Passability, PassabilityOut, ReviewOut, Status
from .storage import ObjectStore

log = logging.getLogger(__name__)

EVIDENCE_IN = Counter("fp_evidence_ingested_total", "Evidence items by outcome", ["source_kind", "sensor", "outcome"])
BATCH_SECONDS = Histogram("fp_ingest_batch_seconds", "Ingest batch latency", ["source_kind"], buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
REVIEWS = Counter("fp_reviews_total", "Operator reviews", ["status"])
PASSABILITY_REVIEWS = Counter("fp_passability_reviews_total", "Operator passability assessments", ["passability"])

_JPEG_MAGIC = b"\xff\xd8\xff"
_FUTURE_SLACK = timedelta(minutes=10)


class ConflictError(Exception):
    pass


class NotFoundError(Exception):
    pass


class NotApplicableError(Exception):
    pass


UNASSESSED = "unassessed"


def _parse_ts(s: str) -> datetime:
    ts = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if ts.tzinfo is None:
        raise ValueError("observed_at must carry a UTC offset")
    return ts.astimezone(UTC)


def validate_item(raw: object, *, allowed_sensors: set[str] | None, max_crop_bytes: int) -> tuple[Evidence, datetime, bytes | None]:
    if not isinstance(raw, dict):
        raise ValueError("item is not an object")
    try:
        ev = parse_evidence(raw)
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"contract violation: {type(e).__name__}: {e}") from e
    if allowed_sensors is not None and str(ev.sensor) not in allowed_sensors:
        raise ValueError(f"sensor {ev.sensor} not allowed for this principal")
    ts = _parse_ts(ev.observed_at)
    if ts > datetime.now(UTC).replace(microsecond=0) + _FUTURE_SLACK:
        raise ValueError("observed_at is in the future (clock skew > 10 min)")
    lon, lat = ev.centroid
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("centroid out of WGS84 range")
    try:
        g = shape(ev.geometry)
    except Exception as e:
        raise ValueError(f"bad GeoJSON geometry: {e}") from e
    if g.is_empty:
        raise ValueError("empty geometry")
    minx, miny, maxx, maxy = g.bounds
    if minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
        raise ValueError("geometry out of WGS84 range")
    crop = None
    if b64 := raw.get("crop_jpeg_b64"):
        try:
            crop = base64.b64decode(b64, validate=True)
        except Exception as e:
            raise ValueError("crop_jpeg_b64 is not base64") from e
        if len(crop) > max_crop_bytes or not crop.startswith(_JPEG_MAGIC):
            raise ValueError("crop is not a JPEG within the size limit")
    return ev, ts, crop


_INSERT_EVIDENCE = """
INSERT INTO evidence (evidence_id, schema_version, kind, sensor, observed_at, geom, centroid, position_uncertainty_m,
                      confidence, magnitude, magnitude_unit, area_m2, scene_ids, source, device_id, crop_key, payload)
VALUES ($1, $2, $3, $4, $5, ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON($6), 4326))), ST_SetSRID(ST_MakePoint($7, $8), 4326),
        $9, $10, $11, $12, $13, $14, $15, $16, $17, $18)
ON CONFLICT (evidence_id) DO NOTHING
RETURNING evidence_id
"""


async def _store_evidence(conn: asyncpg.Connection, ev: Evidence, ts: datetime, source: str, device_id: str | None, crop_key: str | None) -> bool:
    payload = ev.to_dict()
    row = await conn.fetchval(
        _INSERT_EVIDENCE,
        ev.evidence_id,
        SCHEMA_VERSION,
        str(ev.kind),
        str(ev.sensor),
        ts,
        json.dumps(ev.geometry),
        ev.centroid[0],
        ev.centroid[1],
        ev.position_uncertainty_m,
        ev.confidence,
        ev.magnitude,
        ev.magnitude_unit,
        ev.area_m2,
        list(ev.scene_ids),
        source,
        device_id,
        crop_key,
        payload,
    )
    return row is not None


ROAD_CONTEXT_KEYS = ("access", "camera_task")

_REFRESH_ROAD_CONTEXT = """
UPDATE evidence
SET payload = jsonb_set(payload, '{attrs}', (coalesce(payload->'attrs', '{}'::jsonb) - 'access' - 'camera_task') || $2::jsonb)
WHERE evidence_id = $1 AND source LIKE 'screen:%'
  AND ((payload->'attrs'->'access') IS DISTINCT FROM ($2::jsonb->'access')
       OR (payload->'attrs'->'camera_task') IS DISTINCT FROM ($2::jsonb->'camera_task'))
RETURNING evidence_id
"""


async def _refresh_road_context(conn: asyncpg.Connection, ev: Evidence) -> bool:
    context = {k: ev.attrs[k] for k in ROAD_CONTEXT_KEYS if k in ev.attrs}
    if not context:
        return False
    return await conn.fetchval(_REFRESH_ROAD_CONTEXT, ev.evidence_id, context) is not None


def _event(ev: Evidence, source: str) -> tuple[str, str, dict]:
    return (bus.EVIDENCE_INGESTED, f"ev:{ev.evidence_id}", {"evidence_id": ev.evidence_id, "sensor": str(ev.sensor), "kind": str(ev.kind), "source": source})


async def ingest_batch(
    pool: asyncpg.Pool,
    store: ObjectStore,
    items: list[dict],
    *,
    device_id: str,
    client_ip: str | None,
    max_crop_bytes: int,
) -> BatchReply:
    source = f"device:{device_id}"
    with BATCH_SECONDS.labels("device").time():
        parsed: list[tuple[Evidence, datetime, bytes | None]] = []
        rejected: list[dict] = []
        for raw in items:
            try:
                parsed.append(validate_item(raw, allowed_sensors={str(Sensor.THERMAL_GROUND)}, max_crop_bytes=max_crop_bytes))
            except ValueError as e:
                eid = str(raw.get("evidence_id", ""))[:64] if isinstance(raw, dict) else ""
                rejected.append({"evidence_id": eid, "reason": str(e)[:500], "item": raw if isinstance(raw, dict) else {"raw": str(raw)[:2000]}})

        async def _crop(c: bytes | None) -> str | None:
            return await store.put_content("crops", c, "jpg", "image/jpeg") if c else None

        crop_keys = await asyncio.gather(*(_crop(c) for _, _, c in parsed))

        new: list[Evidence] = []
        async with pool.acquire() as conn, conn.transaction():
            for (ev, ts, _), key in zip(parsed, crop_keys, strict=True):
                if await _store_evidence(conn, ev, ts, source, device_id, key):
                    new.append(ev)
            if rejected:
                for r in rejected:
                    r["item"].pop("crop_jpeg_b64", None)
                await conn.executemany(
                    "INSERT INTO ingest_rejects(source, evidence_id, reason, item) VALUES ($1, $2, $3, $4)",
                    [(source, r["evidence_id"], r["reason"], r["item"]) for r in rejected],
                )
            await bus.enqueue_many(conn, [_event(ev, source) for ev in new])
            await conn.execute("UPDATE devices SET last_seen_at = now(), last_ip = $2::inet WHERE device_id = $1", device_id, client_ip)

    new_ids = {ev.evidence_id for ev in new}
    for ev, _, _ in parsed:
        EVIDENCE_IN.labels("device", str(ev.sensor), "new" if ev.evidence_id in new_ids else "duplicate").inc()
    for _ in rejected:
        EVIDENCE_IN.labels("device", "unknown", "rejected").inc()
    accepted = [ev.evidence_id for ev, _, _ in parsed] + [r["evidence_id"] for r in rejected if r["evidence_id"]]
    return BatchReply(
        accepted=accepted,
        new=len(new),
        duplicates=len(parsed) - len(new),
        rejected=[{"evidence_id": r["evidence_id"], "reason": r["reason"]} for r in rejected],
    )


def _canonical(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


async def import_screen(
    pool: asyncpg.Pool, store: ObjectStore, run_name: str, candidates: dict, manifest: dict | None, sites: dict | None, actor: str, max_crop_bytes: int
) -> ImportReply:
    if candidates.get("type") != "FeatureCollection":
        raise ValueError("candidates must be a GeoJSON FeatureCollection")
    blob = _canonical(candidates)
    digest = hashlib.sha256(blob).hexdigest()
    prefix = f"screens/{run_name}/{digest[:16]}"
    await store.put(f"{prefix}/candidates.geojson", blob, "application/geo+json")
    if manifest is not None:
        await store.put(f"{prefix}/screen_manifest.json", _canonical(manifest), "application/json")
    if sites is not None:
        await store.put(f"{prefix}/sites.geojson", _canonical(sites), "application/geo+json")

    seen: dict[str, tuple[Evidence, datetime]] = {}
    for f in candidates.get("features", []):
        for raw in (f.get("properties") or {}).get("evidence", []):
            ev, ts, _ = validate_item(raw, allowed_sensors=None, max_crop_bytes=max_crop_bytes)
            seen.setdefault(ev.evidence_id, (ev, ts))

    source = f"screen:{run_name}"
    site_rows = _site_rows(sites) if sites else []
    async with pool.acquire() as conn, conn.transaction():
        new = [ev for ev, ts in seen.values() if await _store_evidence(conn, ev, ts, source, None, None)]
        fresh = {ev.evidence_id for ev in new}
        refreshed = [ev for ev, _ in seen.values() if ev.evidence_id not in fresh and await _refresh_road_context(conn, ev)]
        if site_rows:
            await conn.executemany(
                """INSERT INTO sites(site_id, name, kind, weight, source, geom) VALUES ($1,$2,$3,$4,$5, ST_SetSRID(ST_MakePoint($6,$7),4326))
                   ON CONFLICT (site_id) DO UPDATE
                   SET name=EXCLUDED.name, kind=EXCLUDED.kind, weight=EXCLUDED.weight, source=EXCLUDED.source, geom=EXCLUDED.geom""",
                site_rows,
            )
        await conn.execute(
            """INSERT INTO screen_imports(run_name, digest, artefact_prefix, evidence_total, evidence_new, imported_by)
               VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (run_name, digest) DO NOTHING""",
            run_name,
            digest,
            prefix,
            len(seen),
            len(new),
            actor,
        )
        await bus.enqueue_many(conn, [_event(ev, source) for ev in new])
        if not new and site_rows:
            await bus.enqueue(conn, bus.EVIDENCE_INGESTED, {"evidence_id": None, "source": source, "reason": "sites"})
        elif not new and refreshed:
            await bus.enqueue(conn, bus.EVIDENCE_INGESTED, {"evidence_id": None, "source": source, "reason": "road_context"})
    refreshed_ids = {ev.evidence_id for ev in refreshed}
    for ev, _ in seen.values():
        outcome = "new" if ev.evidence_id in fresh else "refreshed" if ev.evidence_id in refreshed_ids else "duplicate"
        EVIDENCE_IN.labels("screen", str(ev.sensor), outcome).inc()
    return ImportReply(run_name=run_name, digest=digest, artefact_prefix=prefix, evidence_total=len(seen), evidence_new=len(new), sites=len(site_rows))


def _site_rows(sites: dict) -> list[tuple]:
    rows = []
    for f in sites.get("features", []):
        g, p = f.get("geometry") or {}, f.get("properties") or {}
        if g.get("type") != "Point":
            continue
        lon, lat = (float(x) for x in g["coordinates"][:2])
        name, kind, src = str(p.get("name") or "unnamed"), str(p.get("kind") or "other"), str(p.get("source") or "import")
        rows.append((stable_id(src, kind, name, round(lon, 6), round(lat, 6)), name, kind, float(p.get("weight", 0.5)), src, lon, lat))
    return rows


_CAND_COLS = """candidate_key::text, fusion_id::text, rank, score, confidence, sensors, first_observed, last_observed,
    ST_AsGeoJSON(geom, 6)::json AS geometry, ST_X(centroid) AS lon, ST_Y(centroid) AS lat, position_uncertainty_m,
    nearest_site, rationale, status, status_changed_at, revision, created_at, updated_at, mc, mc_at, passability, passability_changed_at"""


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


async def _evidence_for(conn: asyncpg.Connection, store: ObjectStore, keys: list[str]) -> dict[str, list[dict]]:
    rows = await conn.fetch(
        """SELECT ce.candidate_key::text AS ck, e.evidence_id::text, e.kind, e.sensor, e.observed_at, e.confidence, e.magnitude,
                  e.magnitude_unit, e.area_m2, e.position_uncertainty_m, e.source, e.device_id, e.crop_key, e.scene_ids,
                  e.payload->'attrs' AS attrs, ST_AsGeoJSON(e.geom, 6)::json AS geometry,
                  CASE WHEN e.kind = $2 THEN (
                      SELECT jsonb_build_object('name', s.name, 'kind', s.kind, 'source', s.source,
                                                'distance_m', round(ST_Distance(s.geom::geography, e.centroid::geography)::numeric, 1))
                      FROM sites s ORDER BY s.geom <-> e.centroid LIMIT 1
                  ) END AS nearest_site
           FROM candidate_evidence ce JOIN evidence e USING (evidence_id)
           WHERE ce.candidate_key = ANY($1::uuid[]) ORDER BY e.observed_at""",
        keys,
        ACCESS_OBSTRUCTION,
    )
    out: dict[str, list[dict]] = {}
    for r in rows:
        d = dict(r)
        ck = d.pop("ck")
        d["observed_at"] = _iso(d["observed_at"])
        key = d.pop("crop_key")
        d["crop_url"] = store.presign(key) if key else None
        out.setdefault(ck, []).append(d)
    return out


def _feature(r: asyncpg.Record, evidence: list[dict]) -> dict:
    d = dict(r)
    geom = d.pop("geometry")
    for k in ("first_observed", "last_observed", "status_changed_at", "created_at", "updated_at", "mc_at", "passability_changed_at"):
        d[k] = _iso(d[k])
    d["centroid"] = [d.pop("lon"), d.pop("lat")]
    d["evidence"] = evidence
    return {"type": "Feature", "id": d["candidate_key"], "geometry": geom, "properties": d}


async def list_candidates(pool: asyncpg.Pool, store: ObjectStore, status: str | None, bbox: tuple[float, float, float, float] | None, limit: int) -> dict:
    where = ["active"]
    args: list[str | float | int] = []
    if status:
        args.append(status)
        where.append(f"status = ${len(args)}")
    if bbox:
        args.extend(bbox)
        n = len(args)
        where.append(f"geom && ST_MakeEnvelope(${n - 3}, ${n - 2}, ${n - 1}, ${n}, 4326)")
    args.append(limit)
    async with pool.acquire() as conn:
        rows = await conn.fetch(f"SELECT {_CAND_COLS} FROM candidates WHERE {' AND '.join(where)} ORDER BY rank LIMIT ${len(args)}", *args)
        ev = await _evidence_for(conn, store, [r["candidate_key"] for r in rows])
    return {"type": "FeatureCollection", "schema_version": SCHEMA_VERSION, "features": [_feature(r, ev.get(r["candidate_key"], [])) for r in rows]}


async def get_candidate(pool: asyncpg.Pool, store: ObjectStore, key: str) -> dict:
    async with pool.acquire() as conn:
        r = await conn.fetchrow(f"SELECT {_CAND_COLS}, active, superseded_by::text FROM candidates WHERE candidate_key = $1::uuid", key)
        if r is None:
            raise NotFoundError(key)
        ev = await _evidence_for(conn, store, [key])
        hist = await conn.fetch(
            "SELECT event_type, from_status, to_status, actor, note, at FROM review_actions WHERE candidate_key = $1::uuid ORDER BY seq", key
        )
    f = _feature(r, ev.get(key, []))
    f["properties"].update(split_history([{**dict(h), "at": _iso(h["at"])} for h in hist]))
    return f


def split_history(entries: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {"reviews": [], "passability_history": []}
    target = {audit.EVENT_TYPE_REVIEW: "reviews", audit.EVENT_TYPE_PASSABILITY: "passability_history"}
    for entry in entries:
        out[target[entry["event_type"]]].append({k: v for k, v in entry.items() if k != "event_type"})
    return out


async def _lock_for_review(conn: asyncpg.Connection, key: str, expected_revision: int) -> asyncpg.Record:
    cur = await conn.fetchrow("SELECT status, revision, active, passability FROM candidates WHERE candidate_key = $1::uuid FOR UPDATE", key)
    if cur is None:
        raise NotFoundError(key)
    if not cur["active"]:
        raise ConflictError("candidate was merged or retired; reload the queue")
    if cur["revision"] != expected_revision:
        raise ConflictError(f"revision is {cur['revision']}, expected {expected_revision}: someone changed it")
    return cur


async def review(pool: asyncpg.Pool, key: str, new_status: Status, note: str | None, expected_revision: int, actor: str) -> ReviewOut:
    async with pool.acquire() as conn, conn.transaction():
        cur = await _lock_for_review(conn, key, expected_revision)
        r = await conn.fetchrow(
            """UPDATE candidates SET status = $2, status_changed_at = now(), revision = revision + 1, updated_at = now()
               WHERE candidate_key = $1::uuid RETURNING revision, status_changed_at""",
            key,
            new_status,
        )
        audit_entry = await audit.append_review(conn, candidate_key=key, from_status=cur["status"], to_status=new_status, actor=actor, note=note)
        await bus.enqueue(
            conn,
            bus.CANDIDATE_REVIEWED,
            {"candidate_key": key, "from": cur["status"], "to": new_status, "actor": actor, "revision": r["revision"]},
            msg_id=f"rv:{key}:{r['revision']}",
        )
    audit.announce_head(audit_entry)
    REVIEWS.labels(new_status).inc()
    return ReviewOut(candidate_key=key, status=new_status, revision=r["revision"], status_changed_at=r["status_changed_at"])


async def _has_access_obstruction(conn: asyncpg.Connection, key: str) -> bool:
    return await conn.fetchval(
        """SELECT EXISTS (SELECT 1 FROM candidate_evidence ce JOIN evidence e USING (evidence_id)
                          WHERE ce.candidate_key = $1::uuid AND e.kind = $2)""",
        key,
        ACCESS_OBSTRUCTION,
    )


async def set_passability(
    pool: asyncpg.Pool, key: str, passability: Passability | None, note: str | None, expected_revision: int, actor: str
) -> PassabilityOut:
    async with pool.acquire() as conn, conn.transaction():
        cur = await _lock_for_review(conn, key, expected_revision)
        if not await _has_access_obstruction(conn, key):
            raise NotApplicableError("passability applies only to detections with access-obstruction evidence")
        r = await conn.fetchrow(
            """UPDATE candidates SET passability = $2, passability_changed_at = now(), revision = revision + 1, updated_at = now()
               WHERE candidate_key = $1::uuid RETURNING revision, passability_changed_at""",
            key,
            passability,
        )
        audit_entry = await audit.append_review(
            conn,
            candidate_key=key,
            from_status=cur["passability"] or UNASSESSED,
            to_status=passability or UNASSESSED,
            actor=actor,
            note=note,
            event_type=audit.EVENT_TYPE_PASSABILITY,
        )
        await bus.enqueue(
            conn,
            bus.CANDIDATE_PASSABILITY,
            {"candidate_key": key, "from": cur["passability"], "to": passability, "actor": actor, "revision": r["revision"]},
            msg_id=f"pa:{key}:{r['revision']}",
        )
    audit.announce_head(audit_entry)
    PASSABILITY_REVIEWS.labels(passability or UNASSESSED).inc()
    return PassabilityOut(candidate_key=key, passability=passability, revision=r["revision"], passability_changed_at=r["passability_changed_at"])


async def list_sites(pool: asyncpg.Pool) -> dict:
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT site_id, name, kind, weight, source, ST_X(geom) AS lon, ST_Y(geom) AS lat FROM sites ORDER BY name, site_id")
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": r["site_id"],
                "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
                "properties": {"site_id": r["site_id"], "name": r["name"], "kind": r["kind"], "weight": r["weight"], "source": r["source"]},
            }
            for r in rows
        ],
    }


async def list_devices(pool: asyncpg.Pool, *, include_diagnostics: bool) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT d.device_id, d.label, d.created_at, d.revoked_at, d.last_seen_at, d.last_heartbeat_at,
                      extract(epoch FROM now() - d.last_heartbeat_at)::float8 AS heartbeat_age_s, d.status,
                      (SELECT count(*) FROM evidence e WHERE e.device_id = d.device_id AND e.ingested_at > now() - interval '24 hours') AS evidence_24h
               FROM devices d ORDER BY d.device_id"""
        )
    devices = [{**dict(r), "state": liveness(r["heartbeat_age_s"], r["revoked_at"] is not None)} for r in rows]
    if not include_diagnostics:
        for device in devices:
            del device["status"]
    return devices


async def stats(pool: asyncpg.Pool) -> dict:
    async with pool.acquire() as conn:
        r = await conn.fetchrow(
            """SELECT (SELECT count(*) FROM evidence) AS evidence,
                      (SELECT count(*) FROM candidates WHERE active) AS candidates,
                      (SELECT count(*) FROM candidates WHERE active AND status = 'pending_review') AS pending,
                      (SELECT count(*) FROM candidates WHERE active AND status = 'confirmed') AS confirmed,
                      (SELECT count(*) FROM candidates WHERE active AND status = 'rejected') AS rejected,
                      (SELECT count(*) FROM ingest_rejects) AS rejects,
                      (SELECT count(*) FROM event_outbox) AS outbox,
                      (SELECT max(ingested_at) FROM evidence) AS last_ingest"""
        )
    d = dict(r)
    d["last_ingest"] = _iso(d["last_ingest"])
    return d


async def surface(pool: asyncpg.Pool, bbox: tuple[float, float, float, float] | None, min_p: float, limit: int) -> dict:
    where, args = ["p >= $1"], [min_p]
    if bbox:
        args.extend(bbox)
        where.append("geom && ST_MakeEnvelope($2, $3, $4, $5, 4326)")
    args.append(limit)
    async with pool.acquire() as conn:
        meta = await conn.fetchrow("SELECT version, res, cell_area_m2, cells, evidence, seconds, computed_at FROM surface_meta WHERE id = 1")
        rows = await conn.fetch(
            f"""SELECT h3, p, per_sensor, ST_AsGeoJSON(geom, 6)::json AS geometry FROM surface_cells
                WHERE {" AND ".join(where)} ORDER BY p DESC LIMIT ${len(args)}""",
            *args,
        )
    m = dict(meta) if meta else {}
    if m:
        m["computed_at"] = _iso(m["computed_at"])
    return {
        "type": "FeatureCollection",
        "meta": m,
        "features": [
            {"type": "Feature", "id": r["h3"], "geometry": r["geometry"], "properties": {"h3": r["h3"], "p": r["p"], "per_sensor": r["per_sensor"]}}
            for r in rows
        ],
    }
