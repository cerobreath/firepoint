import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { createDevice, createFeed } from "@/testing/data-generators"
import { installFakeEventSource } from "@/testing/mocks/event-source"
import { db, entraViewer, resetDb } from "@/testing/mocks/handlers"
import { renderApp, screen, waitFor, within } from "@/testing/test-utils"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)

const NOW = Date.parse("2026-11-28T15:02:41.000Z")
const HOUR_MS = 3_600_000

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(NOW)
  installFakeEventSource()
  resetDb()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const COLD_ROUTE_TIMEOUT = { timeout: 5000 }

const section = (name: string) =>
  screen.findByRole("region", { name }, COLD_ROUTE_TIMEOUT)

const feedRows = async () => {
  const feeds = await screen.findByRole(
    "list",
    { name: "Satellite feeds" },
    COLD_ROUTE_TIMEOUT
  )
  await waitFor(() =>
    expect(within(feeds).getAllByRole("listitem").length).toBeGreaterThan(0)
  )
  return within(feeds).getAllByRole("listitem")
}

const nodeTile = async (label: string) =>
  within(
    await screen.findByRole(
      "list",
      { name: "Ground nodes" },
      COLD_ROUTE_TIMEOUT
    )
  ).getByRole("listitem", { name: label })

describe("sensors-page: satellite-feeds, sensor-glyph, sensors-section", () => {
  it("lists each feed with its absolute last observation and state", async () => {
    renderApp("/sensors")
    const [radar, optical, thermal] = await feedRows()
    expect(radar).toHaveTextContent("Sentinel-1 radar28 Nov 05:02 UTC, OK")
    expect(optical).toHaveTextContent("Sentinel-2 optical28 Nov 03:02 UTC, OK")
    expect(thermal).toHaveTextContent(
      "Sentinel-3 thermal25 Nov 15:02 UTC, Overdue"
    )
    expect(within(thermal).getByText("25 Nov 15:02 UTC")).toHaveClass(
      "text-stale-label"
    )
  })

  it("says None yet for a feed that has never been seen", async () => {
    resetDb({
      feeds: [
        createFeed({ sensor: "sentinel-1" }),
        createFeed({
          sensor: "sentinel-2",
          state: "unknown",
          last_observed_at: null,
          observations_in_window: 0,
        }),
      ],
    })
    renderApp("/sensors")
    const [radar, optical] = await feedRows()
    expect(radar).toHaveTextContent(/, OK$/)
    expect(optical).toHaveTextContent("Sentinel-2 opticalNone yet, Unknown")
  })

  it("does not repeat relative feed ages from the global bar", async () => {
    resetDb({
      feeds: [
        createFeed({
          sensor: "sentinel-1",
          last_observed_at: new Date(NOW - 10 * HOUR_MS).toISOString(),
        }),
      ],
    })
    renderApp("/sensors")
    const [radar] = await feedRows()
    expect(radar).toHaveTextContent("28 Nov 05:02 UTC")
    expect(radar).not.toHaveTextContent("10 h")
  })
})

