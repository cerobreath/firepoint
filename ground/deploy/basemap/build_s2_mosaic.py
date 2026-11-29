from __future__ import annotations

import argparse
import io
import json
import math
import os
import sqlite3
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT

STAC_ITEMS = "https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-global-mosaics/items"
EODATA_ENDPOINT = "eodata.dataspace.copernicus.eu"
CREDENTIALS_FILE = Path("~/.config/cdse/s3.env").expanduser()
WEB_MERCATOR_HALF = 20037508.342789244
TILE_PX = 256
RGB_BANDS = ("B04", "B03", "B02")
REFLECTANCE_WHITE = 2500.0
DISPLAY_GAMMA = 1 / 1.6
ATTRIBUTION = "Contains modified Copernicus Sentinel data {year} (Sentinel-2 L3 quarterly mosaic, CDSE)"


@dataclass(frozen=True)
class Area:
    west: float
    south: float
    east: float
    north: float
    max_zoom: int


def parse_area(text: str) -> Area:
    west, south, east, north, max_zoom = text.split(",")
    return Area(float(west), float(south), float(east), float(north), int(max_zoom))


def lonlat_to_tile(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    n = 2**zoom
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def tile_bounds_3857(x: int, y: int, zoom: int) -> tuple[float, float, float, float]:
    size = 2 * WEB_MERCATOR_HALF / 2**zoom
    west = -WEB_MERCATOR_HALF + x * size
    north = WEB_MERCATOR_HALF - y * size
    return west, north - size, west + size, north


def tiles_for(area: Area, min_zoom: int) -> set[tuple[int, int, int]]:
    out = set()
    for zoom in range(min_zoom, area.max_zoom + 1):
        x0, y0 = lonlat_to_tile(area.west, area.north, zoom)
        x1, y1 = lonlat_to_tile(area.east, area.south, zoom)
        out.update((zoom, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
    return out


def stac_items(bbox: tuple[float, float, float, float], quarter_start: str) -> list[dict]:
    query = f"{STAC_ITEMS}?bbox={','.join(map(str, bbox))}&datetime={quarter_start}T00:00:00Z&limit=100"
    with urllib.request.urlopen(query, timeout=60) as response:
        return json.load(response)["features"]


def configure_eodata_credentials() -> None:
    values = dict(os.environ)
    if CREDENTIALS_FILE.is_file():
        for line in CREDENTIALS_FILE.read_text().splitlines():
            key, sep, value = line.strip().removeprefix("export ").partition("=")
            if sep:
                values.setdefault(key, value.strip().strip('"'))
    os.environ["AWS_ACCESS_KEY_ID"] = values["CDSE_S3_ACCESS_KEY"]
    os.environ["AWS_SECRET_ACCESS_KEY"] = values["CDSE_S3_SECRET_KEY"]
    os.environ.update(
        AWS_S3_ENDPOINT=EODATA_ENDPOINT,
        AWS_VIRTUAL_HOSTING="FALSE",
        AWS_HTTPS="YES",
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
        GDAL_HTTP_MAX_RETRY="4",
        GDAL_HTTP_RETRY_DELAY="2",
    )


class MosaicReader:
    def __init__(self, items: list[dict]):
        self._paths = [{band: item["assets"][band]["href"].replace("s3://", "/vsis3/", 1) for band in RGB_BANDS} for item in items]
        self._footprints = [item["bbox"] for item in items]

    def render(self, x: int, y: int, zoom: int) -> bytes | None:
        bounds = tile_bounds_3857(x, y, zoom)
        rgb = np.zeros((3, TILE_PX, TILE_PX), dtype=np.float32)
        filled = np.zeros((TILE_PX, TILE_PX), dtype=bool)
        with rasterio.Env():
            for paths, footprint in zip(self._paths, self._footprints, strict=True):
                if not self._intersects(bounds, footprint):
                    continue
                layers = [self._read(paths[band], bounds, zoom) for band in RGB_BANDS]
                valid = (layers[0] > 0) & ~filled
                for i, layer in enumerate(layers):
                    rgb[i][valid] = layer[valid]
                filled |= valid
                if filled.all():
                    break
        if not filled.any():
            return None
        display = np.clip(rgb / REFLECTANCE_WHITE, 0, 1) ** DISPLAY_GAMMA
        image = Image.fromarray((np.moveaxis(display, 0, -1) * 255).astype(np.uint8), "RGB")
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=82, optimize=True)
        return buffer.getvalue()

    @staticmethod
    def _intersects(bounds: tuple[float, float, float, float], footprint: list[float]) -> bool:
        west, south, east, north = footprint
        x0, y0 = _to_3857(west, south)
        x1, y1 = _to_3857(east, north)
        return not (bounds[2] < x0 or bounds[0] > x1 or bounds[3] < y0 or bounds[1] > y1)

    @staticmethod
    def _read(path: str, bounds: tuple[float, float, float, float], zoom: int) -> np.ndarray:
        tile_transform = from_bounds(*bounds, TILE_PX, TILE_PX)
        with rasterio.open(path) as probe:
            level = _overview_level(probe.overviews(1), probe.res[0], _ground_metres_per_pixel(bounds, zoom))
        with (
            rasterio.open(path, overview_level=level) if level is not None else rasterio.open(path) as src,
            WarpedVRT(src, crs="EPSG:3857", transform=tile_transform, width=TILE_PX, height=TILE_PX, resampling=Resampling.average, nodata=0) as vrt,
        ):
            return vrt.read(1).astype(np.float32)


def _ground_metres_per_pixel(bounds: tuple[float, float, float, float], zoom: int) -> float:
    centre_lat = math.degrees(math.atan(math.sinh((bounds[1] + bounds[3]) / 2 / WEB_MERCATOR_HALF * math.pi)))
    return 2 * WEB_MERCATOR_HALF / 2**zoom / TILE_PX * math.cos(math.radians(centre_lat))


def _overview_level(factors: list[int], native_m: float, wanted_m: float) -> int | None:
    usable = [i for i, factor in enumerate(factors) if native_m * factor <= wanted_m]
    return usable[-1] if usable else None


def _to_3857(lon: float, lat: float) -> tuple[float, float]:
    return lon * WEB_MERCATOR_HALF / 180.0, math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * WEB_MERCATOR_HALF / math.pi


def open_mbtiles(path: Path, area: Area, max_zoom: int, quarter_start: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, check_same_thread=False)
    db.executescript(
        "CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT);"
        "CREATE TABLE IF NOT EXISTS tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB,"
        " PRIMARY KEY (zoom_level, tile_column, tile_row));"
    )
    metadata = {
        "name": f"Sentinel-2 L3 mosaic {quarter_start}",
        "format": "jpg",
        "type": "baselayer",
        "minzoom": "0",
        "maxzoom": str(max_zoom),
        "bounds": f"{area.west},{area.south},{area.east},{area.north}",
        "attribution": ATTRIBUTION.format(year=quarter_start[:4]),
    }
    db.executemany("INSERT OR REPLACE INTO metadata VALUES (?, ?)", metadata.items())
    return db


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quarter-start", default="2026-07-01")
    parser.add_argument("--region", type=parse_area, required=True, help="west,south,east,north,maxzoom for the whole area")
    parser.add_argument("--detail", type=parse_area, action="append", default=[], help="west,south,east,north,maxzoom for a sharper sub-area")
    parser.add_argument("--min-zoom", type=int, default=5)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    configure_eodata_credentials()
    region: Area = args.region
    items = stac_items((region.west, region.south, region.east, region.north), args.quarter_start)
    reader = MosaicReader(items)
    wanted = tiles_for(region, args.min_zoom)
    for detail in args.detail:
        wanted |= tiles_for(detail, region.max_zoom + 1)
    max_zoom = max([region.max_zoom, *(d.max_zoom for d in args.detail)])
    db = open_mbtiles(args.out, region, max_zoom, args.quarter_start)
    done = {(z, x, (2**z - 1) - row) for z, x, row in db.execute("SELECT zoom_level, tile_column, tile_row FROM tiles")}
    todo = sorted(wanted - done)
    print(f"{len(items)} mosaic tiles, {len(wanted)} map tiles wanted, {len(todo)} to render", flush=True)

    def render(tile: tuple[int, int, int]) -> tuple[tuple[int, int, int], bytes | None]:
        zoom, x, y = tile
        return tile, reader.render(x, y, zoom)

    with ThreadPoolExecutor(args.workers) as pool:
        for count, ((zoom, x, y), data) in enumerate(pool.map(render, todo), start=1):
            if data is not None:
                db.execute("INSERT OR REPLACE INTO tiles VALUES (?, ?, ?, ?)", (zoom, x, (2**zoom - 1) - y, data))
            if count % 100 == 0:
                db.commit()
                print(f"{count}/{len(todo)}", flush=True)
    db.commit()
    db.close()


if __name__ == "__main__":
    main()
