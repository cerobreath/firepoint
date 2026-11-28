import type { QueryKey } from "@tanstack/react-query"

import type { StreamEvent, StreamPayloads } from "@/types/stream"

import { candidateKeys } from "./api/candidates/keys"
import { deviceKeys } from "./api/devices/keys"
import { feedKeys } from "./api/feeds/keys"
import { reviewKeys } from "./api/reviews/keys"
import { statsKeys } from "./api/stats/keys"
import { surfaceKeys } from "./api/surface/keys"

export const INVALIDATION_DEBOUNCE_MS = 300

const candidateChanged = (key: string | undefined): QueryKey[] => [
  candidateKeys.lists(),
  key ? candidateKeys.detail(key) : candidateKeys.details(),
  statsKeys.all,
]

type InvalidationMap = {
  [E in StreamEvent]: (payload: Partial<StreamPayloads[E]>) => QueryKey[]
}

const INVALIDATIONS: InvalidationMap = {
  "candidate.updated": (p) => [
    ...candidateChanged(p.candidate_key),
    reviewKeys.all,
  ],
  "candidate.reviewed": (p) => [
    ...candidateChanged(p.candidate_key),
    reviewKeys.all,
  ],
  "candidate.passability": (p) => [
    ...candidateChanged(p.candidate_key),
    reviewKeys.all,
  ],
  "surface.updated": () => [surfaceKeys.all],
  "mc.updated": () => [candidateKeys.all],
  "evidence.ingested": () => [
    candidateKeys.all,
    feedKeys.all,
    statsKeys.all,
    deviceKeys.all,
  ],
}

export const invalidationsFor = <E extends StreamEvent>(
  event: E,
  payload: Partial<StreamPayloads[E]>
): QueryKey[] => INVALIDATIONS[event](payload)
