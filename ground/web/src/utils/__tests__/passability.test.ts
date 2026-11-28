import { describe, expect, it } from "vitest"

import {
  createAccessObstruction,
  createEvidence,
  createThermalEvidence,
} from "@/testing/data-generators"

import {
  accessSite,
  accessSummary,
  cropDescription,
  kindLabel,
} from "../ground-evidence"
import { accessStateOf, mostSevereAccess } from "../passability"

describe("passability", () => {
  it("is only defined for detections with access-obstruction evidence", () => {
    expect(
      accessStateOf({ evidence: [createThermalEvidence()], passability: null })
    ).toBeNull()
    expect(
      accessStateOf({
        evidence: [createAccessObstruction()],
        passability: null,
      })
    ).toBe("unassessed")
    expect(
      accessStateOf({
        evidence: [createEvidence(), createAccessObstruction()],
        passability: "passable_with_difficulties",
      })
    ).toBe("passable_with_difficulties")
  })

  it("takes the most severe state for a group", () => {
    expect(mostSevereAccess([null, "passable", "unassessed"])).toBe(
      "unassessed"
    )
    expect(
      mostSevereAccess(["passable_with_difficulties", "not_passable", null])
    ).toBe("not_passable")
    expect(mostSevereAccess([null, null])).toBeNull()
  })
})

describe("access-obstruction evidence wording", () => {
  it("reads as kind, corridor and static time", () => {
    const evidence = createAccessObstruction()
    expect(kindLabel(evidence)).toBe("Access obstruction")
    expect(accessSummary(evidence)).toBe(
      "Access obstruction · North gate driveway · static 34 s"
    )
    expect(cropDescription(evidence)).toBe(
      "Access obstruction · North gate driveway · static 34 s"
    )
  })

  it("prefers the ground-linked designated site and falls back to the reported one", () => {
    expect(accessSite(createAccessObstruction())).toEqual({
      name: "Aid delivery point A (demo)",
      distanceM: 180,
    })
    expect(accessSite(createAccessObstruction({ nearest_site: null }))).toEqual(
      { name: "Aid delivery point A (demo)", distanceM: null }
    )
  })

  it("falls back to the corridor id and persistence when the magnitude is not seconds", () => {
    const evidence = createAccessObstruction({
      magnitude: 0.4,
      magnitude_unit: "ratio",
      attrs: { corridor_id: "east-ramp", persistence_s: 61.6 },
    })
    expect(accessSummary(evidence)).toBe(
      "Access obstruction · east-ramp · static 62 s"
    )
  })
})
