import userEvent from "@testing-library/user-event"
import { delay, http, HttpResponse } from "msw"
import { act } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  FakeEventSource,
  installFakeEventSource,
} from "@/testing/mocks/event-source"
import { resetDb } from "@/testing/mocks/handlers"
import { candidateKeyOf } from "@/testing/mocks/kyiv-fixtures"
import { mapCalls } from "@/testing/mocks/maplibre"
import { server } from "@/testing/mocks/server"
import { renderApp, screen, waitFor, within } from "@/testing/test-utils"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)

const SITE_A = candidateKeyOf("7110cd64", 1)

beforeEach(() => {
  resetDb()
  mapCalls.length = 0
})

const queue = () => screen.findByRole("list", { name: "Detection queue" })

const rows = async () => within(await queue()).getAllByRole("button")

const searchOf = (router: ReturnType<typeof renderApp>["router"]) =>
  new URLSearchParams(router.state.location.search)

const rankOf = (router: ReturnType<typeof renderApp>["router"]) =>
  searchOf(router).get("candidate")

describe("map workspace golden path (queue-panel, queue-header, queue-tabs, queue-list, queue-row, sensor-glyphs)", () => {
  it("renders the 11 Kyiv detections in 8 rows with tab counts", async () => {
    renderApp()
    expect(await rows()).toHaveLength(8)
    expect(
      await screen.findByRole("tab", { name: "To review 11" })
    ).toHaveAttribute("data-state", "active")
    expect(screen.getByRole("tab", { name: "All 11" })).toBeInTheDocument()
    expect(screen.getByRole("tab", { name: "Confirmed 0" })).toBeInTheDocument()
    expect(screen.getByRole("tab", { name: "Rejected 0" })).toBeInTheDocument()
    const [first] = await rows()
    expect(first).toHaveTextContent("01")
    expect(first).toHaveTextContent("Energy site A (synthetic)")
    expect(first).toHaveTextContent("100")
    expect(first).toHaveTextContent("85–100")
    expect(screen.getByText("50.1349, 31.8726")).toBeInTheDocument()
    expect(
      screen.getByText("4 detections · ±1 km", { exact: false })
    ).toBeInTheDocument()
  })

  it("selects the top row first and moves the selection to a clicked row", async () => {
    const { router } = renderApp()
    await waitFor(() => expect(rankOf(router)).toBe(SITE_A))
    await waitFor(
      () =>
        expect(
          screen.getByRole("complementary", { name: "Detection detail" })
        ).toHaveTextContent("#01"),
      { timeout: 5000 }
    )
    const second = (await rows())[1]
    await userEvent.click(second)
    expect(rankOf(router)).toBe(candidateKeyOf("75fd8514", 2))
    expect(second).toHaveAttribute("aria-current", "true")
    await waitFor(() =>
      expect(
        screen.getByRole("complementary", { name: "Detection detail" })
      ).toHaveTextContent("#02")
    )
  })

  it("keeps a confirmed detection selected while its undo window runs", async () => {
    const { router } = renderApp()
    await waitFor(() => expect(rankOf(router)).toBe(SITE_A))
    const pane = () =>
      screen.getByRole("complementary", { name: "Detection detail" })
    await userEvent.click(
      await screen.findByRole("button", { name: "Confirm" }, { timeout: 5000 })
    )
    expect(
      await screen.findByRole("button", { name: "Undo" }, { timeout: 4000 })
    ).toBeInTheDocument()
    await waitFor(
      async () =>
        expect((await rows())[0]).not.toHaveTextContent(
          "Energy site A (synthetic)"
        ),
      { timeout: 4000 }
    )
    expect(rankOf(router)).toBe(SITE_A)
    expect(
      within(await queue()).queryByRole("button", { current: true })
    ).toBeNull()
    expect(pane()).toHaveTextContent("#01")
  }, 15_000)

  it("expands a site group and lists its four detections", async () => {
    renderApp()
    const group = (await rows())[5]
    expect(group).toHaveAttribute("aria-expanded", "false")
    await userEvent.click(group)
    expect(group).toHaveAttribute("aria-expanded", "true")
    expect(
      screen.getByRole("list", {
        name: "Transport site D (synthetic) detections",
      })
    ).toBeInTheDocument()
    expect(await rows()).toHaveLength(12)
  })

  it("moves the selection with the arrow keys and opens with Enter", async () => {
    const { router } = renderApp("/?pane=collapsed")
    await waitFor(
      async () =>
        expect((await rows())[0]).toHaveAttribute("aria-current", "true"),
      { timeout: 4000 }
    )
    await userEvent.keyboard("{ArrowDown}")
    expect(rankOf(router)).toBe(candidateKeyOf("75fd8514", 2))
    await userEvent.keyboard("{ArrowDown}")
    await userEvent.keyboard("{ArrowUp}")
    await userEvent.keyboard("{ArrowUp}")
    await userEvent.keyboard("{ArrowUp}")
    expect(rankOf(router)).toBe(SITE_A)
    const first = (await rows())[0]
    first.focus()
    await userEvent.keyboard("{Enter}")
    expect(searchOf(router).get("pane")).toBeNull()
  })

  it("keeps the collapsed panels in the URL", async () => {
    const { router } = renderApp()
    await userEvent.click(
      await screen.findByRole("button", { name: "Collapse detections" })
    )
    expect(searchOf(router).get("queue")).toBe("collapsed")
    expect(screen.getByText("to review")).toBeInTheDocument()
    expect(screen.queryByRole("list", { name: "Detection queue" })).toBeNull()
    await userEvent.click(
      screen.getByRole("button", { name: "Collapse detail" })
    )
    expect(searchOf(router).get("pane")).toBe("collapsed")
    await userEvent.click(
      screen.getByRole("button", { name: "Expand detections" })
    )
    expect(searchOf(router).get("queue")).toBeNull()
    expect(await queue()).toBeInTheDocument()
  })

  it("restores both rails from a deep link", async () => {
    renderApp("/?queue=collapsed&pane=collapsed")
    expect(
      await screen.findByRole("button", { name: "Expand detections" })
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Expand detail" })
      ).toBeEnabled()
    )
    expect(await screen.findByText("01")).toBeInTheDocument()
  })

  it("switches tabs through the URL", async () => {
    const { router } = renderApp()
    await userEvent.click(
      await screen.findByRole("tab", { name: "Confirmed 0" })
    )
    expect(searchOf(router).get("filter")).toBe("confirmed")
    expect(
      await screen.findByText("No confirmed detections")
    ).toBeInTheDocument()
  })

  it("sorts by newest observation from the sort menu", async () => {
    const { router } = renderApp()
    await userEvent.click(
      await screen.findByRole("button", { name: "Sort by Score" })
    )
    await userEvent.click(
      await screen.findByRole("menuitemradio", { name: "Newest" })
    )
    expect(searchOf(router).get("sort")).toBe("newest")
    await waitFor(async () =>
      expect((await rows())[0]).toHaveTextContent("50.1349, 31.8726")
    )
  })
})

