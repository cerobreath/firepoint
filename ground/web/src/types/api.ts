import { z } from "zod"

export const sensorSchema = z.enum([
  "sentinel-1",
  "sentinel-2",
  "sentinel-3",
  "thermal-ground",
])
export type Sensor = z.infer<typeof sensorSchema>

export const reviewStatusSchema = z.enum([
  "pending_review",
  "confirmed",
  "rejected",
])
export type ReviewStatus = z.infer<typeof reviewStatusSchema>

export const passabilitySchema = z.enum([
  "passable",
  "passable_with_difficulties",
  "not_passable",
])
export type Passability = z.infer<typeof passabilitySchema>

export const UNASSESSED = "unassessed"

export const accessStateSchema = z.union([
  passabilitySchema,
  z.literal(UNASSESSED),
])
export type AccessState = z.infer<typeof accessStateSchema>

export const nearestSiteSchema = z.object({
  name: z.string(),
  kind: z.string(),
  distance_m: z.number(),
  source: z.string(),
})
export type NearestSite = z.infer<typeof nearestSiteSchema>

const geometrySchema = z.object({ type: z.string() }).passthrough()

export const evidenceSchema = z.object({
  evidence_id: z.string(),
  kind: z.string(),
  sensor: sensorSchema,
  observed_at: z.string(),
  confidence: z.number(),
  magnitude: z.number(),
  magnitude_unit: z.string(),
  area_m2: z.number().nullable(),
  position_uncertainty_m: z.number(),
  source: z.string(),
  device_id: z.string().nullable(),
  crop_url: z.string().nullable(),
  scene_ids: z.array(z.string()),
  attrs: z.record(z.string(), z.unknown()).nullable(),
  geometry: geometrySchema.nullable(),
  nearest_site: nearestSiteSchema.nullable().optional(),
})
export type Evidence = z.infer<typeof evidenceSchema>

export const roadIndicationSchema = z.enum([
  "no_indication",
  "possible_obstruction",
  "likely_obstruction",
])
export type RoadIndication = z.infer<typeof roadIndicationSchema>

export const roadCameraTaskSchema = z.object({
  task_id: z.string(),
  kind: z.literal("road_check"),
  road: z.string(),
  look_at: z.tuple([z.number(), z.number()]),
  road_bearing_deg: z.number(),
  corridor_length_m: z.number(),
  obstruction_likelihood: z.number(),
  indication: roadIndicationSchema,
  sites: z.array(z.string()),
  check_for: z.array(z.string()),
  sensors: z.array(z.string()),
  fire_nearby: z.boolean(),
  priority: z.number(),
})
export type RoadCameraTask = z.infer<typeof roadCameraTaskSchema>

export const monteCarloSchema = z.object({
  draws: z.number(),
  survival: z.number(),
  score_p10: z.number().optional(),
  score_p50: z.number().optional(),
  score_p90: z.number().optional(),
  rank_p50: z.number().optional(),
  top_n: z.number(),
  top_n_rate: z.number(),
})
export type MonteCarlo = z.infer<typeof monteCarloSchema>

export const reviewEntrySchema = z.object({
  from_status: reviewStatusSchema,
  to_status: reviewStatusSchema,
  actor: z.string(),
  note: z.string().nullable(),
  at: z.string(),
})
export type ReviewEntry = z.infer<typeof reviewEntrySchema>

export const passabilityEntrySchema = z.object({
  from_status: accessStateSchema,
  to_status: accessStateSchema,
  actor: z.string(),
  note: z.string().nullable(),
  at: z.string(),
})
export type PassabilityEntry = z.infer<typeof passabilityEntrySchema>

export const candidatePropertiesSchema = z.object({
  candidate_key: z.string(),
  fusion_id: z.string(),
  rank: z.number(),
  score: z.number(),
  confidence: z.number(),
  sensors: z.array(sensorSchema),
  first_observed: z.string(),
  last_observed: z.string(),
  centroid: z.tuple([z.number(), z.number()]),
  position_uncertainty_m: z.number(),
  nearest_site: nearestSiteSchema.nullable(),
  rationale: z.array(z.string()),
  status: reviewStatusSchema,
  status_changed_at: z.string(),
  revision: z.number(),
  created_at: z.string().optional(),
  updated_at: z.string().optional(),
  mc: monteCarloSchema.nullable(),
  mc_at: z.string().nullable(),
  passability: passabilitySchema.nullable().optional(),
  passability_changed_at: z.string().nullable().optional(),
  evidence: z.array(evidenceSchema),
  reviews: z.array(reviewEntrySchema).optional(),
  passability_history: z.array(passabilityEntrySchema).optional(),
  active: z.boolean().optional(),
  superseded_by: z.string().nullable().optional(),
})
export type CandidateProperties = z.infer<typeof candidatePropertiesSchema>

