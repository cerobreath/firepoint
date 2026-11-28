import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { createDevice, syntheticCandidates } from "@/testing/data-generators"
import { resetDb } from "@/testing/mocks/handlers"
import { mapCalls } from "@/testing/mocks/maplibre"
import { renderApp, screen, waitFor, within } from "@/testing/test-utils"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)

beforeEach(() => {
  resetDb({
    candidates: syntheticCandidates(),
    devices: [createDevice()],
  })
  mapCalls.length = 0
})

describe("dashboard route (stats-summary, device-status, situation-map)", () => {
  it("stats-summary and device-status show the ground station state", async () => {
    renderApp()
    const stats = await screen.findByLabelText("Queue statistics")
    expect(stats).toHaveTextContent("2 candidates")
    expect(stats).toHaveTextContent("2 pending")
    expect(await screen.findByText("fp-edge-01 · alerting")).toBeInTheDocument()
  })

  it("situation-map gets the queue, fits it and offers shadcn layer controls", async () => {
    renderApp()
    expect(await screen.findByLabelText("Situation map")).toBeInTheDocument()
    expect(screen.getByRole("radio", { name: "Sentinel-2" })).toHaveAttribute(
      "data-state",
      "on"
    )
    await waitFor(() =>
      expect(mapCalls.some((c) => c.method === "fitBounds")).toBe(true)
    )
    await userEvent.click(screen.getByRole("switch"))
    expect(mapCalls).toContainEqual({
      method: "setLayoutProperty",
      args: ["surface-fill", "visibility", "none"],
    })
  })

  it("selecting a candidate puts it in the URL and opens its detail", async () => {
    const { router } = renderApp()
    const [first] = within(
      await screen.findByLabelText("Inspection queue")
    ).getAllByRole("button")
    await userEvent.click(first)
    expect(router.state.location.search).toContain(
      "candidate=11111111-1111-4111-8111-111111111111"
    )
    expect(await screen.findByLabelText("Candidate detail")).toBeInTheDocument()
    await waitFor(() =>
      expect(mapCalls.some((c) => c.method === "flyTo")).toBe(true)
    )
  })

  it("deep link opens the candidate directly", async () => {
    renderApp("/?filter=all&candidate=22222222-2222-4222-8222-222222222222")
    expect(await screen.findByLabelText("Candidate detail")).toHaveTextContent(
      "#2"
    )
    expect(screen.getByRole("tab", { name: "All" })).toHaveAttribute(
      "data-state",
      "active"
    )
  })

  it("unknown paths render the not-found route", async () => {
    renderApp("/nope")
    expect(await screen.findByText("Not found")).toBeInTheDocument()
  })
})
