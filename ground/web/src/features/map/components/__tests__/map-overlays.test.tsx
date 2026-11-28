import { beforeEach, describe, expect, it, vi } from "vitest"

import { resetDb } from "@/testing/mocks/handlers"
import { render, renderApp, screen, within } from "@/testing/test-utils"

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
})
