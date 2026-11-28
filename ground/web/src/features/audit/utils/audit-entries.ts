import type { ReviewsFilters } from "@/lib/api/reviews/keys"
import {
  type AuditEntry,
  isPassabilityEntry,
  type ReviewStatus,
} from "@/types/api"
import { ACCESS_STATE_NAME } from "@/utils/passability"

export const SYSTEM_ACTOR = "system"

export const STATUS_TEXT: Record<ReviewStatus, string> = {
  pending_review: "To review",
  confirmed: "Confirmed",
  rejected: "Rejected",
}

export type AuditAction = "confirm" | "reject" | "reopen" | "access" | "system"

export const AUDIT_ACTIONS: readonly AuditAction[] = [
  "confirm",
  "reject",
  "reopen",
  "access",
  "system",
]

export const ACTION_LABEL: Record<AuditAction, string> = {
  confirm: "Confirm",
  reject: "Reject",
  reopen: "Reopen",
  access: "Access",
  system: "System",
}

export const parseActions = (raw: string | null): AuditAction[] =>
  AUDIT_ACTIONS.filter((action) => raw?.split(",").includes(action))

const isSystem = (entry: AuditEntry) => entry.actor === SYSTEM_ACTOR

export function actionOf(entry: AuditEntry): AuditAction {
  if (isSystem(entry)) return "system"
  if (isPassabilityEntry(entry)) return "access"
  if (entry.to_status === "confirmed") return "confirm"
  if (entry.to_status === "rejected") return "reject"
  return "reopen"
}

export const matchesActions = (
  entry: AuditEntry,
  actions: readonly AuditAction[]
) => actions.length === 0 || actions.includes(actionOf(entry))

const SERVER_FILTER_OF_ACTION: Record<AuditAction, ReviewsFilters> = {
  confirm: { toStatus: "confirmed" },
  reject: { toStatus: "rejected" },
  reopen: { toStatus: "pending_review" },
  access: { eventType: "passability" },
  system: { actor: SYSTEM_ACTOR },
}

export const serverFiltersOf = (
  actions: readonly AuditAction[]
): ReviewsFilters =>
  actions.length === 1 ? SERVER_FILTER_OF_ACTION[actions[0]] : {}

export const operatorName = (actor: string) =>
  actor === SYSTEM_ACTOR ? "System" : actor

export const actionText = (entry: AuditEntry) =>
  isPassabilityEntry(entry)
    ? `Access: ${ACCESS_STATE_NAME[entry.from_status]} → ${ACCESS_STATE_NAME[entry.to_status]}`
    : `${STATUS_TEXT[entry.from_status]} → ${STATUS_TEXT[entry.to_status]}`

export type ParsedReason = { reason: string; note: string | null }

const SYSTEM_REOPEN_REASON = "New evidence after the rejection"
const REASON_SEPARATOR = ":"

export function parseReason(entry: AuditEntry): ParsedReason | null {
  const text = entry.note?.trim()
  if (!text) {
    const systemReopen =
      isSystem(entry) &&
      entry.from_status === "rejected" &&
      entry.to_status === "pending_review"
    return systemReopen ? { reason: SYSTEM_REOPEN_REASON, note: null } : null
  }
  const split = text.indexOf(REASON_SEPARATOR)
  if (split <= 0) return { reason: text, note: null }
  const note = text.slice(split + 1).trim()
  return { reason: text.slice(0, split).trim(), note: note || null }
}

export const formatDetection = (rank: number | null) =>
  rank === null ? null : `#${String(rank).padStart(2, "0")}`

const DETECTION_QUERY = /^#0*(\d+)$/

export const rankInQuery = (query: string) => {
  const match = DETECTION_QUERY.exec(query.trim())
  return match ? Number(match[1]) : null
}

export function matchesSearch(
  entry: AuditEntry,
  query: string,
  detection: string | null
) {
  const needle = query.trim().toLowerCase()
  if (!needle) return true
  const queriedRank = rankInQuery(needle)
  if (queriedRank !== null) return detection === formatDetection(queriedRank)
  const reason = parseReason(entry)
  const haystack = [
    operatorName(entry.actor),
    detection,
    reason?.reason,
    reason?.note,
    actionText(entry),
  ]
  return haystack.some((value) => value?.toLowerCase().includes(needle))
}

export const dedupeBySeq = (entries: readonly AuditEntry[]) => {
  const seen = new Set<number>()
  return entries.filter((entry) => {
    if (seen.has(entry.seq)) return false
    seen.add(entry.seq)
    return true
  })
}
