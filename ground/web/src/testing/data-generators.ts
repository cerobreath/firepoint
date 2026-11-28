import type {
  CandidateDetail,
  CandidateDetailProperties,
  Device,
  Evidence,
  Feed,
  PassabilityAuditEntry,
  ReviewAuditEntry,
  Stats,
  Surface,
} from "@/types/api"

let seq = 0
const id = (prefix: string) =>
  `${prefix}-${(++seq).toString(16).padStart(8, "0")}-0000-4000-8000-000000000000`

export const createEvidence = (over: Partial<Evidence> = {}): Evidence => ({
  evidence_id: id("e"),
  kind: "burn_scar",
  sensor: "sentinel-2",
  observed_at: "2026-09-09T09:16:00+00:00",
  confidence: 0.7,
  magnitude: 0.31,
  magnitude_unit: "dNBR",
  area_m2: 1200,
  position_uncertainty_m: 30,
  source: "screen:example-site",
  device_id: null,
  crop_url: null,
  scene_ids: ["S2A_20260909"],
  attrs: {},
  geometry: { type: "Point", coordinates: [30.68, 49.74] },
  ...over,
})

export const createCandidate = (
  over: Partial<CandidateDetailProperties> = {}
): CandidateDetail => {
  const key = over.candidate_key ?? id("c")
  const props: CandidateDetailProperties = {
    candidate_key: key,
    fusion_id: id("f"),
    rank: 1,
    score: 100,
    confidence: 0.99,
    sensors: ["sentinel-1", "sentinel-2", "sentinel-3", "thermal-ground"],
    first_observed: "2026-09-09T08:00:00+00:00",
    last_observed: "2026-11-27T23:16:00+00:00",
    centroid: [30.6875, 49.7411],
    position_uncertainty_m: 30,
    nearest_site: null,
    rationale: ["sentinel-2: max confidence 0.70"],
    status: "pending_review",
    status_changed_at: "2026-11-27T23:00:00+00:00",
    revision: 2,
    mc: {
      draws: 200,
      survival: 1,
      score_p10: 67.9,
      score_p50: 92,
      score_p90: 100,
      rank_p50: 2,
      top_n: 10,
      top_n_rate: 0.98,
    },
    mc_at: "2026-11-27T23:30:00+00:00",
    evidence: [createEvidence()],
    reviews: [],
    active: true,
    superseded_by: null,
    ...over,
  }
  return {
    type: "Feature",
    id: key,
    geometry: { type: "Point", coordinates: props.centroid },
    properties: props,
  }
}

export const SYNTHETIC_KEYS = [
  "11111111-1111-4111-8111-111111111111",
  "22222222-2222-4222-8222-222222222222",
] as const

export const syntheticCandidates = (): CandidateDetail[] => [
  createCandidate({ rank: 1, candidate_key: SYNTHETIC_KEYS[0] }),
  createCandidate({
    rank: 2,
    score: 62.9,
    confidence: 0.94,
    sensors: ["sentinel-2", "sentinel-3"],
    candidate_key: SYNTHETIC_KEYS[1],
    mc: {
      draws: 200,
      survival: 1,
      top_n: 10,
      top_n_rate: 0.05,
      rank_p50: 24,
    },
  }),
]

export const createThermalEvidence = (over: Partial<Evidence> = {}): Evidence =>
  createEvidence({
    kind: "thermal_anomaly",
    sensor: "thermal-ground",
    observed_at: "2026-11-28T14:52:10+00:00",
    confidence: 0.83,
    magnitude: 6.4,
    magnitude_unit: "z",
    area_m2: null,
    position_uncertainty_m: 25,
    source: "device:fp-edge-01",
    device_id: "fp-edge-01",
    crop_url: "https://storage.example.org/crops/fp-edge-01-0001.jpg",
    scene_ids: ["fp-edge-01/track/17/1795883530000"],
    attrs: {
      device_id: "fp-edge-01",
      track_id: 17,
      label: "hotspot",
      bbox_xywh: [212, 140, 18, 14],
      frame_wh: [640, 480],
      hits: 9,
      duration_s: 4.2,
      position_source: "site+bearing",
      platform: "pi5",
      verified: "static",
    },
    ...over,
  })

export const createAccessObstruction = (
  over: Partial<Evidence> = {}
): Evidence =>
  createThermalEvidence({
    kind: "access_obstruction",
    observed_at: "2026-11-28T14:55:00+00:00",
    confidence: 0.7,
    magnitude: 34,
    magnitude_unit: "s",
    crop_url: "https://storage.example.org/crops/fp-edge-01-0002.jpg",
    attrs: {
      corridor_id: "north-gate",
      corridor_name: "North gate driveway",
      site_name: "Aid delivery point A (demo)",
      position_source: "fixed-site",
      relative_only: true,
      bbox_xywh: [300, 200, 60, 40],
      area_px: 2400,
      persistence_s: 34,
      method: "background_roi",
      latched: true,
    },
    nearest_site: {
      name: "Aid delivery point A (demo)",
      kind: "aid_delivery",
      distance_m: 180,
      source: "demo:designated-sites-demo",
    },
    ...over,
  })

export const createDevice = (over: Partial<Device> = {}): Device => ({
  device_id: "fp-edge-01",
  label: "Pi 5 bench rig",
  created_at: "2026-11-27T23:12:00+00:00",
  revoked_at: null,
  last_seen_at: new Date().toISOString(),
  last_heartbeat_at: new Date().toISOString(),
  heartbeat_age_s: 4,
  state: "online",
  evidence_24h: 97,
  ...over,
})

export const createStats = (over: Partial<Stats> = {}): Stats => ({
  evidence: 316,
  candidates: 39,
  pending: 38,
  confirmed: 1,
  rejected: 0,
  rejects: 0,
  outbox: 0,
  last_ingest: new Date().toISOString(),
  ...over,
})

export const emptySurface: Surface = {
  type: "FeatureCollection",
  meta: {},
  features: [],
}

export const createFeed = (over: Partial<Feed> = {}): Feed => ({
  sensor: "sentinel-1",
  last_observed_at: new Date(Date.now() - 10 * 3600_000).toISOString(),
  observations_in_window: 12,
  last_import_at: new Date(Date.now() - 9 * 3600_000).toISOString(),
  expected_revisit_h: 24,
  timeliness_h: 12,
  state: "ok",
  ...over,
})

export const createAuditEntry = (
  over: Partial<ReviewAuditEntry> = {}
): ReviewAuditEntry => ({
  seq: 1,
  at: "2026-11-28T14:58:00.000Z",
  actor: "Denys Lysenok",
  from_status: "pending_review",
  to_status: "confirmed",
  candidate_key: "11111111-1111-4111-8111-111111111111",
  candidate_rank: 1,
  note: null,
  hash: "a".repeat(64),
  ...over,
})

export const createPassabilityAuditEntry = (
  over: Partial<PassabilityAuditEntry> = {}
): PassabilityAuditEntry => ({
  seq: 1,
  at: "2026-11-28T15:02:00.000Z",
  actor: "Denys Lysenok",
  event_type: "passability",
  from_status: "unassessed",
  to_status: "not_passable",
  candidate_key: "11111111-1111-4111-8111-111111111111",
  candidate_rank: 1,
  note: null,
  hash: "b".repeat(64),
  ...over,
})
