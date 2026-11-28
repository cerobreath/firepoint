import { metersPerPixel } from "./h3-aggregation"

export const MAX_SCALE_BAR_PX = 100
const NICE_STEPS = [1, 2, 5]
const KILOMETRE_M = 1000

export type ScaleBar = { widthPx: number; label: string }

export function scaleBarFor(
  zoom: number,
  latitude: number,
  maxPx = MAX_SCALE_BAR_PX
): ScaleBar {
  const mpp = metersPerPixel(zoom, latitude)
  const maxMeters = mpp * maxPx
  const magnitude = 10 ** Math.floor(Math.log10(maxMeters))
  const step =
    [...NICE_STEPS].reverse().find((n) => n * magnitude <= maxMeters) ?? 1
  const meters = step * magnitude
  const label =
    meters >= KILOMETRE_M ? `${meters / KILOMETRE_M} km` : `${meters} m`
  return { widthPx: Math.round(meters / mpp), label }
}
