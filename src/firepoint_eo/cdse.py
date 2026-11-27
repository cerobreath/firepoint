from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .cache import DiskCache
from .net import build_session
from .obs import METRICS

log = logging.getLogger(__name__)

TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CATALOG_URL = "https://sh.dataspace.copernicus.eu/api/v1/catalog/1.0.0/search"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
CRED_FILE = Path("~/.config/cdse/sentinelhub.env").expanduser()

S1_EVALSCRIPT = """//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "VH", "dataMask"]}], output: {bands: 3, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) {
  if (s.dataMask === 0) return [NaN, NaN, 0];
  return [s.VV, s.VH, 1];
}
"""


class CdseError(RuntimeError):
    pass


class OfflineCacheMiss(CdseError):
    pass


@dataclass(frozen=True)
class S1Scene:
    scene_id: str
    acquired: datetime
    platform: str
    orbit_state: str
    relative_orbit: int | None
    track_key: str
    coverage: float = 1.0

    def as_dict(self) -> dict:
        return {
            "scene_id": self.scene_id,
            "acquired": self.acquired.isoformat(),
            "platform": self.platform,
            "orbit_state": self.orbit_state,
            "relative_orbit": self.relative_orbit,
            "track_key": self.track_key,
            "aoi_coverage": round(self.coverage, 3),
        }


def load_credentials() -> tuple[str, str]:
    cid, secret = os.environ.get("SH_CLIENT_ID"), os.environ.get("SH_CLIENT_SECRET")
    if cid and secret:
        return cid, secret
    if CRED_FILE.is_file():
        kv = dict(line.strip().split("=", 1) for line in CRED_FILE.read_text().splitlines() if "=" in line and not line.lstrip().startswith("#"))
        if kv.get("SH_CLIENT_ID") and kv.get("SH_CLIENT_SECRET"):
            return kv["SH_CLIENT_ID"], kv["SH_CLIENT_SECRET"]
    raise CdseError(f"no Sentinel Hub credentials: set SH_CLIENT_ID/SH_CLIENT_SECRET or create {CRED_FILE}")


def _parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _relative_orbit(platform: str, absolute: int | None) -> int | None:
    if absolute is None:
        return None
    p = platform.upper()
    if p.endswith("1A"):
        return (absolute - 73) % 175 + 1
    if p.endswith("1B"):
        return (absolute - 27) % 175 + 1
    return None


