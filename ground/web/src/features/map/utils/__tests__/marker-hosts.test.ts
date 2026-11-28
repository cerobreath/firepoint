import * as maplibregl from "maplibre-gl"
import { describe, expect, it, vi } from "vitest"

import { MarkerHosts } from "../marker-hosts"

vi.mock("maplibre-gl", async () => {
  const { createMaplibreMock } = await import("@/testing/mocks/maplibre")
  return createMaplibreMock()
})

const map = () => new maplibregl.Map({ container: document.createElement("div") })

describe("MarkerHosts", () => {
  it("re-attaches the same elements after the map is recreated", () => {
    const hosts = new MarkerHosts()
    const element = hosts.elementFor("a")
    hosts.place(map(), [{ key: "a", lngLat: [30, 50], raised: false }])
    expect(element.isConnected).toBe(true)
    hosts.detach()
    expect(element.isConnected).toBe(false)
    hosts.place(map(), [{ key: "a", lngLat: [30, 50], raised: true }])
    expect(element.isConnected).toBe(true)
    expect(element.style.zIndex).toBe("2")
  })

  it("drops hosts for clusters that disappeared", () => {
    const hosts = new MarkerHosts()
    const gone = hosts.elementFor("gone")
    const instance = map()
    hosts.place(instance, [{ key: "gone", lngLat: [30, 50], raised: false }])
    hosts.place(instance, [])
    expect(gone.isConnected).toBe(false)
    expect(hosts.elementFor("gone")).not.toBe(gone)
  })
})

describe("MarkerHosts across map instances", () => {
  it("moves markers to a new map even when the old one was never detached", () => {
    const hosts = new MarkerHosts()
    const element = hosts.elementFor("a")
    hosts.place(map(), [{ key: "a", lngLat: [30, 50], raised: false }])
    element.remove()
    hosts.place(map(), [{ key: "a", lngLat: [30, 50], raised: false }])
    expect(element.isConnected).toBe(true)
  })
})
