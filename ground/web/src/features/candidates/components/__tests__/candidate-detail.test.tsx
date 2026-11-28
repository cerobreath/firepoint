import userEvent from "@testing-library/user-event"
import { http, HttpResponse } from "msw"
import { beforeEach, describe, expect, it } from "vitest"

import { setOperatorToken } from "@/lib/auth"
import { createEvidence, syntheticCandidates } from "@/testing/data-generators"
import { db, resetDb } from "@/testing/mocks/handlers"
import { server } from "@/testing/mocks/server"
import { renderWithProviders, screen, waitFor } from "@/testing/test-utils"

import { CandidateDetail } from "../candidate-detail"

const KEY = "11111111-1111-4111-8111-111111111111"

beforeEach(() => {
  resetDb({ candidates: syntheticCandidates() })
  setOperatorToken(null)
})

describe("candidate-detail", () => {
  it("shows rationale, Monte Carlo robustness and evidence", async () => {
    renderWithProviders(
      <CandidateDetail candidateKey={KEY} canReview={false} />
    )
    expect(
      await screen.findByText(/sentinel-2: max confidence 0.70/)
    ).toBeInTheDocument()
    expect(screen.getByText("Monte Carlo robustness")).toBeInTheDocument()
    expect(
      screen.getByRole("progressbar", { name: "top-10 rate" })
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Sentinel-2 optical · burn scar/)
    ).toBeInTheDocument()
  })

  it("collapses repeated alerts of one thermal camera into one row", async () => {
    db.candidates[0].properties.evidence = [
      createEvidence(),
      ...Array.from({ length: 5 }, (_, i) =>
        createEvidence({
          sensor: "thermal-ground",
          kind: "thermal_anomaly",
          device_id: "fp-edge-01",
          observed_at: `2026-11-27T23:1${i}:00+00:00`,
        })
      ),
    ]
    renderWithProviders(
      <CandidateDetail candidateKey={KEY} canReview={false} />
    )
    expect(await screen.findByText("×5")).toBeInTheDocument()
    expect(screen.getAllByText(/Thermal node · thermal anomaly/)).toHaveLength(
      1
    )
  })

  it("keeps review controls disabled without an operator", async () => {
    renderWithProviders(
      <CandidateDetail candidateKey={KEY} canReview={false} />
    )
    for (const name of ["Confirm", "Reject"])
      expect(await screen.findByRole("button", { name })).toBeDisabled()
    expect(screen.getByLabelText("Note for the field team")).toBeDisabled()
  })

  it("confirms with the loaded revision and the operator's note", async () => {
    setOperatorToken(db.operatorToken)
    let body: unknown
    server.events.on("request:start", async ({ request }) => {
      if (request.method === "POST") body = await request.clone().json()
    })
    renderWithProviders(<CandidateDetail candidateKey={KEY} canReview />)
    await userEvent.type(
      await screen.findByLabelText("Note for the field team"),
      "crew dispatched"
    )
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }))
    expect(
      await screen.findByText("Candidate marked confirmed")
    ).toBeInTheDocument()
    expect(body).toEqual({
      status: "confirmed",
      note: "crew dispatched",
      expected_revision: 2,
    })
    await waitFor(() =>
      expect(db.candidates[0].properties.status).toBe("confirmed")
    )
    server.events.removeAllListeners()
  })

  it("tells the operator when someone else reviewed it first (409)", async () => {
    setOperatorToken(db.operatorToken)
    server.use(
      http.post("*/api/v1/candidates/:key/review", () =>
        HttpResponse.json({ detail: "revision changed" }, { status: 409 })
      )
    )
    renderWithProviders(<CandidateDetail candidateKey={KEY} canReview />)
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }))
    expect(
      await screen.findByText(/Someone reviewed this candidate meanwhile/)
    ).toBeInTheDocument()
  })

  it("survives a candidate that disappeared (merged)", async () => {
    renderWithProviders(
      <CandidateDetail
        candidateKey="99999999-9999-4999-8999-999999999999"
        canReview={false}
      />
    )
    expect(await screen.findByText("Candidate unavailable")).toBeInTheDocument()
  })
})
