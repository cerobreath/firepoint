import { cellToBoundary } from "h3-js"

import type {
  AuditEntry,
  CandidateDetail,
  Device,
  Evidence,
  Feed,
  ReviewEntry,
  ReviewStatus,
  Sensor,
  Surface,
} from "@/types/api"

import rawCandidates from "./data/kyiv-candidates.json"
import rawSurface from "./data/kyiv-surface.json"

type RawEvidence = {
  sensor: string
  kind: string
  t: string
  conf: number
  mag: number
  unit: string
  unc: number
  scene: string
}

type RawCandidate = {
  rank: number
  key: string
  score: number
  conf: number
  sensors: string[]
  site: string | null
  siteKind: string | null
  siteDist: number | null
  lon: number
  lat: number
  first: string
  last: string
  unc: number
  status: string
  mc: NonNullable<CandidateDetail["properties"]["mc"]>
  evidence: RawEvidence[]
}

const SENSORS: Sensor[] = [
  "sentinel-1",
  "sentinel-2",
  "sentinel-3",
  "thermal-ground",
]

const asSensor = (value: string): Sensor => {
  const sensor = SENSORS.find((s) => s === value)
  if (!sensor) throw new Error(`unknown sensor ${value}`)
  return sensor
}

const hex = (n: number, width: number) => n.toString(16).padStart(width, "0")

export const candidateKeyOf = (shortKey: string, rank: number) =>
  `${shortKey}-${hex(rank, 4)}-4000-8000-${hex(rank, 12)}`

const evidenceIdOf = (shortKey: string, rank: number, index: number) =>
  `${shortKey}-${hex(index, 4)}-4000-9000-${hex(rank, 12)}`

const SCREEN_SOURCE = "screen:kyiv-oblast-20261128"

const attrsOf = (e: RawEvidence): Record<string, unknown> => {
  switch (e.kind) {
    case "backscatter_change":
      return {
        direction: "decrease",
        max_abs_z: e.mag,
        tracks_agree: 2,
        tracks_total: 3,
        method: "logratio",
        track: e.scene.split("_").slice(-1)[0],
      }
    case "active_fire":
      return {
        test: "NHI_SWIR>0 & B12>B8A & B12>0.15, pre-event persistent pixels removed",
      }
    case "burn_scar":
      return { severity: e.mag >= 0.27 ? "moderate-low" : "low" }
    case "frp_hotspot":
      return {
        frp_uncertainty_mw: Math.round(e.mag * 0.18 * 10) / 10,
        night: Number(e.t.slice(11, 13)) < 5 || Number(e.t.slice(11, 13)) > 17,
        bt_mir_k: 318 + Math.round(e.conf * 20),
        classification: "fire",
      }
    default:
      return {}
  }
}

const evidenceOf = (c: RawCandidate): Evidence[] =>
  c.evidence.map((e, index) => ({
    evidence_id: evidenceIdOf(c.key, c.rank, index + 1),
    kind: e.kind,
    sensor: asSensor(e.sensor),
    observed_at: e.t,
    confidence: e.conf,
    magnitude: e.mag,
    magnitude_unit: e.unit,
    area_m2: e.sensor === "sentinel-3" ? null : Math.round(e.unc * e.unc * 3),
    position_uncertainty_m: e.unc,
    source: SCREEN_SOURCE,
    device_id: null,
    crop_url: null,
    scene_ids: [e.scene],
    attrs: attrsOf(e),
    geometry: { type: "Point", coordinates: [c.lon, c.lat] },
  }))

const SENSOR_WORDS = ["", "One sensor", "Two sensors", "Three sensors"]

const capitalizeKind = (kind: string | null) =>
  kind ? kind.charAt(0).toUpperCase() + kind.slice(1) : "Designated"

const rationaleOf = (c: RawCandidate) => [
  c.sensors.length > 1
    ? `${SENSOR_WORDS[c.sensors.length]} agree in time and place.`
    : `${c.evidence.length} observation${c.evidence.length === 1 ? "" : "s"} from one sensor.`,
  ...(c.site && c.siteDist !== null
    ? [
        c.siteDist < 1
          ? `${capitalizeKind(c.siteKind)} site at the detection point.`
          : `${Math.round(c.siteDist)} m from ${c.site}.`,
      ]
    : []),
]

