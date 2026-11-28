import { describe, expect, it } from "vitest"
import { z } from "zod"

import cands from "@/testing/fixtures/contract/cands.json"
import detail from "@/testing/fixtures/contract/detail.json"
import devices from "@/testing/fixtures/contract/devices.json"
import feeds from "@/testing/fixtures/contract/feeds.json"
import head from "@/testing/fixtures/contract/head.json"
import ready from "@/testing/fixtures/contract/ready.json"
import reviews from "@/testing/fixtures/contract/reviews.json"
import stats from "@/testing/fixtures/contract/stats.json"
import surface from "@/testing/fixtures/contract/surface.json"
import {
  auditHeadSchema,
  auditPageSchema,
  candidateCollectionSchema,
  candidateDetailSchema,
  deviceSchema,
  feedSchema,
  readinessSchema,
  statsSchema,
  surfaceSchema,
} from "@/types/api"

const contracts: [string, unknown, z.ZodType][] = [
  ["candidates", cands, candidateCollectionSchema],
  ["candidate detail", detail, candidateDetailSchema],
  ["surface", surface, surfaceSchema],
  ["feeds", feeds, z.array(feedSchema)],
  ["devices", devices, z.array(deviceSchema)],
  ["stats", stats, statsSchema],
  ["reviews", reviews, auditPageSchema],
  ["reviews head", head, auditHeadSchema],
  ["readiness", ready, readinessSchema],
]

describe("responses recorded from the running ground station", () => {
  it.each(contracts)("%s matches its schema", (_name, payload, schema) => {
    const result = schema.safeParse(payload)
    expect(result.success ? [] : result.error.issues).toEqual([])
  })
})
