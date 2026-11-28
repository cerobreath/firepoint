import { beforeEach, describe, expect, it, vi } from "vitest"

import { resetDb } from "@/testing/mocks/handlers"
import { candidateKeyOf } from "@/testing/mocks/kyiv-fixtures"
import {
  render,
  renderApp,
  screen,
  waitFor,
  within,
} from "@/testing/test-utils"

import { MapLegend } from "../map-legend"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)

beforeEach(() => {
  resetDb()
})

describe("map-legend", () => {
  it("is 272 px wide with a 107 px sensor column that never wraps", () => {
    render(<MapLegend resolution={7} showHeat />)
    const legend = screen.getByRole("region", { name: "Map legend" })
    expect(legend).toHaveClass("w-[272px]")
    const sensors = screen.getByRole("list", { name: "Sensors" })
    expect(sensors).toHaveClass("min-w-[107px]", "shrink-0")
    expect(screen.getByRole("list", { name: "Status" })).toHaveClass(
      "min-w-0",
      "flex-1"
    )
    for (const row of within(legend)
      .getAllByRole("listitem")
      .filter((item) => item.closest("ul[aria-label]") !== null))
      expect(row).toHaveClass("whitespace-nowrap")
    expect(within(sensors).getByText("Ground sensor")).toBeInTheDocument()
  })

  it("draws each status symbol on a dark chip like the map markers", () => {
    render(<MapLegend resolution={7} showHeat={false} />)
    const status = screen.getByRole("list", { name: "Status" })
    const chips = within(status).getAllByTestId("status-key-chip")
    expect(chips).toHaveLength(3)
    for (const chip of chips)
      expect(chip).toHaveClass("size-3", "rounded-xs", "bg-map-halo")
    const sensors = screen.getByRole("list", { name: "Sensors" })
    expect(within(sensors).queryAllByTestId("status-key-chip")).toHaveLength(0)
  })
})

describe("situation-map overlays", () => {
  it("stacks the legend above the attribution, clear of the status bar", async () => {
    renderApp()
    const legend = await screen.findByRole("region", { name: "Map legend" })
    const stack = screen.getByTestId("map-bottom-right")
    expect(stack).toHaveClass("bottom-7", "flex-col", "gap-2")
    const attribution = stack.lastElementChild
    expect(attribution?.tagName).toBe("P")
    expect(attribution).toHaveClass("h-[18px]", "truncate")
    expect(stack.contains(legend)).toBe(true)
  })

  it("draws the selection reticle in the fixed map colour in both themes", async () => {
    renderApp(`/?candidate=${candidateKeyOf("7110cd64", 1)}`)
    const marker = await screen.findByRole("button", {
      name: "Detection #01, To review",
    })
    const holder = marker.closest("[data-marker]")
    await waitFor(() =>
      expect(holder?.querySelector("svg.stroke-map-reticle")).not.toBeNull()
    )
    expect(holder?.querySelector(".stroke-primary")).toBeNull()
  })
})
