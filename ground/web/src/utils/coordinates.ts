import { forward } from "mgrs"

export const COORDINATE_FORMATS = ["DD", "DMS", "MGRS"] as const
export type CoordinateFormat = (typeof COORDINATE_FORMATS)[number]

export const isCoordinateFormat = (value: string): value is CoordinateFormat =>
  COORDINATE_FORMATS.some((format) => format === value)

const DD_DIGITS = 4
const MGRS_METRE_DIGITS = 5
const SECONDS_PER_DEGREE = 3600
const SECONDS_PER_MINUTE = 60

export const formatDecimalDegrees = (lon: number, lat: number) =>
  `${lat.toFixed(DD_DIGITS)}, ${lon.toFixed(DD_DIGITS)}`

const pad2 = (value: number) => String(value).padStart(2, "0")

const toDms = (value: number, positive: string, negative: string) => {
  const totalSeconds = Math.round(Math.abs(value) * SECONDS_PER_DEGREE)
  const degrees = Math.floor(totalSeconds / SECONDS_PER_DEGREE)
  const minutes = Math.floor(
    (totalSeconds % SECONDS_PER_DEGREE) / SECONDS_PER_MINUTE
  )
  const seconds = totalSeconds % SECONDS_PER_MINUTE
  const hemisphere = value < 0 ? negative : positive
  return `${degrees}°${pad2(minutes)}′${pad2(seconds)}″${hemisphere}`
}

export const formatDms = (lon: number, lat: number) =>
  `${toDms(lat, "N", "S")} ${toDms(lon, "E", "W")}`

export const compactMgrs = (lon: number, lat: number): string | null => {
  try {
    return forward([lon, lat], MGRS_METRE_DIGITS)
  } catch {
    return null
  }
}

const MGRS_PARTS = /^(\d{1,2}[A-Z])([A-Z]{2})(\d+)$/

export const formatMgrs = (lon: number, lat: number): string | null => {
  const compact = compactMgrs(lon, lat)
  const parts = compact ? MGRS_PARTS.exec(compact) : null
  if (!parts) return compact
  const [, zone, square, digits] = parts
  const half = digits.length / 2
  return `${zone} ${square} ${digits.slice(0, half)} ${digits.slice(half)}`
}

export const formatCoordinate = (
  format: CoordinateFormat,
  lon: number,
  lat: number
) => {
  if (format === "DMS") return formatDms(lon, lat)
  if (format === "MGRS")
    return formatMgrs(lon, lat) ?? formatDecimalDegrees(lon, lat)
  return formatDecimalDegrees(lon, lat)
}
