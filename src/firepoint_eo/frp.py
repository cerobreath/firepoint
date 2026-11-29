from __future__ import annotations

import logging
import math
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from .cache import DiskCache
from .cdse import CdseError, OfflineCacheMiss
from .net import build_session

log = logging.getLogger(__name__)

ODATA_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
S3_ENDPOINT = "https://eodata.dataspace.copernicus.eu"
S3_CRED_FILE = Path("~/.config/cdse/s3.env").expanduser()
EPOCH_2000 = datetime(2000, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class Hotspot:
    product: str
    time: str
    lat: float
    lon: float
    frp_mw: float
    frp_uncertainty_mw: float
    is_day: bool
    classification: int
    bt_mir_k: float
    pixel_area_m2: float
    position_uncertainty_m: float

    def as_feature(self) -> dict:
        return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [self.lon, self.lat]}, "properties": asdict(self)}


def _s3_client():
    import boto3

    ak, sk = os.environ.get("CDSE_S3_ACCESS_KEY"), os.environ.get("CDSE_S3_SECRET_KEY")
    if not (ak and sk) and S3_CRED_FILE.is_file():
        kv = dict(line.strip().split("=", 1) for line in S3_CRED_FILE.read_text().splitlines() if "=" in line)
        ak, sk = kv.get("CDSE_S3_ACCESS_KEY"), kv.get("CDSE_S3_SECRET_KEY")
    if not (ak and sk):
        raise CdseError(f"no CDSE S3 keys: set CDSE_S3_ACCESS_KEY/CDSE_S3_SECRET_KEY or create {S3_CRED_FILE}")
    return boto3.client("s3", endpoint_url=S3_ENDPOINT, aws_access_key_id=ak, aws_secret_access_key=sk, region_name="default")


def search_products(bbox: tuple[float, float, float, float], start: datetime, end: datetime, cache: DiskCache, offline: bool) -> list[dict]:
    w, s, e, n = bbox
    poly = f"POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))"
    flt = (
        "Collection/Name eq 'SENTINEL-3' and contains(Name,'SL_2_FRP') "
        f"and OData.CSC.Intersects(area=geography'SRID=4326;{poly}') "
        f"and ContentDate/Start gt {start.strftime('%Y-%m-%dT%H:%M:%S.000Z')} and ContentDate/Start lt {end.strftime('%Y-%m-%dT%H:%M:%S.000Z')}"
    )
    key = cache.key("odata-frp", flt)
    out = cache.get_json(key)
    if out is not None:
        return out
    if offline:
        raise OfflineCacheMiss("FRP catalogue search not cached")
    session, out, skip = build_session(), [], 0
    while True:
        params: dict[str, str | int] = {"$filter": flt, "$top": 200, "$skip": skip, "$orderby": "ContentDate/Start"}
        r = session.get(ODATA_URL, params=params, timeout=60)
        if r.status_code != 200:
            raise CdseError(f"OData search HTTP {r.status_code}: {r.text[:300]}")
        page = r.json().get("value", [])
        out += [{"name": p["Name"], "s3": p["S3Path"], "start": p["ContentDate"]["Start"]} for p in page]
        if len(page) < 200:
            break
        skip += 200
    best: dict[str, dict] = {}
    for p in out:
        k = p["name"][:48]
        if k not in best or "_NT_" in p["name"]:
            best[k] = p
    out = sorted(best.values(), key=lambda p: p["start"])
    cache.put_json(key, out, {"source": ODATA_URL})
    return out


def read_hotspots(product: dict, bbox: tuple[float, float, float, float], cache: DiskCache, offline: bool) -> list[Hotspot]:
    import netCDF4

    key = cache.key("frp-in", product["name"])
    raw = cache.get_bytes(key)
    if raw is None:
        if offline:
            raise OfflineCacheMiss(f"{product['name']} not cached")
        obj = product["s3"].removeprefix("/eodata/").rstrip("/") + "/FRP_in.nc"
        raw = _s3_client().get_object(Bucket="eodata", Key=obj)["Body"].read()
        cache.put_bytes(key, raw, {"source": f"s3://eodata/{obj}"})

    with tempfile.NamedTemporaryFile(suffix=".nc") as tmp:
        tmp.write(raw)
        tmp.flush()
        d = netCDF4.Dataset(tmp.name)
        try:
            if len(d.dimensions.get("fires", [])) == 0:
                return []
            v = lambda name: np.ma.filled(d.variables[name][:], np.nan).astype(np.float64)
            lat, lon = v("latitude"), v("longitude")
            frp, unc = v("FRP_MWIR"), v("FRP_uncertainty_MWIR")
            t = d.variables["time"][:]
            dn, cls, bt, area = v("Day_night"), v("classification"), v("BT_MIR"), v("IFOV_area")
        finally:
            d.close()

    w, s, e, n = bbox
    out = []
    for i in np.nonzero((lon >= w) & (lon <= e) & (lat >= s) & (lat <= n))[0]:
        ts = EPOCH_2000 + timedelta(microseconds=int(t[i]))
        a = float(area[i]) if np.isfinite(area[i]) else 1.0e6
        out.append(
            Hotspot(
                product=product["name"],
                time=ts.isoformat(),
                lat=float(lat[i]),
                lon=float(lon[i]),
                frp_mw=float(frp[i]),
                frp_uncertainty_mw=float(unc[i]),
                is_day=bool(dn[i] == 1),
                classification=int(cls[i]) if np.isfinite(cls[i]) else -1,
                bt_mir_k=float(bt[i]),
                pixel_area_m2=a,
                position_uncertainty_m=round(math.sqrt(a) * math.sqrt(2) / 2, 0),
            )
        )
    return out


def hotspots(bbox, start: datetime, end: datetime, cache: DiskCache, offline: bool = False) -> tuple[list[Hotspot], list[dict]]:
    products = search_products(bbox, start, end, cache, offline)
    log.info("FRP: %d overpasses in window", len(products))
    out = []
    failures: list[str] = []
    for p in products:
        try:
            out += read_hotspots(p, bbox, cache, offline)
        except OfflineCacheMiss:
            raise
        except Exception as exc:
            log.warning("FRP product %s failed: %s", p["name"], exc)
            failures.append(f"{type(exc).__name__}: {exc}")
    if products and len(failures) == len(products):
        raise RuntimeError(f"all {len(products)} FRP granules failed to load, so 'no hotspots' would be unfounded; first error: {failures[0][:300]}")
    return sorted(out, key=lambda h: h.time), products
