import { describe, expect, it } from "vitest"

import {
  ageSince,
  formatAge,
  formatUtcClock,
  formatUtcDayTime,
} from "../format-time"

const HOUR = 3_600_000

describe("formatAge", () => {
  it.each([
    [0, "0 s"],
    [42_000, "42 s"],
    [14 * 60_000, "14 min"],
    [10 * HOUR, "10 h"],
    [47 * HOUR, "47 h"],
    [72 * HOUR, "3 d"],
    [-5_000, "0 s"],
  ])("%i ms reads %s", (ms, label) => {
    expect(formatAge(ms)).toBe(label)
  })

  it("measures from an ISO timestamp and keeps a missing one missing", () => {
    const now = Date.parse("2026-11-28T15:00:00Z")
    expect(ageSince("2026-11-28T05:00:00Z", now)).toBe("10 h")
    expect(ageSince(null, now)).toBeNull()
  })
})

describe("formatUtcClock", () => {
  it("prints HH:MM:SS UTC regardless of the local zone", () => {
    expect(formatUtcClock(Date.parse("2026-11-28T15:02:41.900Z"))).toBe(
      "15:02:41 UTC"
    )
  })
})

describe("formatUtcDayTime", () => {
  it.each([
    ["2026-09-12T11:00:00+00:00", "12 Sep 11:00"],
    ["2026-09-09T23:59:59Z", "09 Sep 23:59"],
    ["2026-11-28T16:36:00+02:00", "28 Nov 14:36"],
  ])("%s reads %s in UTC", (iso, label) => {
    expect(formatUtcDayTime(iso)).toBe(label)
  })
})
