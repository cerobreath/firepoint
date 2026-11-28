import { describe, expect, it } from "vitest"

import {
  BANNER_WINDOW_MS,
  bestRanked,
  type DetectionBannerAction,
  detectionBannerReducer,
  heldUntil,
  initialDetectionBannerState,
  isHighPriority,
} from "../detection-banner-policy"

const T0 = 1_000_000

const run = (actions: DetectionBannerAction[]) =>
  actions.reduce(detectionBannerReducer, initialDetectionBannerState)

const arrived = (key: string, rank: number, at: number) =>
  ({ type: "arrived", arrival: { key, rank }, at }) as const

describe("detection banner policy (ISA-18.2 rate limit)", () => {
  it("treats ranks 1 to 3 as high priority", () => {
    expect([1, 2, 3].every(isHighPriority)).toBe(true)
    expect(isHighPriority(4)).toBe(false)
    expect(isHighPriority(undefined)).toBe(false)
  })

  it("shows the first arrival and aggregates the next ones into the same banner", () => {
    const state = run([
      arrived("a", 2, T0),
      arrived("b", 1, T0 + 1000),
      arrived("c", 3, T0 + 2000),
    ])
    expect(state.shown.map((arrival) => arrival.key)).toEqual(["a", "b", "c"])
    expect(state.lastShownAt).toBe(T0)
    expect(bestRanked(state.shown)?.key).toBe("b")
  })

  it("holds arrivals after a closed banner until ten minutes have passed", () => {
    const held = run([
      arrived("a", 2, T0),
      { type: "closed" },
      arrived("b", 1, T0 + 60_000),
      arrived("c", 3, T0 + 120_000),
    ])
    expect(held.shown).toEqual([])
    expect(held.held.map((arrival) => arrival.key)).toEqual(["b", "c"])
    expect(heldUntil(held)).toBe(T0 + BANNER_WINDOW_MS)

    const early = detectionBannerReducer(held, {
      type: "window-elapsed",
      at: T0 + BANNER_WINDOW_MS - 1,
    })
    expect(early.shown).toEqual([])

    const released = detectionBannerReducer(held, {
      type: "window-elapsed",
      at: T0 + BANNER_WINDOW_MS,
    })
    expect(released.shown.map((arrival) => arrival.key)).toEqual(["b", "c"])
    expect(released.held).toEqual([])
    expect(released.lastShownAt).toBe(T0 + BANNER_WINDOW_MS)
  })

  it("shows a single banner again once the window has passed", () => {
    const state = run([
      arrived("a", 2, T0),
      { type: "closed" },
      arrived("b", 1, T0 + BANNER_WINDOW_MS),
    ])
    expect(state.shown.map((arrival) => arrival.key)).toEqual(["b"])
  })

  it("remembers closed detections and never announces them twice", () => {
    const state = run([
      arrived("a", 2, T0),
      { type: "closed" },
      arrived("a", 2, T0 + 2 * BANNER_WINDOW_MS),
    ])
    expect(state.shown).toEqual([])
    expect(state.held).toEqual([])
  })

  it("drops a retired detection from the banner", () => {
    const state = run([
      arrived("a", 2, T0),
      arrived("b", 1, T0 + 1000),
      { type: "retired", key: "b" },
    ])
    expect(state.shown.map((arrival) => arrival.key)).toEqual(["a"])
  })
})
