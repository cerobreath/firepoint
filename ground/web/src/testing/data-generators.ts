import type {
  AuditEntry,
  Candidate,
  CandidateProperties,
  Device,
  Evidence,
  Feed,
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
  over: Partial<CandidateProperties> = {}
): Candidate => {
  const key = over.candidate_key ?? id("c")
  const props: CandidateProperties = {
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
  over: Partial<AuditEntry> = {}
): AuditEntry => ({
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
