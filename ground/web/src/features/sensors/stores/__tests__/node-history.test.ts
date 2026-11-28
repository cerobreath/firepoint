import { beforeEach, describe, expect, it } from "vitest"

import { createDevice } from "@/testing/data-generators"
import { kyivDevices } from "@/testing/mocks/kyiv-fixtures"

import { cameraMoves, linkSegments } from "../../utils/node-activity"
import {
  clearNodeHistory,
  HISTORY_WINDOW_MS,
  nodeSamples,
  recordDevices,
} from "../node-history"

const NOW = Date.parse("2026-11-28T15:02:00.000Z")
const [node] = kyivDevices(NOW)

const withStatus = (link: "up" | "down", moves: number) => ({
  ...node,
  status: node.status && { ...node.status, link, camera_moves: moves },
})

beforeEach(() => clearNodeHistory())

describe("node-history", () => {
  it("keeps 30 minutes of samples and drops older ones", () => {
    recordDevices([node], NOW - HISTORY_WINDOW_MS - 10_000)
    recordDevices([node], NOW - 60_000)
    recordDevices([node], NOW)
    expect(nodeSamples("fp-edge-01").map((sample) => sample.at)).toEqual([
      NOW - 60_000,
      NOW,
    ])
  })

  it("ignores a second recording of the same poll", () => {
    recordDevices([node], NOW)
    recordDevices([node], NOW + 500)
    expect(nodeSamples("fp-edge-01")).toHaveLength(1)
  })

  it("splits the link lane where the link goes down and leaves gaps unpainted", () => {
    recordDevices([withStatus("up", 2)], NOW)
    recordDevices([withStatus("up", 2)], NOW + 10_000)
    recordDevices([withStatus("down", 2)], NOW + 20_000)
    recordDevices([withStatus("up", 3)], NOW + 30_000)
    recordDevices([withStatus("up", 3)], NOW + 120_000)
    expect(linkSegments(nodeSamples("fp-edge-01"))).toEqual([
      { from: NOW, to: NOW + 20_000, up: true },
      { from: NOW + 20_000, to: NOW + 30_000, up: false },
    ])
    expect(cameraMoves(nodeSamples("fp-edge-01"))).toEqual([NOW + 30_000])
  })

  it("treats an offline node as down", () => {
    recordDevices([createDevice({ state: "offline" })], NOW)
    recordDevices([createDevice({ state: "offline" })], NOW + 10_000)
    expect(linkSegments(nodeSamples("fp-edge-01"))).toEqual([
      { from: NOW, to: NOW + 10_000, up: false },
    ])
  })
})
