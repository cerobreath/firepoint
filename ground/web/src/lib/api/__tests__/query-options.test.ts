import { http, HttpResponse, type JsonBodyType } from "msw"
import { beforeEach, describe, expect, it } from "vitest"

import {
  createAuditEntry,
  createCandidate,
  createDevice,
  createFeed,
  createStats,
  emptySurface,
} from "@/testing/data-generators"
import { server } from "@/testing/mocks/server"
import { createTestQueryClient } from "@/testing/test-utils"

import { getAuthConfigQueryOptions } from "../auth/get-auth-config"
import { getWhoamiQueryOptions } from "../auth/get-whoami"
import { getCandidateQueryOptions } from "../candidates/get-candidate"
import { getCandidatesQueryOptions } from "../candidates/get-candidates"
import { getDevicesQueryOptions } from "../devices/get-devices"
import { getFeedsQueryOptions } from "../feeds/get-feeds"
import { getReviewsQueryOptions } from "../reviews/get-reviews"
import { getReviewsHeadQueryOptions } from "../reviews/get-reviews-head"
import { getStatsQueryOptions } from "../stats/get-stats"
import { getSurfaceQueryOptions } from "../surface/get-surface"

let seen: URL[] = []

const respond = (path: string, body: JsonBodyType) =>
  server.use(
    http.get(`*${path}`, ({ request }) => {
      seen.push(new URL(request.url))
      return HttpResponse.json(body)
    })
  )

const lastUrl = () => seen[seen.length - 1]

beforeEach(() => {
  seen = []
})

const candidate = createCandidate({
  candidate_key: "11111111-1111-4111-8111-111111111111",
})

describe("query options hit the documented endpoints", () => {
  it("candidates: status, bbox and limit", async () => {
    respond("/api/v1/candidates", {
      type: "FeatureCollection",
      schema_version: "1.0",
      features: [candidate],
    })
    const data = await createTestQueryClient().fetchQuery(
      getCandidatesQueryOptions({
        status: "pending_review",
        bbox: [30.7, 50.2, 31.5, 50.7],
        limit: 20,
      })
    )
    expect(lastUrl().pathname).toBe("/api/v1/candidates")
    expect(Object.fromEntries(lastUrl().searchParams)).toEqual({
      status: "pending_review",
      bbox: "30.7,50.2,31.5,50.7",
      limit: "20",
    })
    expect(data.schema_version).toBe("1.0")
  })

  it("candidates without a status asks for every status", async () => {
    respond("/api/v1/candidates", { type: "FeatureCollection", features: [] })
    await createTestQueryClient().fetchQuery(getCandidatesQueryOptions())
    expect(lastUrl().searchParams.has("status")).toBe(false)
    expect(lastUrl().searchParams.get("limit")).toBe("500")
  })

  it("candidate detail keeps reviews, active, superseded_by and mc", async () => {
    respond(`/api/v1/candidates/${candidate.id}`, {
      ...candidate,
      properties: {
        ...candidate.properties,
        active: false,
        superseded_by: "22222222-2222-4222-8222-222222222222",
        reviews: [
          {
            from_status: "rejected",
            to_status: "pending_review",
            actor: "system",
            note: null,
            at: "2026-11-28T10:00:00+00:00",
          },
        ],
      },
    })
    const data = await createTestQueryClient().fetchQuery(
      getCandidateQueryOptions(candidate.id)
    )
    expect(lastUrl().pathname).toBe(`/api/v1/candidates/${candidate.id}`)
    expect(data.properties.active).toBe(false)
    expect(data.properties.superseded_by).toBe(
      "22222222-2222-4222-8222-222222222222"
    )
    expect(data.properties.reviews[0].actor).toBe("system")
    expect(data.properties.mc?.top_n_rate).toBeGreaterThan(0)
  })

  it("surface: min_p and bbox", async () => {
    respond("/api/v1/surface", emptySurface)
    await createTestQueryClient().fetchQuery(
      getSurfaceQueryOptions({ minP: 0.05, bbox: [1, 2, 3, 4] })
    )
    expect(Object.fromEntries(lastUrl().searchParams)).toEqual({
      min_p: "0.05",
      bbox: "1,2,3,4",
    })
  })

  it("feeds, devices, stats and audit head", async () => {
    respond("/api/v1/feeds", [createFeed()])
    respond("/api/v1/devices", [createDevice()])
    respond("/api/v1/stats", createStats())
    respond("/api/v1/reviews/head", { seq: 10, hash: "b".repeat(64) })
    const client = createTestQueryClient()
    const feeds = await client.fetchQuery(getFeedsQueryOptions())
    const devices = await client.fetchQuery(getDevicesQueryOptions())
    const stats = await client.fetchQuery(getStatsQueryOptions())
    const head = await client.fetchQuery(getReviewsHeadQueryOptions())
    expect(seen.map((u) => u.pathname)).toEqual([
      "/api/v1/feeds",
      "/api/v1/devices",
      "/api/v1/stats",
      "/api/v1/reviews/head",
    ])
    expect(feeds[0].state).toBe("ok")
    expect(devices[0].state).toBe("online")
    expect(stats.confirmed).toBe(1)
    expect(head.seq).toBe(10)
  })

  it("polls devices every 10 s and feeds every 60 s", () => {
    expect(getDevicesQueryOptions().refetchInterval).toBe(10_000)
    expect(getFeedsQueryOptions().refetchInterval).toBe(60_000)
  })

  it("whoami exposes can_review and roles; auth config is silent", async () => {
    respond("/api/v1/whoami", {
      name: "Viewer",
      email: null,
      roles: ["reader"],
      via: "entra",
      kind: "operator",
      can_review: false,
    })
    respond("/api/v1/auth/config", { entra: true })
    const client = createTestQueryClient()
    const who = await client.fetchQuery(getWhoamiQueryOptions(null))
    await client.fetchQuery(getAuthConfigQueryOptions())
    expect(who.can_review).toBe(false)
    expect(who.roles).toEqual(["reader"])
    expect(seen.map((u) => u.pathname)).toEqual([
      "/api/v1/whoami",
      "/api/v1/auth/config",
    ])
  })
})

describe("audit feed pages with keyset pagination", () => {
  it("sends filters and follows next_before", async () => {
    server.use(
      http.get("*/api/v1/reviews", ({ request }) => {
        const url = new URL(request.url)
        seen.push(url)
        const before = url.searchParams.get("before")
        return HttpResponse.json(
          before
            ? { items: [createAuditEntry({ seq: 1 })], next_before: null }
            : { items: [createAuditEntry({ seq: 2 })], next_before: 2 }
        )
      })
    )
    const client = createTestQueryClient()
    const options = getReviewsQueryOptions({
      actor: "system",
      candidate: candidate.id,
      toStatus: "pending_review",
      limit: 1,
    })
    await client.fetchInfiniteQuery(options)
    expect(Object.fromEntries(seen[0].searchParams)).toEqual({
      limit: "1",
      actor: "system",
      candidate: candidate.id,
      to_status: "pending_review",
    })
    const data = await client.fetchInfiniteQuery({ ...options, pages: 2 })
    expect(seen[seen.length - 1].searchParams.get("before")).toBe("2")
    expect(data.pages.flatMap((page) => page.items.map((i) => i.seq))).toEqual([
      2, 1,
    ])
  })
})
