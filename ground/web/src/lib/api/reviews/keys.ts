import type { ReviewStatus } from "@/types/api"

export type AuditEventType = "review" | "passability"

export type ReviewsFilters = {
  actor?: string
  candidate?: string
  toStatus?: ReviewStatus
  eventType?: AuditEventType
  limit?: number
}

export const reviewKeys = {
  all: ["reviews"] as const,
  lists: () => [...reviewKeys.all, "list"] as const,
  list: (filters: ReviewsFilters = {}) =>
    [...reviewKeys.lists(), filters] as const,
  head: () => [...reviewKeys.all, "head"] as const,
  verification: () => [...reviewKeys.all, "verification"] as const,
}
