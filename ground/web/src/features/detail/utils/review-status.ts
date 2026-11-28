import type {
  CandidateDetailProperties,
  ReviewEntry,
  ReviewStatus,
} from "@/types/api"

import { DAY_MS, formatDay, formatUtcClock } from "./timeline"

export const STATUS_TEXT: Record<ReviewStatus, string> = {
  pending_review: "To review",
  confirmed: "Confirmed",
  rejected: "Rejected",
}

export const REJECT_REASONS = [
  "Not a strike",
  "Known activity",
  "Duplicate",
  "Insufficient evidence",
] as const
export type RejectReason = (typeof REJECT_REASONS)[number]

export const SYSTEM_ACTOR = "system"

export const actorName = (actor: string) =>
  actor === SYSTEM_ACTOR ? "System" : actor

export const composeRejectNote = (reason: RejectReason, note: string) => {
  const detail = note.trim()
  return detail ? `${reason}: ${detail}` : reason
}

export type ParsedNote = { reason: string; detail: string | null }

export function parseRejectNote(note: string | null): ParsedNote | null {
  if (!note?.trim()) return null
  const separator = note.indexOf(":")
  if (separator < 0) return { reason: note.trim(), detail: null }
  const reason = note.slice(0, separator).trim()
  const detail = note.slice(separator + 1).trim()
  return reason
    ? { reason, detail: detail || null }
    : { reason: detail, detail: null }
}

export const latestReview = (reviews: ReviewEntry[]) =>
  [...reviews].sort((a, b) => a.at.localeCompare(b.at)).at(-1) ?? null

export const reviewsNewestFirst = (reviews: ReviewEntry[]) =>
  [...reviews].sort((a, b) => b.at.localeCompare(a.at))

export const latestReviewTo = (reviews: ReviewEntry[], status: ReviewStatus) =>
  reviewsNewestFirst(reviews).find((r) => r.to_status === status) ?? null

export function isReopenedBySystem(
  props: Pick<CandidateDetailProperties, "status" | "reviews">
) {
  if (props.status !== "pending_review") return false
  const last = latestReview(props.reviews)
  return last?.actor === SYSTEM_ACTOR && last.from_status === "rejected"
}

const sameUtcDay = (a: number, b: number) =>
  Math.floor(a / DAY_MS) === Math.floor(b / DAY_MS)

export function formatReviewTime(iso: string, now: number) {
  const at = Date.parse(iso)
  const clock = `${formatUtcClock(iso)} UTC`
  return sameUtcDay(at, now) ? clock : `${formatDay(at)} ${clock}`
}
