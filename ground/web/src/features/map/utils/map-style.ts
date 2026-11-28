import type {
  FillLayerSpecification,
  RasterSourceSpecification,
  StyleSpecification,
} from "maplibre-gl"

import { themeColor } from "@/utils/theme-color"

import { HEAT_CLASS_OPACITY, HEAT_CLASSES } from "./h3-aggregation"

export const BASEMAPS = ["satellite", "streets"] as const
export type Basemap = (typeof BASEMAPS)[number]

export const isBasemap = (value: string): value is Basemap =>
  BASEMAPS.some((basemap) => basemap === value)

export const BASEMAP_LABEL: Record<Basemap, string> = {
  satellite: "Satellite",
  streets: "Streets",
}

export const BASEMAP_ATTRIBUTION: Record<Basemap, string> = {
  satellite:
    "Sentinel-2 cloudless 2023 by EOX (contains modified Copernicus Sentinel data 2023)",
  streets: "© OpenStreetMap contributors",
}

const BASEMAP_SOURCE: Record<Basemap, RasterSourceSpecification> = {
  satellite: {
    type: "raster",
    tileSize: 256,
    maxzoom: 15,
    tiles: [
      "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2023_3857/default/g/{z}/{y}/{x}.jpg",
    ],
    attribution: BASEMAP_ATTRIBUTION.satellite,
  },
  streets: {
    type: "raster",
    tileSize: 256,
    maxzoom: 19,
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    attribution: BASEMAP_ATTRIBUTION.streets,
  },
}

export const LAYER = {
  base: "base",
  dim: "dim",
  ownAccuracy: "own-accuracy",
  nodeAccuracy: "node-accuracy",
} as const

export const heatLayerId = (res: number) => `heat-fill-r${res}`

export const SOURCE = {
  base: "base",
  dim: "dim",
  heat: "heat",
  ownAccuracy: "own-accuracy",
  nodeAccuracy: "node-accuracy",
} as const

const BASE_PAINT = { "raster-fade-duration": 150 }

export const basemapSource = (basemap: Basemap) => BASEMAP_SOURCE[basemap]

export const baseLayer = () => ({
  id: LAYER.base,
  type: "raster" as const,
  source: SOURCE.base,
  paint: BASE_PAINT,
})

export const initialStyle = (basemap: Basemap): StyleSpecification => ({
  version: 8,
  sources: { [SOURCE.base]: basemapSource(basemap) },
  layers: [baseLayer()],
})

export const WORLD_POLYGON = {
  type: "Feature" as const,
  properties: {},
  geometry: {
    type: "Polygon" as const,
    coordinates: [
      [
        [-180, -85],
        [180, -85],
        [180, 85],
        [-180, 85],
        [-180, -85],
      ],
    ],
  },
}

export const dimColor = () => themeColor("--map-dim", 1, "rgba(0, 0, 0, 0)")

export const heatPalette = () =>
  new Map(
    HEAT_CLASSES.map((heatClass) => [
      heatClass,
      {
        color: themeColor(`--heat-${heatClass}`),
        opacity: HEAT_CLASS_OPACITY[heatClass - 1],
      },
    ])
  )

export const HEAT_PAINT: FillLayerSpecification["paint"] = {
  "fill-color": ["get", "color"],
  "fill-opacity": ["get", "opacity"],
  "fill-antialias": false,
}
