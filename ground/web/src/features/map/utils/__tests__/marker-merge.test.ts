import { describe, expect, it } from "vitest"

import {
  clusterLabel,
  isClusterDimmed,
  mergeMarkers,
  type ProjectedMarker,
} from "../marker-merge"

const marker = (
  rank: number,
  x: number,
  y: number,
  score = 50,
  status: ProjectedMarker["status"] = "pending_review"
): ProjectedMarker => ({ key: `k${rank}`, rank, score, status, x, y })

describe("marker merge", () => {
  it("merges markers within 24 px into the best-ranked lead", () => {
    const clusters = mergeMarkers([
      marker(7, 103, 100, 15),
      marker(6, 100, 100, 17),
      marker(9, 110, 112, 13),
      marker(11, 95, 85, 11),
      marker(1, 400, 100, 100),
    ])
    expect(clusters).toHaveLength(2)
    const siteD = clusters.find((c) => c.lead.rank === 6)!
    expect(siteD.members.map((m) => m.rank)).toEqual([6, 7, 9, 11])
    expect(clusterLabel(siteD)).toBe("#06 +3")
    expect(clusterLabel(clusters.find((c) => c.lead.rank === 1)!)).toBe("#01")
  })

  it("keeps markers 25 px apart separate", () => {
    expect(mergeMarkers([marker(1, 0, 0), marker(2, 25, 0)])).toHaveLength(2)
  })

  it("makes the selected detection the lead of its cluster", () => {
    const [cluster] = mergeMarkers(
      [marker(6, 100, 100), marker(7, 104, 100)],
      "k7"
    )
    expect(cluster.lead.rank).toBe(7)
    expect(clusterLabel(cluster)).toBe("#07 +1")
  })

  it("dims clusters whose detections all score below 30", () => {
    const [low] = mergeMarkers([marker(6, 0, 0, 17), marker(7, 4, 0, 15)])
    const [mixed] = mergeMarkers([marker(4, 0, 0, 38), marker(7, 4, 0, 15)])
    expect(isClusterDimmed(low)).toBe(true)
    expect(isClusterDimmed(mixed)).toBe(false)
  })
})