describe("sensors-page: node-tiles", () => {
  it("shows report age, frame rate, queue and 24 h flags for an online node", async () => {
    renderApp("/sensors")
    const tile = await nodeTile("Bench rig, Chernihiv")
    expect(tile).toHaveTextContent("fp-edge-01")
    expect(tile).toHaveTextContent("Last report4 s")
    expect(tile).toHaveTextContent("Frame rate8.7 fps")
    expect(tile).toHaveTextContent("Queue0")
    expect(tile).toHaveTextContent("Flagged, 24 h12")
    expect(
      await screen.findByText("1 of 1 live", {}, COLD_ROUTE_TIMEOUT)
    ).toBeInTheDocument()
  })

  it("falls back to the last evidence time when the node never sent a heartbeat", async () => {
    resetDb({
      devices: [
        createDevice({
          label: "Roof mast",
          last_heartbeat_at: null,
          heartbeat_age_s: null,
          last_seen_at: new Date(NOW - 14 * 60_000).toISOString(),
          evidence_24h: 1,
        }),
      ],
    })
    renderApp("/sensors")
    const tile = await nodeTile("Roof mast")
    expect(tile).toHaveTextContent("Last report14 min")
    expect(tile).toHaveTextContent("Flagged, 24 h1")
  })

  it("marks an offline node and its silent report age", async () => {
    resetDb({
      devices: [createDevice({ label: "Roof mast", state: "offline" })],
    })
    renderApp("/sensors")
    const tile = await nodeTile("Roof mast")
    expect(await within(tile).findByText(/^Offline/)).toBeInTheDocument()
    expect(within(tile).getByText("Last report").nextSibling).toHaveClass(
      "text-stale-label"
    )
  })

  it("writes Revoked as text and shows no picture", async () => {
    resetDb({
      devices: [createDevice({ label: "Roof mast", state: "revoked" })],
    })
    renderApp("/sensors")
    const tile = await nodeTile("Roof mast")
    expect(tile).toHaveTextContent("Revoked")
    expect(within(tile).queryByRole("img")).not.toBeInTheDocument()
  })

  it("keeps diagnostics from a viewer", async () => {
    renderApp("/sensors", { as: "nobody" })
    db.session = entraViewer
    const tile = await nodeTile("Bench rig, Chernihiv")
    await waitFor(() =>
      expect(within(tile).queryByText("Frame rate")).not.toBeInTheDocument()
    )
    expect(tile).toHaveTextContent("Last report4 s")
  })

  it("says so when no node is registered", async () => {
    resetDb({ devices: [] })
    renderApp("/sensors")
    expect(
      await screen.findByText("No ground nodes registered.")
    ).toBeInTheDocument()
  })
})

describe("sensors-page: pipeline-status", () => {
  const pipelineValue = async (label: string) => {
    const pipeline = await section("Pipeline")
    return within(pipeline).getByText(label).nextElementSibling
  }

  it("reads readiness checks and stats counters", async () => {
    renderApp("/sensors")
    await waitFor(async () =>
      expect(await pipelineValue("Database")).toHaveTextContent("OK")
    )
    expect(await pipelineValue("Storage")).toHaveTextContent("OK")
    expect(await pipelineValue("Message bus")).toHaveTextContent("OK")
    await waitFor(async () =>
      expect(await pipelineValue("Rejected inputs")).toHaveTextContent("3")
    )
    expect(await pipelineValue("Queued events")).toHaveTextContent("0")
  })

  it("flags failing checks with text when readiness answers 503", async () => {
    resetDb({
      readiness: {
        ok: false,
        checks: {
          postgres: "ok",
          s3: "error: TimeoutError",
          nats: "disconnected",
        },
      },
    })
    renderApp("/sensors")
    await waitFor(async () =>
      expect(await pipelineValue("Storage")).toHaveTextContent("Error")
    )
    expect(await pipelineValue("Database")).toHaveTextContent("OK")
    expect(await pipelineValue("Message bus")).toHaveTextContent("Disconnected")
  })
})

describe("sensors-page: coverage-timeline", () => {
  it("draws a lane per satellite and node and marks an overdue feed as silent", async () => {
    renderApp("/sensors")
    const coverage = await section("Last 7 days")
    for (const lane of ["Sentinel-1", "Sentinel-2", "Sentinel-3", "fp-edge-01"])
      expect(await within(coverage).findByText(lane)).toBeInTheDocument()
    await waitFor(() =>
      expect(within(coverage).getAllByTitle("Silent")).toHaveLength(1)
    )
  })

  it("marks an offline node as silent since its last report", async () => {
    resetDb({
      devices: [
        createDevice({
          label: "Roof mast",
          state: "offline",
          last_heartbeat_at: new Date(NOW - 3 * HOUR_MS).toISOString(),
        }),
      ],
      feeds: [createFeed({ sensor: "sentinel-1" })],
    })
    renderApp("/sensors")
    const coverage = await section("Last 7 days")
    await waitFor(() =>
      expect(within(coverage).getAllByTitle("Silent")).toHaveLength(1)
    )
  })
})
