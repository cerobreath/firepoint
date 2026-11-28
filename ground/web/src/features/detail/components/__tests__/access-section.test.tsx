import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { setOperatorToken } from "@/lib/auth"
import {
  createAccessObstruction,
  createCandidate,
  createEvidence,
} from "@/testing/data-generators"
import {
  db,
  entraOperator,
  entraViewer,
  resetDb,
} from "@/testing/mocks/handlers"
import {
  renderWithProviders,
  screen,
  waitFor,
  within,
} from "@/testing/test-utils"
import type { CandidateDetail } from "@/types/api"

import { DetailPane } from "../detail-pane"

const OBSTRUCTED_KEY = "33333333-3333-4333-8333-333333333333"
const THERMAL_ONLY_KEY = "44444444-4444-4444-8444-444444444444"

const obstructed = (withSatellite = false): CandidateDetail =>
  createCandidate({
    candidate_key: OBSTRUCTED_KEY,
    rank: 1,
    sensors: withSatellite
      ? ["sentinel-2", "thermal-ground"]
      : ["thermal-ground"],
    nearest_site: {
      name: "Aid delivery point A (demo)",
      kind: "aid_delivery",
      distance_m: 180,
      source: "demo:designated-sites-demo",
    },
    evidence: withSatellite
      ? [createEvidence(), createAccessObstruction()]
      : [createAccessObstruction()],
  })

const thermalOnly = (): CandidateDetail =>
  createCandidate({
    candidate_key: THERMAL_ONLY_KEY,
    rank: 2,
    evidence: [createEvidence()],
  })

const passabilityBodies = async () =>
  Promise.all(
    db.requests
      .filter((request) => request.url.endsWith("/passability"))
      .map((request) => request.clone().json())
  )

function renderPane(candidateKey: string) {
  renderWithProviders(
    <DetailPane
      candidateKey={candidateKey}
      collapsed={false}
      onCollapsedChange={vi.fn()}
      onSelectCandidate={vi.fn()}
    />
  )
}

const accessSection = async () =>
  screen.findByRole("region", { name: "Access route" })

beforeEach(() => {
  resetDb({ candidates: [obstructed(), thermalOnly()] })
  setOperatorToken(null)
  db.session = entraOperator
})

describe("access-section", () => {
  it("summarises the obstruction with corridor, static time and the linked site", async () => {
    renderPane(OBSTRUCTED_KEY)
    const section = await accessSection()
    expect(
      within(section).getByText(
        "Access obstruction · North gate driveway · static 34 s"
      )
    ).toBeInTheDocument()
    expect(
      within(section).getByText("Serves Aid delivery point A (demo)")
    ).toBeInTheDocument()
    expect(within(section).getByText("Not assessed")).toBeInTheDocument()
    expect(
      within(section).queryByText(/Satellite change/)
    ).not.toBeInTheDocument()
  })

  it("lists the evidence with position source badge and the relative-only note", async () => {
    renderPane(OBSTRUCTED_KEY)
    await accessSection()
    await userEvent.click(screen.getByRole("button", { name: "Show list" }))
    const list = await screen.findByRole("list", { name: "Evidence list" })
    expect(within(list).getByText("Access obstruction")).toBeInTheDocument()
    expect(within(list).getByText("North gate driveway")).toBeInTheDocument()
    expect(within(list).getByText("Static 34 s")).toBeInTheDocument()
    expect(
      within(list).getByLabelText("Position source: fixed-site")
    ).toBeInTheDocument()
    expect(
      within(list).getByText(
        "Position is relative to the camera, not surveyed."
      )
    ).toBeInTheDocument()
    expect(within(list).getByText(/· 180 m/)).toBeInTheDocument()
  })

  it("only adds context wording for satellite evidence, never a blocked claim", async () => {
    resetDb({ candidates: [obstructed(true)] })
    db.session = entraOperator
    renderPane(OBSTRUCTED_KEY)
    const section = await accessSection()
    expect(
      within(section).getByText(
        "Satellite change near this corridor. Context only: satellites cannot show whether the route is passable."
      )
    ).toBeInTheDocument()
    expect(within(section).queryByText(/blocked/i)).not.toBeInTheDocument()
  })

  it("records a graded passability with the note through the audited endpoint and undo restores it", async () => {
    renderPane(OBSTRUCTED_KEY)
    const section = await accessSection()
    const group = within(section).getByRole("radiogroup", {
      name: "Passability",
    })
    expect(within(group).getAllByRole("radio")).toHaveLength(3)
    await userEvent.type(
      within(section).getByRole("textbox", { name: "Access note" }),
      "parked truck across the gate"
    )
    await userEvent.click(
      within(group).getByRole("radio", { name: "Not passable" })
    )
    expect(await screen.findByText("Marked not passable")).toBeInTheDocument()
    await waitFor(() =>
      expect(db.candidates[0].properties.passability).toBe("not_passable")
    )
    expect(db.audit.at(-1)).toMatchObject({
      event_type: "passability",
      from_status: "unassessed",
      to_status: "not_passable",
      note: "parked truck across the gate",
      actor: entraOperator.name,
    })
    await userEvent.click(screen.getByRole("button", { name: "Undo" }))
    await waitFor(() =>
      expect(db.candidates[0].properties.passability).toBeNull()
    )
    expect(await passabilityBodies()).toEqual([
      {
        passability: "not_passable",
        note: "parked truck across the gate",
        expected_revision: 2,
      },
      { passability: null, note: "Undo", expected_revision: 3 },
    ])
  })

  it("is operated with the keyboard alone", async () => {
    renderPane(OBSTRUCTED_KEY)
    const section = await accessSection()
    const passable = within(section).getByRole("radio", { name: "Passable" })
    passable.focus()
    await userEvent.keyboard("{ArrowRight}")
    const difficult = within(section).getByRole("radio", {
      name: "Passable with difficulties",
    })
    expect(difficult).toHaveFocus()
    await userEvent.keyboard(" ")
    await waitFor(() =>
      expect(db.candidates[0].properties.passability).toBe(
        "passable_with_difficulties"
      )
    )
  })

  it("shows a conflict instead of overwriting when someone changed the detection", async () => {
    renderPane(OBSTRUCTED_KEY)
    const section = await accessSection()
    db.candidates[0].properties.revision += 1
    await userEvent.click(
      within(section).getByRole("radio", { name: "Passable" })
    )
    expect(
      await screen.findByText(
        "This detection changed while you were reviewing."
      )
    ).toBeInTheDocument()
    expect(db.candidates[0].properties.passability ?? null).toBeNull()
  })

  it("is read-only for viewers", async () => {
    db.session = entraViewer
    renderPane(OBSTRUCTED_KEY)
    const section = await accessSection()
    expect(within(section).queryByRole("radiogroup")).not.toBeInTheDocument()
    expect(within(section).getByText("Not assessed")).toBeInTheDocument()
  })

  it("does not render for detections without an access obstruction", async () => {
    renderPane(THERMAL_ONLY_KEY)
    expect(
      await screen.findByRole("region", { name: "Evidence" })
    ).toBeInTheDocument()
    expect(
      screen.queryByRole("region", { name: "Access route" })
    ).not.toBeInTheDocument()
  })
})
