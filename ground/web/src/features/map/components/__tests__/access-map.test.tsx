import { beforeEach, describe, expect, it, vi } from "vitest"

import {
  createAccessObstruction,
  createCandidate,
} from "@/testing/data-generators"
import { resetDb } from "@/testing/mocks/handlers"
import { render, renderApp, screen, within } from "@/testing/test-utils"
import type { SiteCollection } from "@/types/api"

import { LEGEND_COLLAPSED_STORAGE_KEY } from "../../hooks/use-legend-collapsed"
import { MapLegend } from "../map-legend"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)

const APP_TIMEOUT_MS = 5000

const DEMO_SITES: SiteCollection = {
  type: "FeatureCollection",
  features: [
    {
      type: "Feature",
      id: "site-a",
      geometry: { type: "Point", coordinates: [31.1241, 50.4523] },
      properties: {
        site_id: "site-a",
        name: "Aid delivery point A (demo)",
        kind: "aid_delivery",
        weight: 1,
        source: "demo:designated-sites-demo",
      },
    },
  ],
}

beforeEach(() => {
  localStorage.removeItem(LEGEND_COLLAPSED_STORAGE_KEY)
  resetDb({
    candidates: [
      createCandidate({
        rank: 1,
        candidate_key: "55555555-5555-4555-8555-555555555555",
        centroid: [31.1229, 50.4512],
        sensors: ["thermal-ground"],
        evidence: [createAccessObstruction()],
        passability: "not_passable",
      }),
    ],
    sites: DEMO_SITES,
  })
})

describe("map-legend access key", () => {
  it("lists the graded access states and the designated site symbol", () => {
    render(<MapLegend resolution={7} showHeat={false} />)
    const access = screen.getByRole("list", { name: "Access route" })
    expect(
      within(access)
        .getAllByRole("listitem")
        .map((item) => item.textContent)
    ).toEqual([
      "Passable",
      "Passable with difficulties",
      "Not passable",
      "Not assessed",
    ])
    expect(
      within(screen.getByRole("list", { name: "Sites" })).getByText(
        "Designated site"
      )
    ).toBeInTheDocument()
  })
})

describe("situation-map access", () => {
  it("badges the marker with the passability and names it for screen readers", async () => {
    renderApp()
    const marker = await screen.findByRole(
      "button",
      { name: "Detection #01, To review, access not passable" },
      { timeout: APP_TIMEOUT_MS }
    )
    const badge = marker
      .closest("[data-marker]")
      ?.querySelector('[data-testid="access-badge"] path')
    expect(badge).toHaveClass("stroke-map-confirmed")
  })

  it("shows designated sites with their names and a civilian symbol", async () => {
    renderApp()
    const site = await screen.findByRole(
      "img",
      { name: "Designated aid delivery site Aid delivery point A (demo)" },
      { timeout: APP_TIMEOUT_MS }
    )
    expect(site).toHaveTextContent("Aid delivery point A (demo)")
    expect(site.querySelector("rect")).not.toBeNull()
  })
})
