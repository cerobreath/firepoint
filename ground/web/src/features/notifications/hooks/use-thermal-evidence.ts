import { useCropRefresh } from "@/hooks/use-crop-refresh"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import type { CandidateCollection, Evidence } from "@/types/api"

const evidenceById = (
  data: CandidateCollection | undefined,
  evidenceId: string
): Evidence | null =>
  data?.features
    .flatMap((candidate) => candidate.properties.evidence)
    .find((evidence) => evidence.evidence_id === evidenceId) ?? null

export function useThermalEvidence(evidenceId: string) {
  const candidates = useCandidates()
  const onCropExpired = useCropRefresh(candidates.refetch)
  const evidence = evidenceById(candidates.data, evidenceId)
  return {
    evidence,
    loading: evidence === null && candidates.isFetching,
    onCropExpired,
  }
}
