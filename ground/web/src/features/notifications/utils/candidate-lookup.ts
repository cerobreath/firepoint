import type { QueryClient } from "@tanstack/react-query"

import { candidateKeys } from "@/lib/api/candidates/keys"
import type {
  Candidate,
  CandidateCollection,
  CandidateDetail,
} from "@/types/api"

type CachedCandidates = CandidateCollection | CandidateDetail

const candidatesIn = (data: CachedCandidates | undefined): Candidate[] => {
  if (!data) return []
  return "features" in data ? data.features : [data]
}

export const candidateWithEvidence = (
  queryClient: QueryClient,
  evidenceId: string
) =>
  queryClient
    .getQueriesData<CachedCandidates>({ queryKey: candidateKeys.all })
    .flatMap(([, data]) => candidatesIn(data))
    .find((candidate) =>
      candidate.properties.evidence.some(
        (evidence) => evidence.evidence_id === evidenceId
      )
    )
