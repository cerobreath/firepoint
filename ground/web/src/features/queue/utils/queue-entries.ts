import type { QueueFilter } from "@/config/paths"
import type { AccessState, Candidate, Sensor } from "@/types/api"
import { compactMgrs, formatDecimalDegrees } from "@/utils/coordinates"
import { formatAge } from "@/utils/format-time"
import { accessStateOf, mostSevereAccess } from "@/utils/passability"

export const QUEUE_SORTS = ["score", "newest"] as const
export type QueueSort = (typeof QUEUE_SORTS)[number]

export const QUEUE_SORT_LABEL: Record<QueueSort, string> = {
  score: "Score",
  newest: "Newest",
}

export const isQueueSort = (value: string): value is QueueSort =>
  QUEUE_SORTS.some((sort) => sort === value)

export type SingleEntry = {
  kind: "single"
  key: string
  candidate: Candidate
}

export type GroupEntry = {
  kind: "group"
  key: string
  site: string
  members: Candidate[]
}

export type QueueEntry = SingleEntry | GroupEntry

export type ScoreRange = { low: number; high: number }

export type EntrySummary = {
  rank: number
  title: string
  named: boolean
  score: number
  range: ScoreRange | null
  sensors: Sensor[]
  lastObserved: string
  uncertaintyM: number
  count: number
  access: AccessState | null
}

const KILOMETRE_M = 1000
const HALF_TOLERANCE = 1e-9

export const roundHalfEven = (value: number) => {
  const floor = Math.floor(value)
  if (Math.abs(value - floor - 0.5) > HALF_TOLERANCE) return Math.round(value)
  return floor % 2 === 0 ? floor : floor + 1
}

export const formatRank = (rank: number) => String(rank).padStart(2, "0")

export const formatScore = (score: number) => String(roundHalfEven(score))

export const formatRange = (range: ScoreRange) =>
  `${roundHalfEven(range.low)}–${roundHalfEven(range.high)}`

export const formatUncertainty = (metres: number) =>
  `±${Number((metres / KILOMETRE_M).toFixed(1))} km`

export const showsUncertainty = (metres: number) => metres >= KILOMETRE_M

export const formatAgo = (iso: string, now: number) =>
  `${formatAge(now - new Date(iso).getTime())} ago`

const centroidOf = (candidate: Candidate) => candidate.properties.centroid

export const candidateTitle = (candidate: Candidate) =>
  candidate.properties.nearest_site?.name ??
  formatDecimalDegrees(...centroidOf(candidate))

const rangeOf = (candidate: Candidate): ScoreRange | null => {
  const mc = candidate.properties.mc
  if (mc?.score_p10 === undefined || mc.score_p90 === undefined) return null
  return { low: mc.score_p10, high: mc.score_p90 }
}

const mergeRanges = (ranges: (ScoreRange | null)[]): ScoreRange | null => {
  const known = ranges.filter((range): range is ScoreRange => range !== null)
  if (known.length === 0) return null
  return {
    low: Math.min(...known.map((range) => range.low)),
    high: Math.max(...known.map((range) => range.high)),
  }
}

const latest = (values: string[]) =>
  values.reduce((a, b) => (new Date(b) > new Date(a) ? b : a))

export const summarize = (entry: QueueEntry): EntrySummary => {
  if (entry.kind === "single") {
    const props = entry.candidate.properties
    return {
      rank: props.rank,
      title: candidateTitle(entry.candidate),
      named: props.nearest_site !== null,
      score: props.score,
      range: rangeOf(entry.candidate),
      sensors: props.sensors,
      lastObserved: props.last_observed,
      uncertaintyM: props.position_uncertainty_m,
      count: 1,
      access: accessStateOf(props),
    }
  }
  const props = entry.members.map((member) => member.properties)
  return {
    rank: Math.min(...props.map((p) => p.rank)),
    title: entry.site,
    named: true,
    score: Math.max(...props.map((p) => p.score)),
    range: mergeRanges(entry.members.map(rangeOf)),
    sensors: [...new Set(props.flatMap((p) => p.sensors))],
    lastObserved: latest(props.map((p) => p.last_observed)),
    uncertaintyM: Math.max(...props.map((p) => p.position_uncertainty_m)),
    count: entry.members.length,
    access: mostSevereAccess(props.map(accessStateOf)),
  }
}

export const matchesTab = (candidate: Candidate, filter: QueueFilter) =>
  filter === "all" || candidate.properties.status === filter

