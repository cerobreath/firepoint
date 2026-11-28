import { http, HttpResponse } from "msw"

import type {
  AuditEntry,
  Candidate,
  CandidateDetail,
  Device,
  Feed,
  Passability,
  Readiness,
  ReviewStatus,
  SiteCollection,
  StreamStatus,
  Surface,
  Whoami,
} from "@/types/api"

import {
  auditHashOf,
  kyivDevices,
  kyivFeeds,
  kyivSeed,
  kyivSurface,
} from "./kyiv-fixtures"

export const entraOperator: Whoami = {
  name: "Olena Kovalenko",
  email: "operator@example.org",
  roles: ["reader", "writer"],
  via: "entra",
  kind: "operator",
  can_review: true,
}

export const entraViewer: Whoami = {
  name: "Mariia Chornonoh",
  email: "viewer@example.org",
  roles: ["reader"],
  via: "entra",
  kind: "operator",
  can_review: false,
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

export const READY: Readiness = {
  ok: true,
  checks: { postgres: "ok", s3: "ok", nats: "ok" },
}

const GENESIS_HASH = "0".repeat(64)
const INGEST_REJECTS = 3

export const db = {
  operatorToken: "test-operator-token-0001",
  candidates: [] as CandidateDetail[],
  audit: [] as AuditEntry[],
  surface: kyivSurface(),
  feeds: [] as Feed[],
  devices: [] as Device[],
  sites: { type: "FeatureCollection", features: [] } as SiteCollection,
  streams: {} as Record<string, StreamStatus>,
  readiness: READY,
  session: null as Whoami | null,
  entra: true,
  auditBrokenAtSeq: null as number | null,
  requests: [] as Request[],
}

export type DbSeed = {
  candidates?: CandidateDetail[]
  audit?: AuditEntry[]
  surface?: Surface
  feeds?: Feed[]
  devices?: Device[]
  sites?: SiteCollection
  streams?: Record<string, StreamStatus>
  readiness?: Readiness
}

export const resetDb = (seed: DbSeed = {}) => {
  const kyiv = kyivSeed()
  db.session = null
  db.entra = true
  db.auditBrokenAtSeq = null
  db.requests = []
  db.candidates = seed.candidates ?? kyiv.candidates
  db.audit = seed.audit ?? (seed.candidates ? [] : kyiv.audit)
  db.surface = seed.surface ?? kyivSurface()
  db.feeds = seed.feeds ?? kyivFeeds()
  db.devices = seed.devices ?? kyivDevices()
  db.sites = seed.sites ?? { type: "FeatureCollection", features: [] }
  db.streams = seed.streams ?? {}
  db.readiness = seed.readiness ?? READY
}
resetDb()

const principalOf = (request: Request): Whoami | null => {
  const auth = request.headers.get("authorization")
  if (auth) return auth === `Bearer ${db.operatorToken}` ? tokenOperator : null
  return db.session
}

const unauthorized = () =>
  HttpResponse.json({ detail: "not signed in" }, { status: 401 })

const forbidden = () =>
  HttpResponse.json({ detail: "operator role required" }, { status: 403 })

const notFound = () =>
  HttpResponse.json({ detail: "candidate not found" }, { status: 404 })

const conflict = (detail: string) =>
  HttpResponse.json({ detail }, { status: 409 })

const parseBbox = (raw: string | null) => {
  if (!raw) return null
  const parts = raw.split(",").map(Number)
  return parts.length === 4 && parts.every(Number.isFinite) ? parts : null
}

const inBbox = ([lon, lat]: number[], bbox: number[] | null) =>
  !bbox ||
  (lon >= bbox[0] && lat >= bbox[1] && lon <= bbox[2] && lat <= bbox[3])

const asListItem = (candidate: CandidateDetail): Candidate => ({
  ...candidate,
  properties: {
    ...candidate.properties,
    reviews: undefined,
    active: undefined,
    superseded_by: undefined,
  },
})

const activeCandidates = () => db.candidates.filter((c) => c.properties.active)

const countBy = (status: ReviewStatus) =>
  activeCandidates().filter((c) => c.properties.status === status).length

const lastIngest = () =>
  db.candidates
    .flatMap((c) => c.properties.evidence.map((e) => e.observed_at))
    .sort()
    .at(-1) ?? null

export const NO_FRAMES_YET: StreamStatus = {
  watchers: 0,
  requested_fps: 0,
  last_frame_at: null,
  last_frame_seq: null,
  frames_per_s_recent: 0,
}

export const JPEG_BYTES = new Uint8Array([
  0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 0x4a, 0x46, 0x49, 0x46, 0x00, 0xff, 0xd9,
])

const MJPEG_BOUNDARY = "frame"

const streamOf = (deviceId: string) => db.streams[deviceId] ?? NO_FRAMES_YET

const deviceNotFound = () =>
  HttpResponse.json({ detail: "device not found" }, { status: 404 })

const knownDevice = (deviceId: string) =>
  db.devices.some((device) => device.device_id === deviceId)

const mjpegBody = () => {
  const head = new TextEncoder().encode(
    `--${MJPEG_BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: ${JPEG_BYTES.length}\r\n\r\n`
  )
  const body = new Uint8Array(head.length + JPEG_BYTES.length)
  body.set(head)
  body.set(JPEG_BYTES, head.length)
  return body
}

export const findCandidate = (key: string) =>
  db.candidates.find((c) => c.id === key)

export const handlers = [
  http.get("*/api/v1/candidates", ({ request }) => {
    const url = new URL(request.url)
    const status = url.searchParams.get("status")
    const bbox = parseBbox(url.searchParams.get("bbox"))
    const limit = Number(url.searchParams.get("limit") ?? 200)
    const features = activeCandidates()
      .filter((c) => !status || c.properties.status === status)
      .filter((c) => inBbox(c.properties.centroid, bbox))
      .sort((a, b) => a.properties.rank - b.properties.rank)
      .slice(0, limit)
      .map(asListItem)
    return HttpResponse.json({
      type: "FeatureCollection",
      schema_version: "1.0",
      features,
    })
  }),

  http.get("*/api/v1/candidates/:key", ({ params }) => {
    const candidate = findCandidate(String(params.key))
    return candidate ? HttpResponse.json(candidate) : notFound()
  }),

  http.post("*/api/v1/candidates/:key/review", async ({ params, request }) => {
    db.requests.push(request.clone())
    const principal = principalOf(request)
    if (!principal) return unauthorized()
    if (!principal.can_review) return forbidden()
    const body = (await request.json()) as {
      status: ReviewStatus
      note: string | null
      expected_revision: number
    }
    const candidate = findCandidate(String(params.key))
    if (!candidate) return notFound()
    const props = candidate.properties
    if (!props.active)
      return conflict("candidate was merged or retired; reload the queue")
    if (props.revision !== body.expected_revision)
      return conflict(
        `revision is ${props.revision}, expected ${body.expected_revision}: someone changed it`
      )
    const at = new Date().toISOString()
    const fromStatus = props.status
    props.reviews = [
      ...props.reviews,
      {
        from_status: fromStatus,
        to_status: body.status,
        actor: principal.name,
        note: body.note ?? null,
        at,
      },
    ]
    props.status = body.status
    props.status_changed_at = at
    props.revision += 1
    const seq = (db.audit.at(-1)?.seq ?? 0) + 1
    db.audit.push({
      seq,
      at,
      actor: principal.name,
      from_status: fromStatus,
      to_status: body.status,
      candidate_key: candidate.id,
      candidate_rank: props.rank,
      note: body.note ?? null,
      hash: auditHashOf(seq),
    })
    return HttpResponse.json({
      candidate_key: candidate.id,
      status: props.status,
      revision: props.revision,
      status_changed_at: at,
    })
  }),

  http.post(
    "*/api/v1/candidates/:key/passability",
    async ({ params, request }) => {
      db.requests.push(request.clone())
      const principal = principalOf(request)
      if (!principal) return unauthorized()
      if (!principal.can_review) return forbidden()
      const body = (await request.json()) as {
        passability: Passability | null
        note: string | null
        expected_revision: number
      }
      const candidate = findCandidate(String(params.key))
      if (!candidate) return notFound()
      const props = candidate.properties
      if (!props.active)
        return conflict("candidate was merged or retired; reload the queue")
      if (props.revision !== body.expected_revision)
        return conflict(
          `revision is ${props.revision}, expected ${body.expected_revision}: someone changed it`
        )
      if (!props.evidence.some((e) => e.kind === "access_obstruction"))
        return HttpResponse.json(
          { detail: "passability applies only to access obstructions" },
          { status: 422 }
        )
      const at = new Date().toISOString()
      const from = props.passability ?? "unassessed"
      const to = body.passability ?? "unassessed"
      props.passability_history = [
        ...(props.passability_history ?? []),
        {
          from_status: from,
          to_status: to,
          actor: principal.name,
          note: body.note ?? null,
          at,
        },
      ]
      props.passability = body.passability
      props.passability_changed_at = at
      props.revision += 1
      const seq = (db.audit.at(-1)?.seq ?? 0) + 1
      db.audit.push({
        seq,
        at,
        actor: principal.name,
        event_type: "passability",
        from_status: from,
        to_status: to,
        candidate_key: candidate.id,
        candidate_rank: props.rank,
        note: body.note ?? null,
        hash: auditHashOf(seq),
      })
      return HttpResponse.json({
        candidate_key: candidate.id,
        passability: props.passability,
        revision: props.revision,
        passability_changed_at: at,
      })
    }
  ),

  http.get("*/api/v1/sites", () => HttpResponse.json(db.sites)),

  http.get("*/api/v1/surface", ({ request }) => {
    const url = new URL(request.url)
    const minP = Number(url.searchParams.get("min_p") ?? 0.01)
    const bbox = parseBbox(url.searchParams.get("bbox"))
    const limit = Number(url.searchParams.get("limit") ?? 20000)
    const features = db.surface.features
      .filter((f) => f.properties.p >= minP)
      .filter((f) => {
        if (!bbox) return true
        const ring = (f.geometry as { coordinates?: number[][][] })
          .coordinates?.[0]
        return !!ring?.some((point) => inBbox(point, bbox))
      })
      .slice(0, limit)
    return HttpResponse.json({ ...db.surface, features })
  }),

  http.get("*/api/v1/devices", () => HttpResponse.json(db.devices)),

  http.get("*/api/v1/devices/:id/stream-status", ({ params }) => {
    const deviceId = String(params.id)
    return knownDevice(deviceId)
      ? HttpResponse.json(streamOf(deviceId))
      : deviceNotFound()
  }),

  http.get("*/api/v1/devices/:id/frame", ({ params, request }) => {
    db.requests.push(request.clone())
    const stream = streamOf(String(params.id))
    if (stream.last_frame_at === null || stream.last_frame_seq === null)
      return HttpResponse.json({ detail: "no frame yet" }, { status: 404 })
    return new HttpResponse(JPEG_BYTES, {
      headers: {
        "Content-Type": "image/jpeg",
        "X-Captured-At": stream.last_frame_at,
        "X-Frame-Seq": String(stream.last_frame_seq),
      },
    })
  }),

  http.get("*/api/v1/devices/:id/live.mjpg", ({ params }) =>
    knownDevice(String(params.id))
      ? new HttpResponse(mjpegBody(), {
          headers: {
            "Content-Type": `multipart/x-mixed-replace; boundary=${MJPEG_BOUNDARY}`,
          },
        })
      : deviceNotFound()
  ),

  http.get("*/readyz", () =>
    HttpResponse.json(db.readiness, { status: db.readiness.ok ? 200 : 503 })
  ),

  http.get("*/api/v1/feeds", () => HttpResponse.json(db.feeds)),

  http.get("*/api/v1/stats", () =>
    HttpResponse.json({
      evidence: db.candidates.reduce(
        (sum, c) => sum + c.properties.evidence.length,
        0
      ),
      candidates: activeCandidates().length,
      pending: countBy("pending_review"),
      confirmed: countBy("confirmed"),
      rejected: countBy("rejected"),
      rejects: INGEST_REJECTS,
      outbox: 0,
      last_ingest: lastIngest(),
    })
  ),

  http.get("*/api/v1/reviews/head", () => {
    const last = db.audit.at(-1)
    return HttpResponse.json(
      last ? { seq: last.seq, hash: last.hash } : { seq: 0, hash: GENESIS_HASH }
    )
  }),

  http.get("*/api/v1/reviews/verify", ({ request }) => {
    const principal = principalOf(request)
    if (!principal) return unauthorized()
    if (!principal.can_review) return forbidden()
    const brokenAt = db.auditBrokenAtSeq
    return HttpResponse.json({
      ok: brokenAt === null,
      checked: brokenAt === null ? db.audit.length : brokenAt - 1,
      first_bad_seq: brokenAt,
      anchored: false,
    })
  }),

  http.get("*/api/v1/reviews", ({ request }) => {
    const url = new URL(request.url)
    const before = Number(url.searchParams.get("before") ?? Infinity)
    const limit = Number(url.searchParams.get("limit") ?? 100)
    const actor = url.searchParams.get("actor")
    const candidate = url.searchParams.get("candidate")
    const toStatus = url.searchParams.get("to_status")
    const eventType = url.searchParams.get("event_type")
    const matching = [...db.audit]
      .reverse()
      .filter((e) => e.seq < before)
      .filter((e) => !actor || e.actor === actor)
      .filter((e) => !candidate || e.candidate_key === candidate)
      .filter((e) => !toStatus || e.to_status === toStatus)
      .filter((e) => !eventType || (e.event_type ?? "review") === eventType)
    const items = matching.slice(0, limit).map((entry) => ({
      ...entry,
      candidate_rank: findCandidate(entry.candidate_key)?.properties.active
        ? entry.candidate_rank
        : null,
    }))
    const hasMore = matching.length > limit
    return HttpResponse.json({
      items,
      next_before: hasMore && items.length ? items[items.length - 1].seq : null,
    })
  }),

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
