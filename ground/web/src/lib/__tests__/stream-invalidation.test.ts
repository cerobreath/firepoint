import { describe, expect, it } from "vitest"

import { candidateKeys } from "../api/candidates/keys"
import { deviceKeys } from "../api/devices/keys"
import { feedKeys } from "../api/feeds/keys"
import { reviewKeys } from "../api/reviews/keys"
import { statsKeys } from "../api/stats/keys"
import { surfaceKeys } from "../api/surface/keys"
import { invalidationsFor } from "../stream-invalidation"

const KEY = "7110cd64-0001-4000-8000-000000000001"

describe("SSE event to query invalidation", () => {
  it("candidate.updated refreshes lists, that candidate, stats and the audit log", () => {
    expect(
      invalidationsFor("candidate.updated", {
        candidate_key: KEY,
        change: "updated",
      })
    ).toEqual([
      candidateKeys.lists(),
      candidateKeys.detail(KEY),
      statsKeys.all,
      reviewKeys.all,
    ])
  })

  it("candidate.reviewed refreshes lists, that candidate, stats and the audit log", () => {
    expect(
      invalidationsFor("candidate.reviewed", { candidate_key: KEY })
    ).toEqual([
      candidateKeys.lists(),
      candidateKeys.detail(KEY),
      statsKeys.all,
      reviewKeys.all,
    ])
  })

  it("falls back to every candidate detail when the payload has no key", () => {
    expect(invalidationsFor("candidate.reviewed", {})).toContainEqual(
      candidateKeys.details()
    )
  })

  it("surface.updated touches only the surface", () => {
    expect(invalidationsFor("surface.updated", {})).toEqual([surfaceKeys.all])
  })

  it("mc.updated refreshes every candidate list and detail", () => {
    expect(invalidationsFor("mc.updated", {})).toEqual([candidateKeys.all])
  })

  it("evidence.ingested refreshes candidates, feeds, stats and devices", () => {
    expect(
      invalidationsFor("evidence.ingested", { sensor: "thermal-ground" })
    ).toEqual([candidateKeys.all, feedKeys.all, statsKeys.all, deviceKeys.all])
  })
})
