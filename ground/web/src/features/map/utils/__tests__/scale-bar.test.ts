import { describe, expect, it } from "vitest"

import { scaleBarFor } from "../scale-bar"

describe("scale bar", () => {
  it("shows 10 km at about 83 px at the Figma overview scale", () => {
    const lat = 50.45
    const zoom = Math.log2(
      (40_075_016.686 * Math.cos((lat * Math.PI) / 180)) / (512 * 120.5)
    )
    expect(scaleBarFor(zoom, lat)).toEqual({ widthPx: 83, label: "10 km" })
  })

  it("uses metres and 1-2-5 steps when zoomed in", () => {
    const bar = scaleBarFor(16, 50.45)
    expect(bar.label).toMatch(/^(1|2|5)0* m$/)
    expect(bar.widthPx).toBeLessThanOrEqual(100)
  })
})
