import { http, HttpResponse } from "msw"

import type { Candidate, ReviewStatus, Whoami } from "@/types/api"

import {
  createCandidate,
  createDevice,
  createStats,
  emptySurface,
} from "../data-generators"

export const entraOperator: Whoami = {
  name: "Olena Kovalenko",
  email: "operator@example.org",
  roles: ["reader", "writer"],
  via: "entra",
  kind: "operator",
  can_review: true,
}

export const tokenOperator: Whoami = {
  name: "operator",
  email: null,
  roles: ["reader", "writer"],
  via: "token",
  kind: "operator",
  can_review: true,
}

export const LOGOUT_URL = "https://login.example.org/logout"

export const db = {
  operatorToken: "test-operator-token-0001",
  candidates: [] as Candidate[],
  session: null as Whoami | null,
  entra: true,
  requests: [] as Request[],
}

export const resetDb = () => {
  db.session = null
  db.entra = true
  db.requests = []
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

const principalOf = (request: Request): Whoami | null => {
  const auth = request.headers.get("authorization")
  if (auth) return auth === `Bearer ${db.operatorToken}` ? tokenOperator : null
  return db.session
}

const unauthorized = () =>
  HttpResponse.json({ detail: "not signed in" }, { status: 401 })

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
    db.requests.push(request.clone())
    if (!principalOf(request)?.roles.includes("writer")) return unauthorized()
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
  http.get("*/api/v1/whoami", ({ request }) => {
    const principal = principalOf(request)
    return principal ? HttpResponse.json(principal) : unauthorized()
  }),
  http.get("*/api/v1/auth/config", () =>
    HttpResponse.json({ entra: db.entra })
  ),
  http.post("*/api/v1/auth/logout", ({ request }) => {
    db.requests.push(request.clone())
    db.session = null
    return HttpResponse.json({ logout_url: LOGOUT_URL })
  }),
]
