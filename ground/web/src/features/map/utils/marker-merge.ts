import type { AccessState, ReviewStatus } from "@/types/api"
import { mostSevereAccess } from "@/utils/passability"

export const MERGE_RADIUS_PX = 24
export const DIM_SCORE_BELOW = 30

export type ProjectedMarker = {
  key: string
  rank: number
  score: number
  status: ReviewStatus
  x: number
  y: number
  access?: AccessState | null
}

export type MarkerCluster = {
  lead: ProjectedMarker
  members: ProjectedMarker[]
}

const leadOrder =
  (selectedKey: string | null) => (a: ProjectedMarker, b: ProjectedMarker) => {
    if (a.key === selectedKey) return -1
    if (b.key === selectedKey) return 1
    return a.rank - b.rank
  }

export function mergeMarkers(
  markers: ProjectedMarker[],
  selectedKey: string | null = null,
  radiusPx = MERGE_RADIUS_PX
): MarkerCluster[] {
  const clusters: MarkerCluster[] = []
  for (const marker of [...markers].sort(leadOrder(selectedKey))) {
    const host = clusters.find(
      ({ lead }) => Math.hypot(lead.x - marker.x, lead.y - marker.y) <= radiusPx
    )
    if (host) host.members.push(marker)
    else clusters.push({ lead: marker, members: [marker] })
  }
  return clusters
}

export const formatMarkerRank = (rank: number) =>
  `#${String(rank).padStart(2, "0")}`

export const clusterLabel = ({ lead, members }: MarkerCluster) =>
  members.length > 1
    ? `${formatMarkerRank(lead.rank)} +${members.length - 1}`
    : formatMarkerRank(lead.rank)

export const clusterAccess = ({ members }: MarkerCluster) =>
  mostSevereAccess(members.map((member) => member.access ?? null))

export const isClusterDimmed = ({ members }: MarkerCluster) =>
  members.every(
    (member) => member.score < DIM_SCORE_BELOW || member.status === "rejected"
  )
