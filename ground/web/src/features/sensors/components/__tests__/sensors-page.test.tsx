import userEvent from "@testing-library/user-event"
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
  const feeds = await section("Satellite feeds")
  await waitFor(() =>
    expect(within(feeds).getAllByRole("row").length).toBeGreaterThan(1)
  )
  return within(feeds).getAllByRole("row").slice(1)
}

const nodeRow = async (label: string) =>
  within(
    await screen.findByRole(
      "list",
      { name: "Ground nodes" },
      COLD_ROUTE_TIMEOUT
    )
  ).getByRole("listitem", { name: label })

describe("sensors-page: satellite-feeds, sensor-glyph", () => {
  it("lists each feed with an absolute last observation, count and state", async () => {
    renderApp("/sensors")
    const [radar, optical, thermal] = await feedRows()
    expect(radar).toHaveTextContent("Sentinel-1 radar28 Nov 05:02 UTC14OK")
    expect(optical).toHaveTextContent("Sentinel-2 optical28 Nov 03:02 UTC9OK")
    expect(thermal).toHaveTextContent(
      "Sentinel-3 thermal25 Nov 15:02 UTC13Overdue"
    )
    expect(
      screen.getByText(
        "Detections, not scenes: a quiet sky produces no observations."
      )
    ).toBeInTheDocument()
  })

  it("says Unknown for a feed that has never been seen", async () => {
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
    expect(radar).toHaveTextContent(/OK$/)
    expect(optical).toHaveTextContent("Sentinel-2 opticalNone yet0Unknown")
  })
})

describe("sensors-page: ground-nodes, sensors-section", () => {
  it("shows report age, 24 h detections and OK for an online node", async () => {
    renderApp("/sensors")
    const row = await nodeRow("Bench rig, Chernihiv")
    expect(row).toHaveTextContent("fp-edge-01")
    expect(row).toHaveTextContent("Last report4 s ago")
    expect(row).toHaveTextContent("12detections in 24 h")
    expect(row).toHaveTextContent("OK")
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
    const row = await nodeRow("Roof mast")
    expect(row).toHaveTextContent("Last report14 min ago")
    expect(row).toHaveTextContent("1detection in 24 h")
  })

  it.each([
    ["degraded", "Degraded"],
    ["offline", "Offline"],
    ["revoked", "Revoked"],
  ] as const)("writes the %s state as text", async (state, text) => {
    resetDb({ devices: [createDevice({ label: "Roof mast", state })] })
    renderApp("/sensors")
    expect(await nodeRow("Roof mast")).toHaveTextContent(text)
  })

  it("says so when no node is registered", async () => {
    resetDb({ devices: [] })
    renderApp("/sensors")
    expect(
      await screen.findByText("No ground nodes registered.")
    ).toBeInTheDocument()
  })
})

describe("sensors-page: node-diagnostics-pane", () => {
  it("opens the pane from the row, keeps the node in the URL and closes it again", async () => {
    const { router } = renderApp("/sensors")
    const row = await nodeRow("Bench rig, Chernihiv")
    await userEvent.click(
      within(row).getByRole("button", { name: "Show diagnostics" })
    )
    const pane = await screen.findByRole("complementary", {
      name: "Diagnostics for fp-edge-01",
    })
    expect(router.state.location.search).toBe("?node=fp-edge-01")
    expect(pane).toHaveTextContent("Frame rate8.7 fps")
    expect(pane).toHaveTextContent("Latency p95212 ms")
    expect(pane).toHaveTextContent("LinkUp")
    expect(pane).toHaveTextContent("Queue0 pending")
    expect(pane).toHaveTextContent("Camera moves2")
    expect(pane).toHaveTextContent("Active tracks1")
    expect(pane).toHaveTextContent("Repeats41")
    expect(pane).toHaveTextContent("Residual heat6")
    expect(pane).toHaveTextContent("Reflections3")
    expect(pane).toHaveTextContent("PositionFixed site, ±25 m")
    expect(pane).toHaveTextContent("From the node's heartbeat 4 s ago.")

    await userEvent.click(
      within(row).getByRole("button", { name: "Hide diagnostics" })
    )
    await waitFor(() => expect(router.state.location.search).toBe(""))
    await waitFor(() =>
      expect(screen.queryByRole("complementary")).not.toBeInTheDocument()
    )
  })

  it("restores the pane from the URL and closes it with the close button", async () => {
    const { router } = renderApp("/sensors?node=fp-edge-01")
    const pane = await screen.findByRole("complementary", {
      name: "Diagnostics for fp-edge-01",
    })
    await userEvent.click(
      within(pane).getByRole("button", { name: "Close diagnostics" })
    )
    await waitFor(() => expect(router.state.location.search).toBe(""))
  })

  it("closes the pane with Esc", async () => {
    const { router } = renderApp("/sensors?node=fp-edge-01")
    await screen.findByRole("complementary", {
      name: "Diagnostics for fp-edge-01",
    })
    await userEvent.keyboard("{Escape}")
    await waitFor(() => expect(router.state.location.search).toBe(""))
  })

  it("flags a down link", async () => {
    const [device] = db.devices
    resetDb({
      devices: [
        {
          ...device,
          status: device.status ? { ...device.status, link: "down" } : null,
        },
      ],
    })
    renderApp("/sensors?node=fp-edge-01")
    expect(
      await screen.findByRole("complementary", {
        name: "Diagnostics for fp-edge-01",
      })
    ).toHaveTextContent("LinkDown")
  })

  it("tells a viewer that diagnostics are for operators", async () => {
    renderApp("/sensors?node=fp-edge-01", { as: "nobody" })
    db.session = entraViewer
    const pane = await screen.findByRole("complementary", {
      name: "Diagnostics for fp-edge-01",
    })
    expect(
      await within(pane).findByText("Diagnostics are available to operators.")
    ).toBeInTheDocument()
    expect(within(pane).queryByText("Frame rate")).not.toBeInTheDocument()
  })

  it("says when an operator's node has not reported diagnostics", async () => {
    resetDb({ devices: [createDevice({ status: null })] })
    renderApp("/sensors?node=fp-edge-01")
    expect(
      await screen.findByText("This node has not reported diagnostics yet.")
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

describe("sensors-page: satellite-feeds age source", () => {
  it("does not repeat relative feed ages on the page", async () => {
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
