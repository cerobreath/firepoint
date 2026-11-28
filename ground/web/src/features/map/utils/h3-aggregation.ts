import type { Feature, FeatureCollection, Polygon } from "geojson"
import {
  cellToBoundary,
  cellToLatLng,
  cellToParent,
  getHexagonAreaAvg,
  getHexagonEdgeLengthAvg,
  getResolution,
  UNITS,
} from "h3-js"

import type { Surface } from "@/types/api"

export const COARSEST_HEAT_RES = 4
export const FINEST_HEAT_RES = 10
export const MIN_CELL_PX = 40
export const CELL_DRAW_SCALE = 0.9

export const HEAT_BREAKS = [0.01, 0.05, 0.15, 0.35, 0.7] as const
export const HEAT_CLASS_OPACITY = [0.4, 0.46, 0.52, 0.59, 0.65] as const
export const HEAT_CLASS_LABELS = [
  "1–5%",
  "5–15%",
  "15–35%",
  "35–70%",
  "≥70%",
] as const

export type HeatClass = 1 | 2 | 3 | 4 | 5

const EARTH_CIRCUMFERENCE_M = 40_075_016.686
const MAPLIBRE_TILE_PX = 512
const SQRT_3 = Math.sqrt(3)

export const metersPerPixel = (zoom: number, latitude: number) =>
  (EARTH_CIRCUMFERENCE_M * Math.cos((latitude * Math.PI) / 180)) /
  (MAPLIBRE_TILE_PX * 2 ** zoom)

export const cellWidthMeters = (res: number) =>
  getHexagonEdgeLengthAvg(res, UNITS.m) * SQRT_3

export const cellWidthPx = (res: number, zoom: number, latitude: number) =>
  cellWidthMeters(res) / metersPerPixel(zoom, latitude)

export function resolutionForZoom(
  zoom: number,
  latitude: number,
  finest = FINEST_HEAT_RES
) {
  for (let res = finest; res > COARSEST_HEAT_RES; res--)
    if (cellWidthPx(res, zoom, latitude) >= MIN_CELL_PX) return res
  return COARSEST_HEAT_RES
}

export const MAX_MAP_ZOOM = 24

export const zoomWhereCellReaches = (
  res: number,
  latitude: number,
  widthPx = MIN_CELL_PX
) =>
  Math.log2(
    (widthPx * EARTH_CIRCUMFERENCE_M * Math.cos((latitude * Math.PI) / 180)) /
      (MAPLIBRE_TILE_PX * cellWidthMeters(res))
  )

export type ResolutionZoomRange = {
  res: number
  minzoom: number
  maxzoom: number
}

export function resolutionZoomRanges(
  latitude: number,
  finest = FINEST_HEAT_RES
): ResolutionZoomRange[] {
  const ranges: ResolutionZoomRange[] = []
  for (let res = COARSEST_HEAT_RES; res <= finest; res++)
    ranges.push({
      res,
      minzoom:
        res === COARSEST_HEAT_RES ? 0 : zoomWhereCellReaches(res, latitude),
      maxzoom:
        res === finest ? MAX_MAP_ZOOM : zoomWhereCellReaches(res + 1, latitude),
    })
  return ranges
}

export const HEAT_CLASSES: HeatClass[] = [1, 2, 3, 4, 5]

export const heatClassOf = (p: number): HeatClass | null => {
  const index = HEAT_BREAKS.findLastIndex((lower) => p >= lower)
  return index === -1 ? null : HEAT_CLASSES[index]
}

export type HeatCell = { h3: string; p: number }

export const surfaceCells = (surface: Surface | undefined): HeatCell[] =>
  (surface?.features ?? []).map((feature) => ({
    h3: feature.properties.h3,
    p: feature.properties.p,
  }))

export function aggregateToResolution(
  cells: HeatCell[],
  res: number
): HeatCell[] {
  const maxByCell = new Map<string, number>()
  for (const cell of cells) {
    const target =
      getResolution(cell.h3) > res ? cellToParent(cell.h3, res) : cell.h3
    maxByCell.set(target, Math.max(maxByCell.get(target) ?? 0, cell.p))
  }
  return [...maxByCell].map(([h3, p]) => ({ h3, p }))
}

export const scaledCellRing = (h3: string, scale = CELL_DRAW_SCALE) => {
  const [centerLat, centerLng] = cellToLatLng(h3)
  return cellToBoundary(h3, true).map(([lng, lat]) => [
    centerLng + (lng - centerLng) * scale,
    centerLat + (lat - centerLat) * scale,
  ])
}

export type HeatProperties = {
  h3: string
  p: number
  heatClass: HeatClass
  res: number
}

export function heatFeatures(
  cells: HeatCell[],
  res: number
): FeatureCollection<Polygon, HeatProperties> {
  const features = aggregateToResolution(cells, res).flatMap(
    ({ h3, p }): Feature<Polygon, HeatProperties>[] => {
      const heatClass = heatClassOf(p)
      if (heatClass === null) return []
      return [
        {
          type: "Feature",
          id: h3,
          geometry: { type: "Polygon", coordinates: [scaledCellRing(h3)] },
          properties: { h3, p, heatClass, res },
        },
      ]
    }
  )
  return { type: "FeatureCollection", features }
}

export function heatFeaturesForAllResolutions(
  cells: HeatCell[],
  finest = FINEST_HEAT_RES
): FeatureCollection<Polygon, HeatProperties> {
  const features: Feature<Polygon, HeatProperties>[] = []
  for (let res = COARSEST_HEAT_RES; res <= finest; res++)
    features.push(...heatFeatures(cells, res).features)
  return { type: "FeatureCollection", features }
}

export const cellAreaKm2 = (res: number) => getHexagonAreaAvg(res, UNITS.km2)

const significant = (value: number, digits: number) =>
  Number(value.toPrecision(digits)).toString()

export const formatCellArea = (res: number) => {
  const area = cellAreaKm2(res)
  if (area >= 10) return `${Math.round(area)} km²`
  return `${significant(area, 2)} km²`
}
