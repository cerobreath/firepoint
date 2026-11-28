import { describe, expect, it } from "vitest"

import {
  formatCoordinate,
  formatDecimalDegrees,
  formatDms,
  formatMgrs,
} from "../coordinates"

const SITE_A = { lon: 30.687317, lat: 49.741201 }

describe("coordinate formatting", () => {
  it("formats decimal degrees with 4 decimals, latitude first", () => {
    expect(formatDecimalDegrees(SITE_A.lon, SITE_A.lat)).toBe(
      "49.7412, 30.6873"
    )
  })

  it("formats degrees, minutes and seconds with hemispheres", () => {
    expect(formatDms(SITE_A.lon, SITE_A.lat)).toBe("49°44′28″N 30°41′14″E")
    expect(formatDms(-0.5, -33.25)).toBe("33°15′00″S 0°30′00″W")
  })

  it("carries rounded seconds into minutes", () => {
    expect(formatDms(30.9999999, 50)).toBe("50°00′00″N 31°00′00″E")
  })

  it("formats MGRS with grouped digits", () => {
    expect(formatMgrs(SITE_A.lon, SITE_A.lat)).toBe("36U UA 33376 12423")
  })

  it("switches by format", () => {
    expect(formatCoordinate("DD", SITE_A.lon, SITE_A.lat)).toBe(
      "49.7412, 30.6873"
    )
    expect(formatCoordinate("DMS", SITE_A.lon, SITE_A.lat)).toContain("N")
    expect(formatCoordinate("MGRS", SITE_A.lon, SITE_A.lat)).toMatch(
      /^36U UB/
    )
  })
})
