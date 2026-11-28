import { describe, expect, it } from "vitest"

import {
  createEvidence,
  createThermalEvidence,
} from "@/testing/data-generators"

import { formatPosition, formatUncertainty } from "../coordinates"
import {
  cropDescription,
  evidenceValue,
  groundMeasures,
  groundVerdict,
  groupGroundEvidence,
  kindLabel,
  positionSource,
  relativeContrast,
  relativeContrastNote,
} from "../evidence-format"
import { rationaleSentences } from "../rationale"
import {
  composeRejectNote,
  formatReviewTime,
  isReopenedBySystem,
  parseRejectNote,
} from "../review-status"
import { timelineScale } from "../timeline"

const site = {
  name: "Energy site A (synthetic)",
  kind: "energy",
  distance_m: 0,
  source: "osm",
}

describe("rationaleSentences", () => {
  it("rewrites the backend's per-sensor lines into one agreement sentence", () => {
    expect(
      rationaleSentences({
        rationale: [
          "sentinel-1: max confidence 0.82",
          "sentinel-2: max confidence 0.85",
          "sentinel-3: max confidence 0.99",
          "near energy 'Energy site A (synthetic)' at 0 m",
        ],
        sensors: ["sentinel-1", "sentinel-2", "sentinel-3"],
        evidence: [],
        nearest_site: site,
      })
    ).toEqual([
      "Three sensors agree in time and place.",
      "Energy site at the detection point.",
    ])
  })

  it("names the distance when the site is not at the point", () => {
    expect(
      rationaleSentences({
        rationale: [
          "sentinel-2: max confidence 0.70",
          "near transport 'Transport site C (synthetic)' at 420 m",
        ],
        sensors: ["sentinel-2"],
        evidence: [createEvidence(), createEvidence()],
        nearest_site: {
          ...site,
          name: "Transport site C (synthetic)",
          distance_m: 420,
        },
      })
    ).toEqual([
      "Two observations from one sensor.",
      "420 m from Transport site C (synthetic).",
    ])
  })

  it("keeps sentences that are already written for people", () => {
    expect(
      rationaleSentences({
        rationale: ["Three sensors agree in time and place."],
        sensors: ["sentinel-1", "sentinel-2", "sentinel-3"],
        evidence: [],
        nearest_site: null,
      })
    ).toEqual(["Three sensors agree in time and place."])
  })
})

describe("evidence formatting", () => {
  it("formats each kind with its unit", () => {
    expect(
      evidenceValue(
        createEvidence({
          kind: "backscatter_change",
          sensor: "sentinel-1",
          magnitude: 5.06,
          magnitude_unit: "z",
          attrs: { direction: "increase" },
        })
      )
    ).toBe("+5.1σ")
    expect(
      evidenceValue(
        createEvidence({
          kind: "backscatter_change",
          magnitude: 3.12,
          magnitude_unit: "z",
          attrs: { direction: "decrease" },
        })
      )
    ).toBe("−3.1σ")
    expect(
      evidenceValue(
        createEvidence({
          kind: "active_fire",
          magnitude: 5,
          magnitude_unit: "px",
        })
      )
    ).toBe("5 pixels")
    expect(evidenceValue(createEvidence({ magnitude: 0.22 }))).toBe("dNBR 0.22")
    expect(
      evidenceValue(
        createEvidence({
          kind: "frp_hotspot",
          magnitude: 23.9,
          magnitude_unit: "MW",
        })
      )
    ).toBe("23.9 MW")
    expect(kindLabel({ kind: "frp_hotspot" })).toBe("Thermal hotspot (FRP)")
    expect(kindLabel({ kind: "smoke_plume" })).toBe("Smoke plume")
  })

  it("reads the thermal ground verdict from attrs", () => {
    const thermal = createThermalEvidence({
      attrs: {
        label: "hotspot",
        verified: "static",
        duration_s: 42.3,
        hits: 6,
      },
    })
    expect(groundVerdict(thermal)).toBe("Hotspot · Static")
    expect(groundMeasures(thermal)).toBe("42 s · 6 hits")
    expect(groundVerdict(createThermalEvidence({ attrs: {} }))).toBeNull()
  })

  it("says ground contrast is relative, never a temperature", () => {
    const thermal = createThermalEvidence({
      magnitude: 5.84,
      attrs: {
        relative_only: true,
        note: "non-radiometric camera: z = contrast above scene, not temperature",
      },
    })
    expect(relativeContrast(thermal)).toBe(
      "contrast 5.8σ above scene (relative, not °C)"
    )
    expect(evidenceValue(thermal)).toBe("5.8σ relative contrast")
    expect(cropDescription(thermal)).toBe("5.8σ relative contrast")
    expect(relativeContrastNote(thermal)).toBe(
      "non-radiometric camera: z = contrast above scene, not temperature"
    )
    expect(relativeContrastNote(createThermalEvidence({ attrs: {} }))).toBe(
      "non-radiometric camera: z = contrast above scene, not temperature"
    )
    expect(
      evidenceValue(
        createEvidence({
          kind: "thermal_anomaly",
          sensor: "sentinel-2",
          magnitude: 3,
          magnitude_unit: "z",
          attrs: { relative_only: true },
        })
      )
    ).toBe("3.0σ relative contrast")
  })

  it("names where a ground position came from", () => {
    const withSource = (source: string, extra: Record<string, unknown> = {}) =>
      positionSource(
        createThermalEvidence({ attrs: { position_source: source, ...extra } })
      )
    expect(
      withSource("fixed-site", { site_name: "Kyiv rooftop mast" })
    ).toEqual({ label: "Fixed site (entered)", siteName: "Kyiv rooftop mast" })
    expect(withSource("gnss")).toEqual({ label: "GNSS", siteName: null })
    expect(withSource("galileo-osnma")?.label).toBe("Galileo OSNMA")
    expect(withSource("drone-projected")?.label).toBe("Drone, projected")
    expect(
      withSource("launch-site", { geo: { site_name: "Field launch" } })
    ).toEqual({ label: "Launch site", siteName: "Field launch" })
    expect(withSource("site+bearing")?.label).toBe("site+bearing")
    expect(positionSource(createThermalEvidence({ attrs: {} }))).toBeNull()
    expect(
      positionSource(createEvidence({ attrs: { position_source: "gnss" } }))
    ).toBeNull()
  })

  it("groups repeated alerts of one node under the latest", () => {
    const groups = groupGroundEvidence([
      createThermalEvidence({ observed_at: "2026-11-28T14:40:00Z" }),
      createThermalEvidence({ observed_at: "2026-11-28T14:48:00Z" }),
    ])
    expect(groups).toHaveLength(1)
    expect(groups[0].count).toBe(2)
    expect(groups[0].lead.observed_at).toBe("2026-11-28T14:48:00Z")
  })
})

