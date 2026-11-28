import userEvent from "@testing-library/user-event"
import { http, HttpResponse } from "msw"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { syntheticCandidates } from "@/testing/data-generators"
import { resetDb } from "@/testing/mocks/handlers"
import { server } from "@/testing/mocks/server"
import { renderWithProviders, screen, within } from "@/testing/test-utils"

import { CandidateQueue } from "../candidate-queue"

beforeEach(() => resetDb({ candidates: syntheticCandidates() }))

const setup = (
  filter: "pending_review" | "all" | "rejected" = "pending_review"
) => {
  const onSelect = vi.fn()
  const onFilterChange = vi.fn()
  renderWithProviders(
    <CandidateQueue
      filter={filter}
      selectedKey={null}
      onSelect={onSelect}
      onFilterChange={onFilterChange}
    />
  )
  return { onSelect, onFilterChange }
}

describe("candidate-queue", () => {
  it("lists candidates in rank order with sensors and Monte Carlo robustness", async () => {
    setup()
    const queue = await screen.findByLabelText("Inspection queue")
    const rows = within(queue).getAllByRole("button")
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent("1")
    expect(within(rows[0]).getByText("Thermal")).toBeInTheDocument()
    expect(within(rows[0]).getByText("top10 98%")).toBeInTheDocument()
    expect(within(rows[1]).getByText("top10 5%")).toBeInTheDocument()
  })

  it("selects a candidate", async () => {
    const { onSelect } = setup()
    const [, second] = within(
      await screen.findByLabelText("Inspection queue")
    ).getAllByRole("button")
    await userEvent.click(second)
    expect(onSelect).toHaveBeenCalledWith(
      "22222222-2222-4222-8222-222222222222"
    )
  })

  it("switches the status filter through shadcn Tabs", async () => {
    const { onFilterChange } = setup()
    await userEvent.click(screen.getByRole("tab", { name: "Rejected" }))
    expect(onFilterChange).toHaveBeenCalledWith("rejected")
  })

  it("shows an empty state", async () => {
    server.use(
      http.get("*/api/v1/candidates", () =>
        HttpResponse.json({ type: "FeatureCollection", features: [] })
      )
    )
    setup("rejected")
    expect(await screen.findByText("No candidates")).toBeInTheDocument()
  })

  it("rejects a malformed server response instead of rendering garbage", async () => {
    server.use(
      http.get("*/api/v1/candidates", () =>
        HttpResponse.json({ type: "FeatureCollection", features: [{ id: 1 }] })
      )
    )
    setup()
    await screen.findByText("No candidates")
  })
})
