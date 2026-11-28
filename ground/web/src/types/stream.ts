import { z } from "zod"

import { passabilitySchema, reviewStatusSchema } from "./api"

const evidenceIngestedSchema = z.object({
  evidence_id: z.string().nullable().optional(),
  sensor: z.string().optional(),
  kind: z.string().optional(),
  source: z.string().optional(),
  reason: z.string().optional(),
})

const candidateUpdatedSchema = z.object({
  candidate_key: z.string(),
  change: z.enum(["created", "updated", "retired"]),
  rank: z.number().optional(),
  score: z.number().optional(),
  superseded_by: z.string().nullable().optional(),
})

const candidateReviewedSchema = z.object({
  candidate_key: z.string(),
  from: reviewStatusSchema,
  to: reviewStatusSchema,
  actor: z.string(),
  revision: z.number(),
})

const candidatePassabilitySchema = z.object({
  candidate_key: z.string(),
  from: passabilitySchema.nullable(),
  to: passabilitySchema.nullable(),
  actor: z.string(),
  revision: z.number(),
})

const surfaceUpdatedSchema = z.object({
  cells: z.number().optional(),
  res: z.number().optional(),
})

const mcUpdatedSchema = z.object({
  candidates: z.number().optional(),
  draws: z.number().optional(),
})

export type StreamPayloads = {
  "evidence.ingested": z.infer<typeof evidenceIngestedSchema>
  "candidate.updated": z.infer<typeof candidateUpdatedSchema>
  "candidate.reviewed": z.infer<typeof candidateReviewedSchema>
  "candidate.passability": z.infer<typeof candidatePassabilitySchema>
  "surface.updated": z.infer<typeof surfaceUpdatedSchema>
  "mc.updated": z.infer<typeof mcUpdatedSchema>
}

export type StreamEvent = keyof StreamPayloads

export const streamPayloadSchemas: {
  [E in StreamEvent]: z.ZodType<StreamPayloads[E]>
} = {
  "evidence.ingested": evidenceIngestedSchema,
  "candidate.updated": candidateUpdatedSchema,
  "candidate.reviewed": candidateReviewedSchema,
  "candidate.passability": candidatePassabilitySchema,
  "surface.updated": surfaceUpdatedSchema,
  "mc.updated": mcUpdatedSchema,
}

export const STREAM_EVENTS: StreamEvent[] = [
  "evidence.ingested",
  "candidate.updated",
  "candidate.reviewed",
  "candidate.passability",
  "surface.updated",
  "mc.updated",
]
