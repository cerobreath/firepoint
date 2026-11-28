import type { ReviewStatus } from "@/types/api"

export type ListTab = ReviewStatus | "all"
export type SensorFilter = "radar" | "optical" | "thermal" | "ground"
export type SortKey = "rank" | "score" | "confidence" | "last_observed"
export type SortDirection = "asc" | "desc"
export type ListSort = { key: SortKey; direction: SortDirection }

export const LIST_TABS: readonly ListTab[] = [
  "pending_review",
  "all",
  "confirmed",
  "rejected",
]

export const SENSOR_FILTERS: readonly SensorFilter[] = [
  "radar",
  "optical",
  "thermal",
  "ground",
]

const SORT_KEYS: readonly SortKey[] = [
  "rank",
  "score",
  "confidence",
  "last_observed",
]

export const DEFAULT_TAB: ListTab = "pending_review"

export const DEFAULT_DIRECTION: Record<SortKey, SortDirection> = {
  rank: "asc",
  score: "desc",
  confidence: "desc",
  last_observed: "desc",
}

export const DEFAULT_SORT: ListSort = { key: "score", direction: "desc" }

export const LIST_PARAM = {
  tab: "filter",
  sensors: "sensors",
  inMapView: "inview",
  sort: "sort",
  direction: "dir",
  candidate: "candidate",
} as const

const isOneOf = <T extends string>(
  options: readonly T[],
  value: string | null
): value is T => value !== null && options.some((option) => option === value)

export const parseTab = (raw: string | null): ListTab =>
  isOneOf(LIST_TABS, raw) ? raw : DEFAULT_TAB

export const parseSensors = (raw: string | null): SensorFilter[] =>
  SENSOR_FILTERS.filter((sensor) => raw?.split(",").includes(sensor))

export function parseSort(
  rawKey: string | null,
  rawDirection: string | null
): ListSort {
  if (!isOneOf(SORT_KEYS, rawKey)) return DEFAULT_SORT
  const direction = isOneOf(["asc", "desc"] as const, rawDirection)
    ? rawDirection
    : DEFAULT_DIRECTION[rawKey]
  return { key: rawKey, direction }
}

export const nextSort = (current: ListSort, key: SortKey): ListSort =>
  current.key === key
    ? { key, direction: current.direction === "asc" ? "desc" : "asc" }
    : { key, direction: DEFAULT_DIRECTION[key] }