describe("coordinates", () => {
  it("formats decimal degrees, DMS and MGRS", () => {
    expect(formatPosition([30.6873, 49.7412], "DD")).toBe("49.7412, 30.6873")
    expect(formatPosition([30.6873, 49.7412], "DMS")).toBe(
      "49°44′28.3″N 30°41′14.3″E"
    )
    expect(formatPosition([30.6873, 49.7412], "MGRS")).toBe(
      "36U UA 33374 12423"
    )
    expect(formatUncertainty(15)).toBe("±15 m")
    expect(formatUncertainty(1000)).toBe("±1 km")
  })
})

describe("review status", () => {
  it("composes and parses the reject note", () => {
    expect(composeRejectNote("Known activity", " range day ")).toBe(
      "Known activity: range day"
    )
    expect(composeRejectNote("Duplicate", "  ")).toBe("Duplicate")
    expect(parseRejectNote("Known activity: range day")).toEqual({
      reason: "Known activity",
      detail: "range day",
    })
    expect(parseRejectNote("Duplicate")).toEqual({
      reason: "Duplicate",
      detail: null,
    })
    expect(parseRejectNote(null)).toBeNull()
  })

  it("detects a reopen by the system after a rejection", () => {
    expect(
      isReopenedBySystem({
        status: "pending_review",
        reviews: [
          {
            from_status: "pending_review",
            to_status: "rejected",
            actor: "Denys Lysenok",
            note: "Duplicate",
            at: "2026-11-28T15:06:00Z",
          },
          {
            from_status: "rejected",
            to_status: "pending_review",
            actor: "system",
            note: null,
            at: "2026-11-28T15:09:00Z",
          },
        ],
      })
    ).toBe(true)
    expect(isReopenedBySystem({ status: "pending_review", reviews: [] })).toBe(
      false
    )
  })

  it("shows the date only for reviews on another UTC day", () => {
    const now = Date.parse("2026-11-28T16:00:00Z")
    expect(formatReviewTime("2026-11-28T15:04:10Z", now)).toBe("15:04 UTC")
    expect(formatReviewTime("2026-11-27T09:12:04Z", now)).toBe(
      "27 Nov 09:12 UTC"
    )
  })
})

describe("timelineScale", () => {
  it("spans whole UTC days from the first to the last observation", () => {
    const scale = timelineScale([
      createEvidence({ observed_at: "2026-09-09T08:00:00+00:00" }),
      createEvidence({ observed_at: "2026-09-12T11:00:00+00:00" }),
    ])
    expect(scale?.ticks.map((t) => t.label)).toEqual([
      "9 Sep",
      "10 Sep",
      "11 Sep",
      "12 Sep",
      null,
    ])
    expect(scale?.position("2026-09-09T08:00:00+00:00")).toBeCloseTo(8 / 96)
  })
})
