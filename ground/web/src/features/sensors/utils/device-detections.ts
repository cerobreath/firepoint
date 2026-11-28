import type { Candidate, Evidence, ReviewStatus } from "@/types/api"
import { isGround } from "@/utils/ground-evidence"

export const RECENT_DETECTIONS_LIMIT = 8

export type DeviceDetection = {
  evidence: Evidence
  candidateKey: string
  rank: number
  status: ReviewStatus
  siteName: string | null
}

export function recentDeviceDetections(
  candidates: readonly Candidate[],
  deviceId: string,
  limit = RECENT_DETECTIONS_LIMIT
): DeviceDetection[] {
  const seen = new Set<string>()
  const detections: DeviceDetection[] = []
  for (const candidate of candidates)
    for (const evidence of candidate.properties.evidence) {
      if (!isGround(evidence) || evidence.device_id !== deviceId) continue
      if (seen.has(evidence.evidence_id)) continue
      seen.add(evidence.evidence_id)
      detections.push({
        evidence,
        candidateKey: candidate.properties.candidate_key,
        rank: candidate.properties.rank,
        status: candidate.properties.status,
        siteName: candidate.properties.nearest_site?.name ?? null,
      })
    }
  return detections
    .sort((a, b) =>
      b.evidence.observed_at.localeCompare(a.evidence.observed_at)
    )
    .slice(0, limit)
}

export const formatRank = (rank: number) => `#${String(rank).padStart(2, "0")}`

export const formatClockUtc = (iso: string) =>
  `${new Date(iso).toISOString().slice(11, 19)} UTC`
