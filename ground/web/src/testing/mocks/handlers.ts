import { http, HttpResponse } from "msw"

import type { Candidate, ReviewStatus } from "@/types/api"

import {
  createCandidate,
  createDevice,
  createStats,
  emptySurface,
} from "../data-generators"

export const db = {
  operatorToken: "test-operator-token-0001",
  candidates: [] as Candidate[],
}

export const resetDb = () => {
  db.candidates = [
    createCandidate({
      rank: 1,
      candidate_key: "11111111-1111-4111-8111-111111111111",
    }),
    createCandidate({
      rank: 2,
      score: 62.9,
      confidence: 0.94,
      sensors: ["sentinel-2", "sentinel-3"],
      candidate_key: "22222222-2222-4222-8222-222222222222",
      mc: {
        draws: 200,
        survival: 1,
        top_n: 10,
        top_n_rate: 0.05,
        rank_p50: 24,
      },
    }),
  ]
}
resetDb()

const isOperator = (request: Request) =>
  request.headers.get("authorization") === `Bearer ${db.operatorToken}`

export const handlers = [
  http.get("*/api/v1/candidates", ({ request }) => {
    const status = new URL(request.url).searchParams.get("status")
    const features = db.candidates.filter(
      (c) => !status || c.properties.status === status
    )
    return HttpResponse.json({ type: "FeatureCollection", features })
  }),
  http.get("*/api/v1/candidates/:key", ({ params }) => {
    const c = db.candidates.find((x) => x.id === params.key)
    return c
      ? HttpResponse.json(c)
      : HttpResponse.json({ detail: "candidate not found" }, { status: 404 })
  }),
  http.post("*/api/v1/candidates/:key/review", async ({ params, request }) => {
    if (!isOperator(request))
      return HttpResponse.json(
        { detail: "operator token required" },
        { status: 401 }
      )
    const body = (await request.json()) as {
      status: ReviewStatus
      expected_revision: number
    }
    const c = db.candidates.find((x) => x.id === params.key)
    if (!c) return HttpResponse.json({ detail: "not found" }, { status: 404 })
    if (c.properties.revision !== body.expected_revision)
      return HttpResponse.json({ detail: "revision changed" }, { status: 409 })
    c.properties = {
      ...c.properties,
      status: body.status,
      revision: c.properties.revision + 1,
    }
    return HttpResponse.json({
      candidate_key: c.id,
      status: body.status,
      revision: c.properties.revision,
      status_changed_at: new Date().toISOString(),
    })
  }),
  http.get("*/api/v1/surface", () => HttpResponse.json(emptySurface)),
  http.get("*/api/v1/devices", () => HttpResponse.json([createDevice()])),
  http.get("*/api/v1/stats", () => HttpResponse.json(createStats())),
  http.get("*/api/v1/whoami", ({ request }) =>
    HttpResponse.json(
      isOperator(request)
        ? { kind: "operator", name: "operator", can_review: true }
        : { kind: "anonymous", name: "public", can_review: false }
    )
  ),
]