export const candidateDetailPropertiesSchema = candidatePropertiesSchema.extend(
  {
    reviews: z.array(reviewEntrySchema),
    active: z.boolean(),
    superseded_by: z.string().nullable(),
  }
)
export type CandidateDetailProperties = z.infer<
  typeof candidateDetailPropertiesSchema
>

export const candidateSchema = z.object({
  type: z.literal("Feature"),
  id: z.string(),
  geometry: geometrySchema,
  properties: candidatePropertiesSchema,
})
export type Candidate = z.infer<typeof candidateSchema>

export const candidateDetailSchema = candidateSchema.extend({
  properties: candidateDetailPropertiesSchema,
})
export type CandidateDetail = z.infer<typeof candidateDetailSchema>

export const candidateCollectionSchema = z.object({
  type: z.literal("FeatureCollection"),
  schema_version: z.string().optional(),
  features: z.array(candidateSchema),
})
export type CandidateCollection = z.infer<typeof candidateCollectionSchema>

export const reviewResultSchema = z.object({
  candidate_key: z.string(),
  status: reviewStatusSchema,
  revision: z.number(),
  status_changed_at: z.string(),
})
export type ReviewResult = z.infer<typeof reviewResultSchema>

export const passabilityResultSchema = z.object({
  candidate_key: z.string(),
  passability: passabilitySchema.nullable(),
  revision: z.number(),
  passability_changed_at: z.string(),
})
export type PassabilityResult = z.infer<typeof passabilityResultSchema>

export const siteSchema = z.object({
  type: z.literal("Feature"),
  id: z.string(),
  geometry: z.object({
    type: z.literal("Point"),
    coordinates: z.tuple([z.number(), z.number()]),
  }),
  properties: z.object({
    site_id: z.string(),
    name: z.string(),
    kind: z.string(),
    weight: z.number(),
    source: z.string(),
  }),
})
export type Site = z.infer<typeof siteSchema>

export const siteCollectionSchema = z.object({
  type: z.literal("FeatureCollection"),
  features: z.array(siteSchema),
})
export type SiteCollection = z.infer<typeof siteCollectionSchema>

export const surfaceSchema = z.object({
  type: z.literal("FeatureCollection"),
  meta: z
    .object({
      version: z.number(),
      res: z.number(),
      cell_area_m2: z.number(),
      cells: z.number(),
      evidence: z.number(),
      seconds: z.number(),
      computed_at: z.string(),
    })
    .partial(),
  features: z.array(
    z.object({
      type: z.literal("Feature"),
      id: z.string(),
      geometry: geometrySchema,
      properties: z.object({
        h3: z.string(),
        p: z.number(),
        per_sensor: z.record(z.string(), z.number()),
      }),
    })
  ),
})
export type Surface = z.infer<typeof surfaceSchema>

export const deviceStateSchema = z.enum([
  "online",
  "degraded",
  "offline",
  "revoked",
])
export type DeviceState = z.infer<typeof deviceStateSchema>

export const deviceDiagnosticsSchema = z.object({
  device_id: z.string(),
  version: z.string(),
  fps: z.number(),
  latency_ms_p95: z.number().nullable(),
  link: z.enum(["up", "down", "none", "?"]),
  queue_pending: z.number(),
  camera_moves: z.number(),
  active_tracks: z.number(),
  last_frame_age_s: z.number().nullable(),
  sync_online: z.boolean().nullable(),
  site: z
    .object({
      lat: z.number(),
      lon: z.number(),
      uncertainty_m: z.number(),
      source: z.string(),
    })
    .nullable()
    .optional(),
  platform: z.string(),
  preview_url: z.string().nullable().optional(),
  suppressed: z.object({
    repeats: z.number(),
    residual_heat: z.number(),
    reflection: z.number(),
    weak: z.number(),
    ground_repeats: z.number(),
  }),
})
export type DeviceDiagnostics = z.infer<typeof deviceDiagnosticsSchema>