const RANK_QUERY = /^#?0*(\d{1,4})$/
const WHITESPACE = /\s+/g

export const matchesQuery = (candidate: Candidate, rawQuery: string) => {
  const query = rawQuery.trim()
  if (!query) return true
  const props = candidate.properties
  const rankMatch = RANK_QUERY.exec(query)
  if (rankMatch && Number(rankMatch[1]) === props.rank) return true
  if (query.startsWith("#")) return false
  const lowered = query.toLowerCase()
  if (props.nearest_site?.name.toLowerCase().includes(lowered)) return true
  const compact = lowered.replace(WHITESPACE, "")
  const [lon, lat] = props.centroid
  const decimal = formatDecimalDegrees(lon, lat).replace(WHITESPACE, "")
  if (decimal.startsWith(compact)) return true
  if (lon.toFixed(4).startsWith(compact)) return true
  const mgrs = compactMgrs(lon, lat)
  return !!mgrs && mgrs.toLowerCase().startsWith(compact)
}

const byRank = (a: Candidate, b: Candidate) =>
  a.properties.rank - b.properties.rank

export const groupBySite = (candidates: Candidate[]): QueueEntry[] => {
  const bySite = new Map<string, Candidate[]>()
  for (const candidate of candidates) {
    const site = candidate.properties.nearest_site?.name
    if (site) bySite.set(site, [...(bySite.get(site) ?? []), candidate])
  }
  const emitted = new Set<string>()
  const entries: QueueEntry[] = []
  for (const candidate of [...candidates].sort(byRank)) {
    const site = candidate.properties.nearest_site?.name
    const members = site ? bySite.get(site) : undefined
    if (!site || !members || members.length < 2) {
      entries.push({ kind: "single", key: candidate.id, candidate })
      continue
    }
    if (emitted.has(site)) continue
    emitted.add(site)
    entries.push({
      kind: "group",
      key: `site:${site}`,
      site,
      members: [...members].sort(byRank),
    })
  }
  return entries
}

const time = (iso: string) => new Date(iso).getTime()

export const sortEntries = (entries: QueueEntry[], sort: QueueSort) => {
  const summaries = new Map(entries.map((e) => [e.key, summarize(e)]))
  const summaryOf = (entry: QueueEntry) => summaries.get(entry.key)!
  return [...entries].sort((a, b) => {
    const sa = summaryOf(a)
    const sb = summaryOf(b)
    const primary =
      sort === "newest"
        ? time(sb.lastObserved) - time(sa.lastObserved)
        : sb.score - sa.score
    return primary || sa.rank - sb.rank
  })
}

export type BuildQueueOptions = {
  filter: QueueFilter
  sort: QueueSort
  query: string
}

export const buildQueueEntries = (
  candidates: Candidate[],
  { filter, sort, query }: BuildQueueOptions
) =>
  sortEntries(
    groupBySite(
      candidates.filter(
        (candidate) =>
          matchesTab(candidate, filter) && matchesQuery(candidate, query)
      )
    ),
    sort
  )

export const leadOf = (entry: QueueEntry) =>
  entry.kind === "single" ? entry.candidate : entry.members[0]

export const entryContains = (entry: QueueEntry, key: string | null) =>
  key !== null &&
  (entry.kind === "single"
    ? entry.candidate.id === key
    : entry.members.some((member) => member.id === key))

export type QueueItem = {
  id: string
  candidateKey: string
  memberKeys: string[]
}

export const navigableItems = (
  entries: QueueEntry[],
  expanded: ReadonlySet<string>
): QueueItem[] =>
  entries.flatMap((entry): QueueItem[] => {
    if (entry.kind === "single")
      return [
        { id: entry.key, candidateKey: entry.key, memberKeys: [entry.key] },
      ]
    if (!expanded.has(entry.key))
      return [
        {
          id: entry.key,
          candidateKey: entry.members[0].id,
          memberKeys: entry.members.map((member) => member.id),
        },
      ]
    return entry.members.map((member) => ({
      id: member.id,
      candidateKey: member.id,
      memberKeys: [member.id],
    }))
  })

export const stepSelection = (
  items: QueueItem[],
  selectedKey: string | null,
  step: 1 | -1
): QueueItem | null => {
  if (items.length === 0) return null
  const index = items.findIndex(
    (item) => selectedKey !== null && item.memberKeys.includes(selectedKey)
  )
  if (index === -1) return step === 1 ? items[0] : items[items.length - 1]
  const next = Math.min(items.length - 1, Math.max(0, index + step))
  return items[next]
}
