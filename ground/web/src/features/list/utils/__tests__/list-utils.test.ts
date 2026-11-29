import { describe, expect, it } from "vitest"

import { createCandidate } from "@/testing/data-generators"

import { nextSort, parseSensors, parseSort, parseTab } from "../list-params"
import {
  formatPosition,
  formatScoreRange,
  matchesQuery,
  matchesSensors,
  siteLabel,
} from "../list-rows"

describe("list-params", () => {
  it("falls back to the defaults for unknown values", () => {
    expect(parseTab("nonsense")).toBe("pending_review")
    expect(parseTab("rejected")).toBe("rejected")
    expect(parseSensors("ground,bogus,radar")).toEqual(["radar", "ground"])
    expect(parseSensors(null)).toEqual([])
    expect(parseSort("bogus", "asc")).toEqual({
      key: "score",
      direction: "desc",
    })
    expect(parseSort("rank", null)).toEqual({ key: "rank", direction: "asc" })
  })

  it("toggles the direction on the same column and resets it on another", () => {
    expect(nextSort({ key: "score", direction: "desc" }, "score")).toEqual({
      key: "score",
      direction: "asc",
    })
    expect(nextSort({ key: "score", direction: "asc" }, "confidence")).toEqual({
      key: "confidence",
      direction: "desc",
    })
  })
})

describe("list-rows", () => {
  const candidate = createCandidate()

  it("formats position uncertainty in metres or kilometres", () => {
    expect(formatPosition(15)).toBe("±15 m")
    expect(formatPosition(1000)).toBe("±1 km")
  })

  it("shows a dash when the Monte Carlo range is missing", () => {
    expect(
      formatScoreRange({
        ...candidate,
        properties: { ...candidate.properties, mc: null },
      })
    ).toBe("—")
  })

  it("labels a site by name or by coordinates", () => {
    const unnamed = {
      ...candidate,
      properties: {
        ...candidate.properties,
        nearest_site: null,
        centroid: [31.8726, 50.1349] as [number, number],
      },
    }
    expect(siteLabel(unnamed)).toEqual({
      text: "50.1349, 31.8726",
      named: false,
    })
  })

  it("matches rank queries exactly and text queries by substring", () => {
    const ranked = {
      ...candidate,
      properties: { ...candidate.properties, rank: 4 },
    }
    expect(matchesQuery(ranked, "#04")).toBe(true)
    expect(matchesQuery(ranked, "4")).toBe(true)
    expect(matchesQuery(ranked, "#14")).toBe(false)
    expect(matchesQuery(ranked, "")).toBe(true)
  })

  it("keeps a candidate when any selected sensor saw it", () => {
    const radarOnly = {
      ...candidate,
      properties: {
        ...candidate.properties,
        sensors: ["sentinel-1" as const],
      },
    }
    expect(matchesSensors(radarOnly, [])).toBe(true)
    expect(matchesSensors(radarOnly, ["optical", "radar"])).toBe(true)
    expect(matchesSensors(radarOnly, ["ground"])).toBe(false)
  })
})
