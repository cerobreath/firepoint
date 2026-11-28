import type { ReviewStatus } from "@/types/api"

export type BBox = readonly [number, number, number, number]

export type CandidatesParams = {
  status?: ReviewStatus
  bbox?: BBox
  limit?: number
}

export const candidateKeys = {
  all: ["candidates"] as const,
  lists: () => [...candidateKeys.all, "list"] as const,
  list: (params: CandidatesParams = {}) =>
    [...candidateKeys.lists(), params] as const,
  details: () => [...candidateKeys.all, "detail"] as const,
  detail: (key: string) => [...candidateKeys.details(), key] as const,
}