describe("queue search and states", () => {
  it("filters by the global search", async () => {
    renderApp("/?q=%2304")
    await waitFor(async () => expect(await rows()).toHaveLength(1))
    expect((await rows())[0]).toHaveTextContent("50.1349, 31.8726")
  })

  it("offers to clear a search that matches nothing", async () => {
    const { router } = renderApp("/?q=zzz")
    expect(
      await screen.findByText("No detections match these filters")
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }))
    expect(searchOf(router).get("q")).toBeNull()
    expect(await rows()).toHaveLength(8)
  })

  it("shows «Nothing to review» when the queue is empty", async () => {
    resetDb({ candidates: [] })
    renderApp()
    expect(await screen.findByText("Nothing to review")).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /Sort by/ })).toBeNull()
    expect(screen.getByRole("tab", { name: "To review 0" })).toBeInTheDocument()
  })

  it("shows skeleton rows only after a second of loading", async () => {
    server.use(
      http.get("*/api/v1/candidates", async () => {
        await delay("infinite")
        return HttpResponse.json({})
      })
    )
    renderApp()
    expect(
      await screen.findByRole("heading", { name: "Detections" })
    ).toBeInTheDocument()
    expect(
      screen.queryByRole("list", { name: "Loading detections" })
    ).toBeNull()
    expect(
      await screen.findByRole(
        "list",
        { name: "Loading detections" },
        { timeout: 2500 }
      )
    ).toBeInTheDocument()
  })
})

