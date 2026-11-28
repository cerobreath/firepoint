import { describe, expect, it } from "vitest"

import {
  DURATION,
  MAX_STAGGERED_ROWS,
  productive,
  productiveExit,
  rowStaggerDelay,
} from "../motion"

describe("motion tokens", () => {
  it("keeps every duration inside the 100-700 ms band", () => {
    for (const seconds of Object.values(DURATION)) {
      expect(seconds).toBeGreaterThanOrEqual(0.1)
      expect(seconds).toBeLessThanOrEqual(0.7)
    }
  })

  it("exits faster than it enters", () => {
    expect(productiveExit(DURATION.panel).duration).toBeLessThan(
      productive(DURATION.panel).duration ?? 0
    )
  })

  it("staggers rows by 20 ms and caps the stagger at eight rows", () => {
    expect(rowStaggerDelay(0)).toBe(0)
    expect(rowStaggerDelay(3)).toBeCloseTo(0.06)
    expect(rowStaggerDelay(50)).toBeCloseTo(MAX_STAGGERED_ROWS * 0.02)
  })
})