const SEED_REVISION = 1

const candidateOf = (c: RawCandidate): CandidateDetail => {
  const key = candidateKeyOf(c.key, c.rank)
  return {
    type: "Feature",
    id: key,
    geometry: { type: "Point", coordinates: [c.lon, c.lat] },
    properties: {
      candidate_key: key,
      fusion_id: `${c.key}-fusion`,
      rank: c.rank,
      score: c.score,
      confidence: c.conf,
      sensors: c.sensors.map(asSensor),
      first_observed: c.first,
      last_observed: c.last,
      centroid: [c.lon, c.lat],
      position_uncertainty_m: c.unc,
      nearest_site:
        c.site && c.siteKind && c.siteDist !== null
          ? {
              name: c.site,
              kind: c.siteKind,
              distance_m: c.siteDist,
              source: "osm",
            }
          : null,
      rationale: rationaleOf(c),
      status: "pending_review",
      status_changed_at: c.last,
      revision: SEED_REVISION,
      created_at: c.first,
      updated_at: c.last,
      mc: c.mc,
      mc_at: "2026-11-28T13:38:02+00:00",
      evidence: evidenceOf(c),
      reviews: [],
      active: true,
      superseded_by: null,
    },
  }
}

type SeedReview = {
  rank: number
  to: ReviewStatus
  actor: string
  note: string | null
  at: string
}

const OPERATOR = "Denys Lysenok"
const SECOND_OPERATOR = "Olena Kovalenko"

const SEED_REVIEWS: SeedReview[] = [
  {
    rank: 6,
    to: "rejected",
    actor: SECOND_OPERATOR,
    note: "Duplicate: same burn as #07",
    at: "2026-11-27T09:12:04.000Z",
  },
  {
    rank: 8,
    to: "rejected",
    actor: OPERATOR,
    note: "Insufficient evidence",
    at: "2026-11-27T11:40:51.000Z",
  },
  {
    rank: 6,
    to: "pending_review",
    actor: "system",
    note: null,
    at: "2026-11-27T18:03:10.000Z",
  },
  {
    rank: 3,
    to: "confirmed",
    actor: OPERATOR,
    note: null,
    at: "2026-11-28T08:21:33.000Z",
  },
  {
    rank: 3,
    to: "pending_review",
    actor: OPERATOR,
    note: null,
    at: "2026-11-28T08:21:39.000Z",
  },
  {
    rank: 8,
    to: "pending_review",
    actor: "system",
    note: null,
    at: "2026-11-28T05:14:00.000Z",
  },
  {
    rank: 2,
    to: "confirmed",
    actor: SECOND_OPERATOR,
    note: null,
    at: "2026-11-28T12:02:17.000Z",
  },
  {
    rank: 2,
    to: "pending_review",
    actor: SECOND_OPERATOR,
    note: null,
    at: "2026-11-28T12:02:24.000Z",
  },
  {
    rank: 10,
    to: "rejected",
    actor: OPERATOR,
    note: "Known activity: agricultural burning",
    at: "2026-11-28T13:47:05.000Z",
  },
  {
    rank: 10,
    to: "pending_review",
    actor: "system",
    note: null,
    at: "2026-11-28T14:30:00.000Z",
  },
]

export const auditHashOf = (seq: number) =>
  Array.from({ length: 8 }, (_, i) =>
    hex((seq * 2654435761 + i * 40503) >>> 0, 8)
  )
    .join("")
    .slice(0, 64)

export const MERGED_CANDIDATE_KEY = candidateKeyOf("c0ffee12", 12)

const mergedCandidate = (survivor: CandidateDetail): CandidateDetail => {
  const base = candidateOf({
    ...(rawCandidates[3] as RawCandidate),
    rank: 12,
    key: "c0ffee12",
    lon: survivor.properties.centroid[0] + 0.004,
    lat: survivor.properties.centroid[1] - 0.002,
  })
  return {
    ...base,
    properties: {
      ...base.properties,
      revision: 2,
      active: false,
      superseded_by: survivor.id,
    },
  }
}