describe("situation map (situation-map, map-layer-control, map-legend, map-marker, map-status-bar, map-zoom-rail)", () => {
  it("fits the detections, merges site D and selects from a marker", async () => {
    const { router } = renderApp()
    expect(await screen.findByLabelText("Situation map")).toBeInTheDocument()
    await waitFor(() =>
      expect(mapCalls.some((c) => c.method === "fitBounds")).toBe(true)
    )
    const markers = await screen.findAllByRole("button", {
      name: /^Detection #/,
    })
    expect(markers).toHaveLength(8)
    const siteD = screen.getByRole("button", {
      name: "Detection #06 +3, To review",
    })
    await userEvent.click(siteD)
    expect(rankOf(router)).toBe(candidateKeyOf("6387b621", 6))
  })

  it("switches basemap and hides the probability layer", async () => {
    renderApp()
    const satellite = await screen.findByRole("radio", { name: "Satellite" })
    expect(satellite).toHaveAttribute("data-state", "on")
    await waitFor(() =>
      expect(mapCalls.some((c) => c.method === "addLayer")).toBe(true)
    )
    await userEvent.click(screen.getByRole("radio", { name: "Streets" }))
    expect(mapCalls).toContainEqual({
      method: "setLayoutProperty",
      args: ["streets:roads_major", "visibility", "visible"],
    })
    expect(mapCalls).toContainEqual({
      method: "setLayoutProperty",
      args: ["satellite:imagery-region", "visibility", "none"],
    })
    expect(screen.getByText("Protomaps © OpenStreetMap")).toBeInTheDocument()
    await userEvent.click(screen.getByRole("switch", { name: "Probability" }))
    expect(mapCalls).toContainEqual({
      method: "setLayoutProperty",
      args: ["heat-fill-r10", "visibility", "none"],
    })
  })

  it("shows the legend, zooms and locates the selected detection", async () => {
    renderApp()
    expect(
      await screen.findByText(/^Highest value in each .+ km² cell$/)
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Zoom in" }))
    expect(mapCalls.some((c) => c.method === "zoomIn")).toBe(true)
    const locate = screen.getByRole("button", {
      name: "Locate selected detection",
    })
    await waitFor(() => expect(locate).toBeEnabled())
    await userEvent.click(locate)
    expect(mapCalls.some((c) => c.method === "easeTo")).toBe(true)
    expect(screen.queryByRole("button", { name: "Legend" })).toBeNull()
  })

  it("centres on the operator's own position and marks it", async () => {
    const getCurrentPosition = vi.fn((success: PositionCallback) =>
      success({
        coords: { longitude: 31.2893, latitude: 51.4982, accuracy: 35 },
      } as GeolocationPosition)
    )
    vi.stubGlobal("navigator", {
      ...navigator,
      geolocation: { getCurrentPosition },
    })
    renderApp()
    const button = await screen.findByRole("button", {
      name: "Show my location",
    })
    await waitFor(() => expect(button).toBeEnabled())
    mapCalls.length = 0
    await userEvent.click(button)
    expect(getCurrentPosition).toHaveBeenCalled()
    await waitFor(() => expect(button).toHaveAttribute("aria-pressed", "true"))
    await waitFor(() =>
      expect(
        mapCalls.filter((c) => c.method === "easeTo").map((c) => c.args[0])
      ).toContainEqual(expect.objectContaining({ center: [31.2893, 51.4982] }))
    )
    expect(await screen.findByLabelText("Your location")).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it("places the ground node on the map and opens its live camera on click", async () => {
    const { router } = renderApp()
    const node = await screen.findByRole("button", {
      name: /^Ground node .+, open live camera$/,
    })
    await userEvent.click(node)
    await waitFor(() =>
      expect(router.state.location.pathname).toBe("/sensors/fp-edge-01/live")
    )
  })

  it("switches the cursor coordinates between DD and DMS (map-status-bar, coordinate-format-menu)", async () => {
    renderApp()
    const position = await screen.findByLabelText("Cursor position")
    await waitFor(() => expect(position).toHaveTextContent("50.3000, 30.6000"))
    await userEvent.click(
      screen.getByRole("button", { name: "Cursor coordinate format: DD" })
    )
    await userEvent.click(
      await screen.findByRole("menuitemradio", { name: "DMS" })
    )
    expect(position).toHaveTextContent("50°18′00″N 30°36′00″E")
  })

  describe("new detection pulse", () => {
    afterEach(() => {
      vi.unstubAllGlobals()
    })

    it("pulses the marker of a created detection once", async () => {
      installFakeEventSource()
      renderApp()
      const marker = await screen.findByRole("button", {
        name: "Detection #03, To review",
      })
      const holder = marker.closest("[data-marker]")
      expect(holder).not.toHaveAttribute("data-pulsing")
      act(() => {
        FakeEventSource.latest().open()
        FakeEventSource.latest().emit("candidate.updated", {
          candidate_key: candidateKeyOf("aa66f116", 3),
          change: "created",
        })
      })
      await waitFor(() =>
        expect(holder).toHaveAttribute("data-pulsing", "true")
      )
    })
  })
})
