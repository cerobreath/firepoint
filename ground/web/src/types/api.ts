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
})
export type Evidence = z.infer<typeof evidenceSchema>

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

export const nearestSiteSchema = z.object({
  name: z.string(),
  kind: z.string(),
  distance_m: z.number(),
  source: z.string(),
})

export const reviewEntrySchema = z.object({
  from_status: reviewStatusSchema,
  to_status: reviewStatusSchema,
  actor: z.string(),
  note: z.string().nullable(),
  at: z.string(),
})
export type ReviewEntry = z.infer<typeof reviewEntrySchema>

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
  mc: monteCarloSchema.nullable(),
  mc_at: z.string().nullable(),
  evidence: z.array(evidenceSchema),
  reviews: z.array(reviewEntrySchema).optional(),
})
export type CandidateProperties = z.infer<typeof candidatePropertiesSchema>

export const candidateSchema = z.object({
  type: z.literal("Feature"),
  id: z.string(),
  geometry: geometrySchema,
  properties: candidatePropertiesSchema,
})
export type Candidate = z.infer<typeof candidateSchema>

export const candidateCollectionSchema = z.object({
  type: z.literal("FeatureCollection"),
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

export const surfaceSchema = z.object({
  type: z.literal("FeatureCollection"),
  meta: z
    .object({
      version: z.number(),
      res: z.number(),
      cell_area_m2: z.number(),
      cells: z.number(),
      evidence: z.number(),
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

export const deviceSchema = z.object({
  device_id: z.string(),
  label: z.string().nullable(),
  created_at: z.string(),
  revoked_at: z.string().nullable(),
  last_seen_at: z.string().nullable(),
  evidence_24h: z.number(),
})
export type Device = z.infer<typeof deviceSchema>

export const statsSchema = z.object({
  evidence: z.number(),
  candidates: z.number(),
  pending: z.number(),
  rejects: z.number(),
  outbox: z.number(),
  last_ingest: z.string().nullable(),
})
export type Stats = z.infer<typeof statsSchema>

export const principalViaSchema = z.enum(["entra", "token"])
export type PrincipalVia = z.infer<typeof principalViaSchema>

export const whoamiSchema = z.object({
  name: z.string(),
  email: z.string().nullable(),
  roles: z.array(z.string()),
  via: principalViaSchema,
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
