import { beforeEach, describe, expect, it } from "vitest"

import { getCandidate } from "@/lib/api/candidates/get-candidate"
import { getCandidates } from "@/lib/api/candidates/get-candidates"
import { reviewCandidate } from "@/lib/api/candidates/review-candidate"
import { getDevices } from "@/lib/api/devices/get-devices"
import { getFeeds } from "@/lib/api/feeds/get-feeds"
import { getReviews } from "@/lib/api/reviews/get-reviews"
import { getReviewsHead } from "@/lib/api/reviews/get-reviews-head"
import { getStats } from "@/lib/api/stats/get-stats"
import { getSurface } from "@/lib/api/surface/get-surface"
import { ApiError } from "@/lib/api-client"
import { setOperatorToken } from "@/lib/auth"

import { db, entraViewer, resetDb } from "../handlers"
import { MERGED_CANDIDATE_KEY } from "../kyiv-fixtures"

beforeEach(() => {
  resetDb()
  setOperatorToken(db.operatorToken)
})

const firstPending = async () => {
  const { features } = await getCandidates({ status: "pending_review" })
  return getCandidate(features[0].id)
}

describe("mock ground station: Kyiv dataset", () => {
  it("serves 11 active candidates in rank order, all valid against the schemas", async () => {
    const { features } = await getCandidates()
    expect(features).toHaveLength(11)
    expect(features.map((f) => f.properties.rank)).toEqual([
      1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11,
    ])
    expect(features[0].properties.nearest_site?.name).toBe(
      "Energy site A (synthetic)"
    )
  })

  it("filters by bbox and limit", async () => {
    const all = await getCandidates()
    const [lon, lat] = all.features[0].properties.centroid
    const near = await getCandidates({
      bbox: [lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01],
    })
    expect(near.features.map((f) => f.properties.rank)).toEqual([1])
    expect((await getCandidates({ limit: 3 })).features).toHaveLength(3)
  })

  it("keeps a merged candidate readable but out of the queue", async () => {
    const merged = await getCandidate(MERGED_CANDIDATE_KEY)
    expect(merged.properties.active).toBe(false)
    const survivor = await getCandidate(merged.properties.superseded_by ?? "")
    expect(survivor.properties.rank).toBe(4)
  })

  it("carries a system reopen in the candidate history", async () => {
    const { features } = await getCandidates()
    const sixth = await getCandidate(features[5].id)
    expect(sixth.properties.reviews.map((r) => r.actor)).toEqual([
      "Olena Kovalenko",
      "system",
    ])
    expect(sixth.properties.reviews[1]).toMatchObject({
      from_status: "rejected",
      to_status: "pending_review",
    })
  })

  it("serves feeds S1 10 h ok, S2 12 h ok, S3 3 d overdue", async () => {
    const feeds = await getFeeds()
    expect(feeds.map((f) => [f.sensor, f.state])).toEqual([
      ["sentinel-1", "ok"],
      ["sentinel-2", "ok"],
      ["sentinel-3", "overdue"],
    ])
  })

  it("serves one heartbeat-online edge node with diagnostics", async () => {
    const [node] = await getDevices()
    expect(node).toMatchObject({
      device_id: "fp-edge-01",
      label: "Bench rig, Chernihiv",
      state: "online",
    })
    expect(node.status?.link).toBe("up")
  })

  it("serves the probability surface with H3 polygons above min_p", async () => {
    const surface = await getSurface({ minP: 0.5 })
    expect(surface.features.length).toBeGreaterThan(0)
    expect(surface.features.every((f) => f.properties.p >= 0.5)).toBe(true)
    expect(surface.features[0].geometry.type).toBe("Polygon")
    expect(surface.meta.res).toBe(10)
  })

  it("serves ten audit entries newest first with keyset pages", async () => {
    const first = await getReviews({ limit: 6 })
    expect(first.items).toHaveLength(6)
    expect(first.items[0].seq).toBe(10)
    expect(first.next_before).toBe(5)
    const second = await getReviews({ limit: 6 }, first.next_before ?? 0)
    expect(second.items.map((i) => i.seq)).toEqual([4, 3, 2, 1])
    expect(second.next_before).toBeNull()
    expect((await getReviews({ actor: "system" })).items).toHaveLength(3)
    expect(await getReviewsHead()).toMatchObject({ seq: 10 })
  })
})

describe("mock ground station: stateful review", () => {
  it("changes status, bumps the revision, appends history and the audit log", async () => {
    const candidate = await firstPending()
    const { revision } = candidate.properties
    const result = await reviewCandidate({
      candidateKey: candidate.id,
      data: {
        status: "rejected",
        note: "Known activity: range day",
        expected_revision: revision,
      },
    })
    expect(result).toMatchObject({
      status: "rejected",
      revision: revision + 1,
    })
    const after = await getCandidate(candidate.id)
    expect(after.properties.status).toBe("rejected")
    expect(after.properties.reviews.at(-1)).toMatchObject({
      from_status: "pending_review",
      to_status: "rejected",
      actor: "operator",
      note: "Known activity: range day",
    })
    expect(await getStats()).toMatchObject({ rejected: 1, pending: 10 })
    expect((await getReviews()).items[0]).toMatchObject({
      seq: 11,
      candidate_key: candidate.id,
      to_status: "rejected",
    })
  })

  it("answers 409 on a stale revision and on a merged candidate", async () => {
    const candidate = await firstPending()
    const stale = reviewCandidate({
      candidateKey: candidate.id,
      data: {
        status: "confirmed",
        note: null,
        expected_revision: candidate.properties.revision + 5,
      },
    })
    await expect(stale).rejects.toBeInstanceOf(ApiError)
    await expect(stale).rejects.toMatchObject({ status: 409 })
    await expect(
      reviewCandidate({
        candidateKey: MERGED_CANDIDATE_KEY,
        data: { status: "confirmed", note: null, expected_revision: 2 },
      })
    ).rejects.toMatchObject({ status: 409 })
  })

  it("refuses a reader without the writer role", async () => {
    setOperatorToken(null)
    db.session = entraViewer
    const candidate = await firstPending()
    await expect(
      reviewCandidate({
        candidateKey: candidate.id,
        data: {
          status: "confirmed",
          note: null,
          expected_revision: candidate.properties.revision,
        },
      })
    ).rejects.toMatchObject({ status: 403 })
  })
})
