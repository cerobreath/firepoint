export type CoordinateFormat = "DD" | "DMS"

export const COORDINATE_FORMATS: CoordinateFormat[] = ["DD", "DMS"]

const DD_DIGITS = 4
const METRES_PER_KM = 1000

const dms = (value: number, positive: string, negative: string) => {
  const absolute = Math.abs(value)
  const degrees = Math.floor(absolute)
  const minutesFull = (absolute - degrees) * 60
  const minutes = Math.floor(minutesFull)
  const seconds = (minutesFull - minutes) * 60
  const hemisphere = value < 0 ? negative : positive
  return `${degrees}°${String(minutes).padStart(2, "0")}′${seconds.toFixed(1).padStart(4, "0")}″${hemisphere}`
}

export function formatPosition(
  [lon, lat]: readonly [number, number],
  format: CoordinateFormat
): string {
  if (format === "DMS") return `${dms(lat, "N", "S")} ${dms(lon, "E", "W")}`
  return `${lat.toFixed(DD_DIGITS)}, ${lon.toFixed(DD_DIGITS)}`
}

export function formatUncertainty(metres: number): string {
  if (metres >= METRES_PER_KM)
    return `±${Number((metres / METRES_PER_KM).toFixed(1))} km`
  return `±${Math.round(metres)} m`
}
