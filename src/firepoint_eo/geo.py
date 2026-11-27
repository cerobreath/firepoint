from __future__ import annotations

import shapely
from pyproj import Transformer


def reproject(geom, src_epsg: int, dst_epsg: int):
    tr = Transformer.from_crs(src_epsg, dst_epsg, always_xy=True)
    return shapely.transform(geom, lambda x, y: tr.transform(x, y), interleaved=False)
