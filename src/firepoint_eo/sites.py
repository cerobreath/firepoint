from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from .cache import DiskCache
from .net import build_session

log = logging.getLogger(__name__)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

OSM_CLASSES: list[tuple[str, str, float]] = [
    ('nwr["power"~"^(substation|plant)$"]', "energy", 0.9),
    ('nwr["amenity"~"^(hospital|clinic)$"]', "health", 0.9),
    ('nwr["emergency"="ambulance_station"]', "emergency", 0.8),
    ('nwr["amenity"="fire_station"]', "emergency", 0.8),
    ('nwr["man_made"~"^(water_works|wastewater_plant|pumping_station)$"]', "water", 0.8),
    ('nwr["amenity"="shelter"]', "shelter", 0.7),
    ('nwr["amenity"="school"]', "school", 0.5),
    ('way["bridge"="yes"]["highway"~"^(motorway|trunk|primary|secondary)$"]', "bridge", 0.7),
    ('nwr["amenity"="fuel"]', "fuel", 0.4),
]


@dataclass(frozen=True)
class Site:
    name: str
    kind: str
    lon: float
    lat: float
    weight: float
    source: str


def load_designated(path: Path) -> list[Site]:
    data = json.loads(Path(path).read_text())
    out = []
    for f in data.get("features", []):
        g = f.get("geometry") or {}
        if g.get("type") != "Point":
            continue
        p = f.get("properties") or {}
        lon, lat = g["coordinates"][:2]
        out.append(
            Site(
                name=str(p.get("name", "designated site")),
                kind=str(p.get("kind", "designated")),
                lon=float(lon),
                lat=float(lat),
                weight=float(p.get("weight", 1.0)),
                source="operator",
            )
        )
    return out


def fetch_osm(bbox: tuple[float, float, float, float], cache: DiskCache, offline: bool = False, timeout: int = 60) -> list[Site]:
    w, s, e, n = bbox
    bb = f"({s},{w},{n},{e})"
    body = "[out:json][timeout:50];(" + "".join(f"{sel}{bb};" for sel, _, _ in OSM_CLASSES) + ");out center tags;"
    key = cache.key("overpass", body)
    raw = cache.get_bytes(key)
    if raw is None:
        if offline:
            log.warning("overpass cache miss in offline mode; continuing without OSM sites")
            return []
        session = build_session()
        try:
            r = session.post(OVERPASS_URL, data={"data": body}, timeout=timeout)
            r.raise_for_status()
        except Exception as exc:
            log.warning("overpass request failed (%s); continuing without OSM sites", exc)
            return []
        raw = r.content
        cache.put_bytes(key, raw, {"source": OVERPASS_URL, "bbox": list(bbox)})
    return _parse_overpass(json.loads(raw))


def _classify(tags: dict) -> tuple[str, float] | None:
    power, amenity, mm = tags.get("power"), tags.get("amenity"), tags.get("man_made")
    if power in ("substation", "plant"):
        return "energy", 0.9
    if amenity in ("hospital", "clinic"):
        return "health", 0.9
    if tags.get("emergency") == "ambulance_station" or amenity == "fire_station":
        return "emergency", 0.8
    if mm in ("water_works", "wastewater_plant", "pumping_station"):
        return "water", 0.8
    if amenity == "shelter":
        return "shelter", 0.7
    if tags.get("bridge") == "yes":
        return "bridge", 0.7
    if amenity == "school":
        return "school", 0.5
    if amenity == "fuel":
        return "fuel", 0.4
    return None


def _parse_overpass(payload: dict) -> list[Site]:
    out = []
    for el in payload.get("elements", []):
        tags = el.get("tags") or {}
        cls = _classify(tags)
        if cls is None:
            continue
        if "lat" in el:
            lat, lon = el["lat"], el["lon"]
        elif "center" in el:
            lat, lon = el["center"]["lat"], el["center"]["lon"]
        else:
            continue
        name = tags.get("name:en") or tags.get("name") or f"{cls[0]} (osm {el['type']}/{el['id']})"
        out.append(Site(name=name, kind=cls[0], lon=float(lon), lat=float(lat), weight=cls[1], source=f"osm:{el['type']}/{el['id']}"))
    return out
