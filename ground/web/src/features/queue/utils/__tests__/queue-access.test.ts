import { describe, expect, it } from "vitest"

import {
  createAccessObstruction,
  createCandidate,
  createEvidence,
} from "@/testing/data-generators"

import { summarize } from "../queue-entries"

const obstructed = (passability: "passable" | "not_passable" | null) =>
  createCandidate({
    evidence: [createAccessObstruction()],
    passability,
    nearest_site: {
      name: "Aid delivery point A (demo)",
      kind: "aid_delivery",
      distance_m: 180,
      source: "demo:designated-sites-demo",
    },
  })

describe("queue access state", () => {
  it("carries the passability of a single detection", () => {
    const candidate = obstructed(null)
    expect(
      summarize({ kind: "single", key: candidate.id, candidate }).access
    ).toBe("unassessed")
  })

  it("has no access state without an access obstruction", () => {
    const candidate = createCandidate({ evidence: [createEvidence()] })
    expect(
      summarize({ kind: "single", key: candidate.id, candidate }).access
    ).toBeNull()
  })

  it("shows the most severe state of a site group", () => {
    const members = [obstructed("passable"), obstructed("not_passable")]
    expect(
      summarize({
        kind: "group",
        key: "site",
        site: "Aid delivery point A (demo)",
        members,
      }).access
    ).toBe("not_passable")
  })
})