class CdseClient:
    def __init__(self, cache: DiskCache, offline: bool = False):
        self.cache = cache
        self.offline = offline
        self._tls = threading.local()
        self._token: str | None = None
        self._token_exp = 0.0
        self._lock = threading.Lock()
        self._creds: tuple[str, str] | None = None

    @property
    def _session(self):
        s = getattr(self._tls, "session", None)
        if s is None:
            s = self._tls.session = build_session()
        return s

    def _bearer(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_exp - 60:
                return self._token
            if self._creds is None:
                self._creds = load_credentials()
            cid, secret = self._creds
            r = self._session.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret}, timeout=30)
            if r.status_code != 200:
                raise CdseError(f"token request failed: HTTP {r.status_code}")
            body = r.json()
            self._token = body["access_token"]
            self._token_exp = time.time() + float(body.get("expires_in", 300))
            return self._token

    def _post(self, url: str, payload: dict, accept: str) -> bytes:
        for attempt in (1, 2):
            r = self._session.post(url, json=payload, headers={"Authorization": f"Bearer {self._bearer()}", "Accept": accept}, timeout=180)
            if r.status_code == 401 and attempt == 1:
                with self._lock:
                    self._token = None
                continue
            METRICS.inc(f"http.{'process' if 'process' in url else 'catalog'}.{r.status_code}")
            if r.status_code != 200:
                raise CdseError(f"{url} -> HTTP {r.status_code}: {r.text[:500]}")
            if "process" in url:
                METRICS.inc("pu.estimate", estimate_pu(payload))
            return r.content
        raise CdseError(f"{url} -> unauthorised after token refresh")

    def search_s1(self, bbox_wgs84: tuple[float, float, float, float], start: datetime, end: datetime) -> list[S1Scene]:
        base = {
            "collections": ["sentinel-1-grd"],
            "bbox": list(bbox_wgs84),
            "datetime": f"{start.strftime('%Y-%m-%dT%H:%M:%SZ')}/{end.strftime('%Y-%m-%dT%H:%M:%SZ')}",
            "limit": 100,
            "filter": "sar:instrument_mode = 'IW'",
            "filter-lang": "cql2-text",
        }
        key = self.cache.key("catalog-s1", base)
        features = self.cache.get_json(key)
        if features is None:
            if self.offline:
                raise OfflineCacheMiss("catalog search not cached; run once online")
            features, body, pages = [], dict(base), 0
            while True:
                page = _json(self._post(CATALOG_URL, body, "application/geo+json"))
                features.extend(page.get("features", []))
                nxt = (page.get("context") or {}).get("next")
                pages += 1
                if nxt is None or pages > 50:
                    break
                body = {**base, "next": nxt}
            self.cache.put_json(key, features, {"source": CATALOG_URL, "request": base})
        return _scenes_from_features(features, bbox_wgs84)

    def fetch_s1_gamma0(
        self,
        bbox_utm: tuple[float, float, float, float],
        epsg: int,
        scene: S1Scene,
        resolution_m: float = 10.0,
        window_min: int = 20,
    ) -> bytes:
        t0 = scene.acquired.timestamp() - window_min * 60
        t1 = scene.acquired.timestamp() + window_min * 60
        iso = lambda t: datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = {
            "input": {
                "bounds": {"bbox": list(bbox_utm), "properties": {"crs": f"http://www.opengis.net/def/crs/EPSG/0/{epsg}"}},
                "data": [
                    {
                        "type": "sentinel-1-grd",
                        "dataFilter": {
                            "timeRange": {"from": iso(t0), "to": iso(t1)},
                            "acquisitionMode": "IW",
                            "polarization": "DV",
                            "resolution": "HIGH",
                            "orbitDirection": scene.orbit_state.upper(),
                        },
                        "processing": {"backCoeff": "GAMMA0_TERRAIN", "orthorectify": True, "demInstance": "COPERNICUS_30"},
                    }
                ],
            },
            "output": {"resx": resolution_m, "resy": resolution_m, "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
            "evalscript": S1_EVALSCRIPT,
        }
        key = self.cache.key("s1-gamma0", payload)
        raw = self.cache.get_bytes(key)
        if raw is not None:
            return raw
        if self.offline:
            raise OfflineCacheMiss(f"scene {scene.scene_id} not cached; run once online")
        log.info("process api: %s (%s)", scene.scene_id, scene.acquired.isoformat())
        raw = self._post(PROCESS_URL, payload, "image/tiff")
        self.cache.put_bytes(key, raw, {"source": PROCESS_URL, "scene": scene.as_dict(), "epsg": epsg, "bbox": list(bbox_utm)})
        return raw


def estimate_pu(payload: dict) -> float:
    out = payload.get("output", {})
    if "width" in out:
        px = out["width"] * out["height"]
    else:
        b = payload["input"]["bounds"]["bbox"]
        px = ((b[2] - b[0]) / out.get("resx", 10)) * ((b[3] - b[1]) / out.get("resy", 10))
    data = payload["input"]["data"][0]
    s1 = data.get("type") == "sentinel-1-grd"
    bands = 2 if s1 else 5
    return max(px / 262144.0, 0.01) * max(1.0, bands / 3.0) * 2.0 * (2.0 if s1 else 1.0)


def _json(raw: bytes) -> dict:
    return json.loads(raw)


def _scenes_from_features(features: list[dict], aoi_bbox: tuple[float, float, float, float] | None = None) -> list[S1Scene]:
    from shapely.geometry import box, shape
    from shapely.ops import unary_union

    aoi = box(*aoi_bbox) if aoi_bbox else None
    rows = []
    for f in features:
        p = f.get("properties", {})
        dt = p.get("datetime")
        if not dt:
            continue
        platform = str(p.get("platform") or f.get("id", "")[:3]).upper()
        orbit_state = str(p.get("sat:orbit_state", "")).lower()
        if orbit_state not in ("ascending", "descending"):
            continue
        rel = p.get("sat:relative_orbit")
        if rel is None:
            rel = _relative_orbit(platform, p.get("sat:absolute_orbit"))
        acquired = _parse_dt(dt)
        if rel is not None:
            track = f"{orbit_state}-r{int(rel):03d}"
        else:
            minutes = acquired.hour * 60 + acquired.minute
            track = f"{orbit_state}-t{(minutes // 10) * 10:04d}"
        geom = shape(f["geometry"]) if f.get("geometry") else None
        rows.append((acquired, f.get("id", "?"), platform, orbit_state, int(rel) if rel is not None else None, track, geom))
    rows.sort(key=lambda r: r[0])

    passes: list[list] = []
    for r in rows:
        if passes and passes[-1][0][5] == r[5] and abs((r[0] - passes[-1][0][0]).total_seconds()) < 300:
            passes[-1].append(r)
        else:
            passes.append([r])

    out = []
    for group in passes:
        first = group[0]
        cov = 1.0
        if aoi is not None:
            geoms = [g[6] for g in group if g[6] is not None]
            cov = float(unary_union(geoms).intersection(aoi).area / aoi.area) if geoms else 0.0
        out.append(S1Scene(first[1], first[0], first[2], first[3], first[4], first[5], cov))
    return out
