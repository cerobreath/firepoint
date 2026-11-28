import type { Evidence } from "@/types/api"

export const DAY_MS = 86_400_000
const MAX_DAY_LABELS = 5

export type TimelineTick = { at: number; label: string | null }

export type TimelineScale = {
  start: number
  end: number
  ticks: TimelineTick[]
  position: (iso: string) => number
}

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
]

export const formatDay = (epochMs: number) => {
  const date = new Date(epochMs)
  return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]}`
}

export const formatUtcClock = (iso: string) =>
  new Date(iso).toISOString().slice(11, 16)

export const formatObservedAt = (iso: string) =>
  `${formatDay(Date.parse(iso))} ${formatUtcClock(iso)}`

const startOfUtcDay = (epochMs: number) => Math.floor(epochMs / DAY_MS) * DAY_MS

export function timelineScale(evidence: Evidence[]): TimelineScale | null {
  if (evidence.length === 0) return null
  const times = evidence.map((e) => new Date(e.observed_at).getTime())
  const start = startOfUtcDay(Math.min(...times))
  const end = startOfUtcDay(Math.max(...times)) + DAY_MS
  const days = Math.round((end - start) / DAY_MS)
  const labelEvery = Math.ceil(days / MAX_DAY_LABELS)
  const ticks = Array.from({ length: days + 1 }, (_, index) => {
    const at = start + index * DAY_MS
    const labelled = index < days && index % labelEvery === 0
    return { at, label: labelled ? formatDay(at) : null }
  })
  return {
    start,
    end,
    ticks,
    position: (iso) => (new Date(iso).getTime() - start) / (end - start),
  }
}
