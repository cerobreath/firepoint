import { readFileSync } from "node:fs"
import { join } from "node:path"

import { describe, expect, it } from "vitest"
import { z } from "zod"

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

const fixture = (name: string): unknown =>
  JSON.parse(
    readFileSync(
      join(__dirname, "../../testing/fixtures/contract", `${name}.json`),
      "utf8"
    )
  )

const contracts: [string, z.ZodType][] = [
  ["cands", candidateCollectionSchema],
  ["detail", candidateDetailSchema],
  ["surface", surfaceSchema],
  ["feeds", z.array(feedSchema)],
  ["devices", z.array(deviceSchema)],
  ["stats", statsSchema],
  ["reviews", auditPageSchema],
  ["head", auditHeadSchema],
  ["ready", readinessSchema],
]

describe("responses recorded from the running ground station", () => {
  it.each(contracts)("%s matches its schema", (name, schema) => {
    const result = schema.safeParse(fixture(name))
    expect(result.success ? [] : result.error.issues).toEqual([])
  })
})
