import { layers as protomapsLayers, namedFlavor } from "@protomaps/basemaps"
import type {
  FillLayerSpecification,
  LayerSpecification,
  RasterSourceSpecification,
  SourceSpecification,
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

export const COPERNICUS_ATTRIBUTION =
  "Contains modified Copernicus Sentinel data 2026 (Sentinel-2 L3 quarterly mosaic, CDSE)"
export const PROTOMAPS_ATTRIBUTION = "Protomaps © OpenStreetMap"

export const BASEMAP_ATTRIBUTION: Record<Basemap, string> = {
  satellite: `${COPERNICUS_ATTRIBUTION} · ${PROTOMAPS_ATTRIBUTION}`,
  streets: PROTOMAPS_ATTRIBUTION,
}

export const BASEMAP_PATH = "/basemap"
export const BASEMAP_ARCHIVE = {
  vector: "kyiv-oblast.pmtiles",
  imagery: "s2-mosaic-2026q3.pmtiles",
} as const

type Bounds = [west: number, south: number, east: number, north: number]

export const IMAGERY_REGION = {
  bounds: [29.5, 49.5, 31.5, 51.0] as Bounds,
  minzoom: 5,
  maxzoom: 11,
}
export const IMAGERY_DETAIL = {
  bounds: [31.21, 50.1, 31.91, 50.39] as Bounds,
  minzoom: 12,
  maxzoom: 14,
}

export const BASEMAP_SOURCE = {
  vector: "basemap-vector",
  imageryRegion: "basemap-imagery-region",
  imageryDetail: "basemap-imagery-detail",
} as const
type BasemapSourceId = (typeof BASEMAP_SOURCE)[keyof typeof BASEMAP_SOURCE]

const ARCHIVE_OF_SOURCE: Record<BasemapSourceId, string> = {
  [BASEMAP_SOURCE.vector]: BASEMAP_ARCHIVE.vector,
  [BASEMAP_SOURCE.imageryRegion]: BASEMAP_ARCHIVE.imagery,
  [BASEMAP_SOURCE.imageryDetail]: BASEMAP_ARCHIVE.imagery,
}

export const isBasemapSource = (id: string): id is BasemapSourceId =>
  Object.values(BASEMAP_SOURCE).some((source) => source === id)

const BASEMAP_FLAVOR: Record<Basemap, string> = {
  satellite: "dark",
  streets: "light",
}

const LABEL_LANGUAGE = "en"

const assetsUrl = (origin: string) => `${origin}${BASEMAP_PATH}/assets`
const archiveUrl = (origin: string, archive: string) =>
  `pmtiles://${origin}${BASEMAP_PATH}/${archive}`

export const basemapGlyphs = (origin: string) =>
  `${assetsUrl(origin)}/fonts/{fontstack}/{range}.pbf`

export const basemapSprite = (basemap: Basemap, origin: string) =>
  `${assetsUrl(origin)}/sprites/v4/${BASEMAP_FLAVOR[basemap]}`

const imagerySource = (
  origin: string,
  { bounds, minzoom, maxzoom }: typeof IMAGERY_REGION
): RasterSourceSpecification => ({
  type: "raster",
  tiles: [`${archiveUrl(origin, BASEMAP_ARCHIVE.imagery)}/{z}/{x}/{y}`],
  tileSize: 256,
  bounds,
  minzoom,
  maxzoom,
  attribution: COPERNICUS_ATTRIBUTION,
})

export const basemapSources = (
  origin: string
): Record<BasemapSourceId, SourceSpecification> => ({
  [BASEMAP_SOURCE.vector]: {
    type: "vector",
    url: archiveUrl(origin, BASEMAP_ARCHIVE.vector),
    attribution: PROTOMAPS_ATTRIBUTION,
  },
  [BASEMAP_SOURCE.imageryRegion]: imagerySource(origin, IMAGERY_REGION),
  [BASEMAP_SOURCE.imageryDetail]: imagerySource(origin, IMAGERY_DETAIL),
})

const vectorLayers = (basemap: Basemap, labelsOnly = false) =>
  protomapsLayers(BASEMAP_SOURCE.vector, namedFlavor(BASEMAP_FLAVOR[basemap]), {
    lang: LABEL_LANGUAGE,
    labelsOnly,
  }) as LayerSpecification[]

const imageryLayer = (
  id: string,
  source: BasemapSourceId,
  minzoom: number
): LayerSpecification => ({
  id,
  type: "raster",
  source,
  minzoom,
  paint: { "raster-fade-duration": 150 },
})

const satelliteLayers = () => {
  const labels = vectorLayers("satellite", true)
  const labelIds = new Set(labels.map((layer) => layer.id))
  const ground = vectorLayers("satellite").filter(
    (layer) => !labelIds.has(layer.id)
  )
  return [
    ...ground,
    imageryLayer("imagery-region", BASEMAP_SOURCE.imageryRegion, 0),
    imageryLayer(
      "imagery-detail",
      BASEMAP_SOURCE.imageryDetail,
      IMAGERY_DETAIL.minzoom
    ),
    ...labels,
  ]
}

const LAYERS_OF_BASEMAP: Record<Basemap, () => LayerSpecification[]> = {
  satellite: satelliteLayers,
  streets: () => vectorLayers("streets"),
}

export const basemapLayerId = (basemap: Basemap, id: string) =>
  `${basemap}:${id}`

const visibilityFor = (basemap: Basemap, shown: Basemap) =>
  basemap === shown ? ("visible" as const) : ("none" as const)

export const basemapLayers = (shown: Basemap): LayerSpecification[] =>
  BASEMAPS.flatMap((basemap) =>
    LAYERS_OF_BASEMAP[basemap]().map(
      (layer) =>
        ({
          ...layer,
          id: basemapLayerId(basemap, layer.id),
          layout: {
            ...layer.layout,
            visibility: visibilityFor(basemap, shown),
          },
        }) as LayerSpecification
    )
  )

export const basemapLayerVisibility = (shown: Basemap) =>
  BASEMAPS.flatMap((basemap) =>
    LAYERS_OF_BASEMAP[basemap]().map((layer) => ({
      id: basemapLayerId(basemap, layer.id),
      visibility: visibilityFor(basemap, shown),
    }))
  )

export const initialStyle = (
  basemap: Basemap,
  origin: string
): StyleSpecification => ({
  version: 8,
  glyphs: basemapGlyphs(origin),
  sprite: basemapSprite(basemap, origin),
  sources: basemapSources(origin),
  layers: basemapLayers(basemap),
})

type MapErrorEvent = { error: { message: string }; sourceId?: string }

export const createBasemapErrorReporter = (
  warn: (message: string) => void = console.warn,
  fail: (error: MapErrorEvent["error"]) => void = console.error
) => {
  const reported = new Set<string>()
  return ({ error, sourceId }: MapErrorEvent) => {
    if (!sourceId || !isBasemapSource(sourceId)) {
      fail(error)
      return
    }
    const archive = ARCHIVE_OF_SOURCE[sourceId]
    if (reported.has(archive)) return
    reported.add(archive)
    warn(
      `Basemap archive ${BASEMAP_PATH}/${archive} unavailable, map continues without it: ${error.message}`
    )
  }
}

export const LAYER = {
  dim: "dim",
  ownAccuracy: "own-accuracy",
  nodeAccuracy: "node-accuracy",
} as const

export const heatLayerId = (res: number) => `heat-fill-r${res}`

export const SOURCE = {
  dim: "dim",
  heat: "heat",
  ownAccuracy: "own-accuracy",
  nodeAccuracy: "node-accuracy",
} as const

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
