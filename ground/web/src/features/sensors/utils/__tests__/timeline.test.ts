import { describe, expect, it } from "vitest"

import { dayTicks, minuteTicks, percentAt, sparklinePoints } from "../timeline"

const NOW = Date.parse("2026-11-28T15:02:00.000Z")
const MINUTE_MS = 60_000

describe("timeline", () => {
  it("places a time inside the window as a clamped percentage", () => {
    const window = { from: NOW - 10 * MINUTE_MS, to: NOW }
    expect(percentAt(NOW - 5 * MINUTE_MS, window)).toBe(50)
    expect(percentAt(NOW - 20 * MINUTE_MS, window)).toBe(0)
    expect(percentAt(NOW + MINUTE_MS, window)).toBe(100)
  })

  it("counts minute ticks back from now and calls the last one now", () => {
    const ticks = minuteTicks({ from: NOW - 30 * MINUTE_MS, to: NOW }, 5)
    expect(ticks.map((tick) => tick.label)).toEqual([
      "14:32",
      "14:37",
      "14:42",
      "14:47",
      "14:52",
      "14:57",
      "now",
    ])
  })

  it("labels each UTC midnight in a 7-day window and ends with now", () => {
    const ticks = dayTicks({ from: NOW - 7 * 86_400_000, to: NOW })
    expect(ticks.map((tick) => tick.label)).toEqual([
      "22 Nov",
      "23 Nov",
      "24 Nov",
      "25 Nov",
      "26 Nov",
      "27 Nov",
      "28 Nov",
      "now",
    ])
  })

  it("draws the highest value at the top and the lowest at the bottom", () => {
    const points = sparklinePoints(
      [
        { at: NOW - MINUTE_MS, value: 0 },
        { at: NOW, value: 10 },
      ],
      { from: NOW - MINUTE_MS, to: NOW },
      { min: 0, max: 10 },
      { width: 100, height: 20 }
    )
    expect(points).toBe("0.0,19.0 100.0,1.0")
  })
})
