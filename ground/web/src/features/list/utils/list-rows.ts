import type { Candidate, Sensor } from "@/types/api"

import type { ListSort, ListTab, SensorFilter, SortKey } from "./list-params"

export const SENSOR_OF_FILTER: Record<SensorFilter, Sensor> = {
  radar: "sentinel-1",
  optical: "sentinel-2",
  thermal: "sentinel-3",
  ground: "thermal-ground",
}

const METERS_PER_KM = 1000
const RANK_DIGITS = 2

export const formatRank = (rank: number) =>
  String(rank).padStart(RANK_DIGITS, "0")

export const formatCoordinates = ([lon, lat]: readonly [number, number]) =>
  `${lat.toFixed(4)}, ${lon.toFixed(4)}`

export type SiteLabel = { text: string; named: boolean }

export const siteLabel = (candidate: Candidate): SiteLabel => {
  const site = candidate.properties.nearest_site
  return site
    ? { text: site.name, named: true }
    : { text: formatCoordinates(candidate.properties.centroid), named: false }
}

export const formatScoreRange = (candidate: Candidate) => {
  const mc = candidate.properties.mc
  if (mc?.score_p10 === undefined || mc.score_p90 === undefined) return "—"
  return `${Math.round(mc.score_p10)}-${Math.round(mc.score_p90)}`
}

export const formatConfidence = (confidence: number) =>
  `${Math.round(confidence * 100)}%`

export const formatPosition = (uncertaintyM: number) =>
  uncertaintyM >= METERS_PER_KM
    ? `±${Math.round(uncertaintyM / METERS_PER_KM)} km`
    : `±${Math.round(uncertaintyM)} m`

export const matchesSensors = (
  candidate: Candidate,
  sensors: readonly SensorFilter[]
) =>
  sensors.length === 0 ||
  sensors.some((filter) =>
    candidate.properties.sensors.includes(SENSOR_OF_FILTER[filter])
  )

const RANK_QUERY = /^#?0*(\d+)$/

export function matchesQuery(candidate: Candidate, query: string) {
  const needle = query.trim().toLowerCase()
  if (!needle) return true
  const rankMatch = RANK_QUERY.exec(needle)
  if (rankMatch) return candidate.properties.rank === Number(rankMatch[1])
  const site = candidate.properties.nearest_site
  const haystack = [
    site?.name,
    site?.kind,
    formatCoordinates(candidate.properties.centroid),
    candidate.id,
  ]
  return haystack.some((value) => value?.toLowerCase().includes(needle))
}

export const matchesTab = (candidate: Candidate, tab: ListTab) =>
  tab === "all" || candidate.properties.status === tab

export type TabCounts = Record<ListTab, number>

export function countByTab(candidates: readonly Candidate[]): TabCounts {
  const counts: TabCounts = {
    pending_review: 0,
    all: candidates.length,
    confirmed: 0,
    rejected: 0,
  }
  for (const candidate of candidates) counts[candidate.properties.status] += 1
  return counts
}

const SORT_VALUE: Record<SortKey, (candidate: Candidate) => number> = {
  rank: (candidate) => candidate.properties.rank,
  score: (candidate) => candidate.properties.score,
  confidence: (candidate) => candidate.properties.confidence,
  last_observed: (candidate) => Date.parse(candidate.properties.last_observed),
}

export function sortCandidates(
  candidates: readonly Candidate[],
  { key, direction }: ListSort
) {
  const sign = direction === "asc" ? 1 : -1
  const value = SORT_VALUE[key]
  return [...candidates].sort(
    (a, b) =>
      sign * (value(a) - value(b)) || a.properties.rank - b.properties.rank
  )
}