export const deviceSchema = z.object({
  device_id: z.string(),
  label: z.string().nullable(),
  created_at: z.string(),
  revoked_at: z.string().nullable(),
  last_seen_at: z.string().nullable(),
  last_heartbeat_at: z.string().nullable(),
  heartbeat_age_s: z.number().nullable(),
  state: deviceStateSchema,
  status: deviceDiagnosticsSchema.nullable().optional(),
  evidence_24h: z.number(),
})
export type Device = z.infer<typeof deviceSchema>

export const streamStatusSchema = z.object({
  watchers: z.number(),
  requested_fps: z.number(),
  last_frame_at: z.string().nullable(),
  last_frame_seq: z.number().nullable(),
  frames_per_s_recent: z.number(),
})
export type StreamStatus = z.infer<typeof streamStatusSchema>

export const statsSchema = z.object({
  evidence: z.number(),
  candidates: z.number(),
  pending: z.number(),
  confirmed: z.number(),
  rejected: z.number(),
  rejects: z.number(),
  outbox: z.number(),
  last_ingest: z.string().nullable(),
})
export type Stats = z.infer<typeof statsSchema>

export const satelliteSensorSchema = z.enum([
  "sentinel-1",
  "sentinel-2",
  "sentinel-3",
])
export type SatelliteSensor = z.infer<typeof satelliteSensorSchema>

export const feedStateSchema = z.enum(["ok", "overdue", "unknown"])
export type FeedState = z.infer<typeof feedStateSchema>

export const feedSchema = z.object({
  sensor: satelliteSensorSchema,
  last_observed_at: z.string().nullable(),
  observations_in_window: z.number(),
  last_import_at: z.string().nullable(),
  expected_revisit_h: z.number(),
  timeliness_h: z.number(),
  state: feedStateSchema,
})
export type Feed = z.infer<typeof feedSchema>

export const readinessSchema = z.object({
  ok: z.boolean(),
  checks: z.record(z.string(), z.string()),
})
export type Readiness = z.infer<typeof readinessSchema>

const auditEntryBase = {
  seq: z.number(),
  at: z.string(),
  actor: z.string(),
  candidate_key: z.string(),
  candidate_rank: z.number().nullable(),
  note: z.string().nullable(),
  hash: z.string(),
}

export const reviewAuditEntrySchema = z.object({
  ...auditEntryBase,
  event_type: z.literal("review").optional(),
  from_status: reviewStatusSchema,
  to_status: reviewStatusSchema,
})
export type ReviewAuditEntry = z.infer<typeof reviewAuditEntrySchema>

export const passabilityAuditEntrySchema = z.object({
  ...auditEntryBase,
  event_type: z.literal("passability"),
  from_status: accessStateSchema,
  to_status: accessStateSchema,
})
export type PassabilityAuditEntry = z.infer<typeof passabilityAuditEntrySchema>

export const auditEntrySchema = z.union([
  reviewAuditEntrySchema,
  passabilityAuditEntrySchema,
])
export type AuditEntry = z.infer<typeof auditEntrySchema>

export const isPassabilityEntry = (
  entry: AuditEntry
): entry is PassabilityAuditEntry => entry.event_type === "passability"

export const auditPageSchema = z.object({
  items: z.array(auditEntrySchema),
  next_before: z.number().nullable(),
})
export type AuditPage = z.infer<typeof auditPageSchema>

export const auditHeadSchema = z.object({
  seq: z.number(),
  hash: z.string(),
})
export type AuditHead = z.infer<typeof auditHeadSchema>

export const auditVerdictSchema = z.object({
  ok: z.boolean(),
  checked: z.number(),
  first_bad_seq: z.number().nullable(),
  anchored: z.boolean(),
})
export type AuditVerdict = z.infer<typeof auditVerdictSchema>

export const principalViaSchema = z.enum(["entra", "token"])
export type PrincipalVia = z.infer<typeof principalViaSchema>

export const whoamiSchema = z.object({
  name: z.string(),
  email: z.string().nullable(),
  roles: z.array(z.string()),
  via: principalViaSchema,
  kind: z.literal("operator"),
  can_review: z.boolean(),
})
export type Whoami = z.infer<typeof whoamiSchema>

export const authConfigSchema = z.object({
  entra: z.boolean(),
})
export type AuthConfig = z.infer<typeof authConfigSchema>

export const signOutResultSchema = z.object({
  logout_url: z.string(),
})
export type SignOutResult = z.infer<typeof signOutResultSchema>
