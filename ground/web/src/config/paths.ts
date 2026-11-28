import type { ReviewStatus } from "@/types/api"

export type QueueFilter = ReviewStatus | "all"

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
} as const
