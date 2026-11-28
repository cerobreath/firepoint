import type { ReviewStatus } from "@/types/api"
import { safeReturnTo } from "@/utils/return-to"

export type QueueFilter = ReviewStatus | "all"

export const statusOfFilter = (
  filter: QueueFilter
): ReviewStatus | undefined => (filter === "all" ? undefined : filter)

export const paths = {
  dashboard: {
    path: "/",
    getHref: (
      opts: { filter?: QueueFilter; candidate?: string | null } = {}
    ) => {
      const q = new URLSearchParams()
      if (opts.filter && opts.filter !== "pending_review")
        q.set("filter", opts.filter)
      if (opts.candidate) q.set("candidate", opts.candidate)
      const s = q.toString()
      return s ? `/?${s}` : "/"
    },
  },
  list: { path: "/list", getHref: () => "/list" },
  sensors: { path: "/sensors", getHref: () => "/sensors" },
  camera: {
    path: "/sensors/:deviceId/live",
    getHref: (deviceId: string) =>
      `/sensors/${encodeURIComponent(deviceId)}/live`,
  },
  audit: { path: "/audit", getHref: () => "/audit" },
  signIn: {
    path: "/sign-in",
    getHref: (returnTo?: string | null) => {
      const safe = safeReturnTo(returnTo)
      return safe && safe !== "/"
        ? `/sign-in?return_to=${encodeURIComponent(safe)}`
        : "/sign-in"
    },
  },
} as const
