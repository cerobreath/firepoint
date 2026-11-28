import type { CandidateDetailProperties } from "@/types/api"

import { formatPosition } from "./coordinates"

export const formatRank = (rank: number) => `#${String(rank).padStart(2, "0")}`

export const candidateTitle = (
  candidate: Pick<CandidateDetailProperties, "nearest_site" | "centroid">
) => candidate.nearest_site?.name ?? formatPosition(candidate.centroid, "DD")