export type KyivSeed = {
  candidates: CandidateDetail[]
  audit: AuditEntry[]
}

export function kyivSeed(): KyivSeed {
  const candidates = (rawCandidates as RawCandidate[]).map(candidateOf)
  const byRank = new Map(candidates.map((c) => [c.properties.rank, c]))
  const audit: AuditEntry[] = []
  const ordered = [...SEED_REVIEWS].sort((a, b) => a.at.localeCompare(b.at))
  ordered.forEach((review, index) => {
    const candidate = byRank.get(review.rank)
    if (!candidate) return
    const props = candidate.properties
    const entry: ReviewEntry = {
      from_status: props.status,
      to_status: review.to,
      actor: review.actor,
      note: review.note,
      at: review.at,
    }
    props.reviews.push(entry)
    props.status = review.to
    props.status_changed_at = review.at
    props.revision += 1
    audit.push({
      seq: index + 1,
      at: review.at,
      actor: review.actor,
      from_status: entry.from_status,
      to_status: entry.to_status,
      candidate_key: candidate.id,
      candidate_rank: props.rank,
      note: review.note,
      hash: auditHashOf(index + 1),
    })
  })
  const survivor = byRank.get(4)
  return {
    candidates: survivor
      ? [...candidates, mergedCandidate(survivor)]
      : candidates,
    audit,
  }
}

type RawSurface = {
  meta: Surface["meta"]
  cells: [string, number][]
}

export function kyivSurface(): Surface {
  const { meta, cells } = rawSurface as RawSurface
  return {
    type: "FeatureCollection",
    meta,
    features: [...cells]
      .sort((a, b) => b[1] - a[1])
      .map(([h3, p]) => {
        const ring = cellToBoundary(h3, true)
        return {
          type: "Feature" as const,
          id: h3,
          geometry: { type: "Polygon", coordinates: [ring] },
          properties: { h3, p, per_sensor: {} },
        }
      }),
  }
}

const HOUR_MS = 3_600_000

export function kyivFeeds(now = Date.now()): Feed[] {
  const feed = (
    sensor: Feed["sensor"],
    ageH: number,
    revisitH: number,
    timelinessH: number,
    observations: number
  ): Feed => ({
    sensor,
    last_observed_at: new Date(now - ageH * HOUR_MS).toISOString(),
    observations_in_window: observations,
    last_import_at: new Date(now - (ageH - 1) * HOUR_MS).toISOString(),
    expected_revisit_h: revisitH,
    timeliness_h: timelinessH,
    state: ageH <= revisitH + timelinessH ? "ok" : "overdue",
  })
  return [
    feed("sentinel-1", 10, 72, 12, 14),
    feed("sentinel-2", 12, 72, 24, 9),
    feed("sentinel-3", 72, 24, 6, 13),
  ]
}

export function kyivDevices(now = Date.now()): Device[] {
  return [
    {
      device_id: "fp-edge-01",
      label: "Bench rig, Chernihiv",
      created_at: "2026-11-27T23:12:00+00:00",
      revoked_at: null,
      last_seen_at: new Date(now - 14 * 60_000).toISOString(),
      last_heartbeat_at: new Date(now - 4_000).toISOString(),
      heartbeat_age_s: 4,
      state: "online",
      status: {
        device_id: "fp-edge-01",
        version: "0.4.1",
        fps: 8.7,
        latency_ms_p95: 212,
        link: "up",
        queue_pending: 0,
        camera_moves: 2,
        active_tracks: 1,
        last_frame_age_s: 0.2,
        sync_online: true,
        site: {
          lat: 51.4982,
          lon: 31.2893,
          uncertainty_m: 25,
          source: "manual",
        },
        platform: "pi5",
        suppressed: {
          repeats: 41,
          residual_heat: 6,
          reflection: 3,
          weak: 17,
          ground_repeats: 0,
        },
      },
      evidence_24h: 12,
    },
  ]
}
