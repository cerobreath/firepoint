import { act } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { delay, http } from "msw"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { setOperatorToken } from "@/lib/auth"
import { UNDO_WINDOW_MS } from "@/lib/motion"
import {
  createEvidence,
  createThermalEvidence,
} from "@/testing/data-generators"
import {
  db,
  entraOperator,
  entraViewer,
  resetDb,
} from "@/testing/mocks/handlers"
import { MERGED_CANDIDATE_KEY } from "@/testing/mocks/kyiv-fixtures"
import { server } from "@/testing/mocks/server"
import {
  fireEvent,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from "@/testing/test-utils"
import type { CandidateDetail, ReviewStatus } from "@/types/api"

import { DetailPane, SKELETON_DELAY_MS } from "../detail-pane"

const candidateOfRank = (rank: number): CandidateDetail => {
  const candidate = db.candidates.find(
    (c) => c.properties.rank === rank && c.properties.active
  )
  if (!candidate) throw new Error(`no candidate #${rank}`)
  return candidate
}

const decide = (
  rank: number,
  to: ReviewStatus,
  actor: string,
  note: string | null = null
) => {
  const props = candidateOfRank(rank).properties
  props.reviews.push({
    from_status: props.status,
    to_status: to,
    actor,
    note,
    at: new Date().toISOString(),
  })
  props.status = to
  props.revision += 1
}

const reviewBodies = async () =>
  Promise.all(db.requests.map((request) => request.clone().json()))

function renderPane(
  rank: number | string,
  { collapsed = false }: { collapsed?: boolean } = {}
) {
  const onSelectCandidate = vi.fn()
  const onCollapsedChange = vi.fn()
  const candidateKey =
    typeof rank === "string" ? rank : candidateOfRank(rank).id
  renderWithProviders(
    <DetailPane
      candidateKey={candidateKey}
      collapsed={collapsed}
      onCollapsedChange={onCollapsedChange}
      onSelectCandidate={onSelectCandidate}
    />
  )
  return { candidateKey, onSelectCandidate, onCollapsedChange }
}

beforeEach(() => {
  resetDb()
  setOperatorToken(null)
  db.session = entraOperator
})

afterEach(() => {
  vi.useRealTimers()
})

describe("DetailPane pending (detail-header, status-line, spec-grid, evidence-section, evidence-swimlane, evidence-list, glyphs)", () => {
  it("renders header, why ranked, spec grid, evidence and actions from data", async () => {
    renderPane(1)
    expect(
      await screen.findByRole("heading", { name: "Energy site A (synthetic)" })
    ).toBeInTheDocument()
    expect(screen.getByText("#01")).toBeInTheDocument()
    expect(screen.getByLabelText("Status")).toHaveTextContent("To review")
    const why = screen.getByRole("region", { name: "Why ranked" })
    expect(
      within(why).getByText("Three sensors agree in time and place.")
    ).toBeInTheDocument()
    expect(
      within(why).getByText("Energy site at the detection point.")
    ).toBeInTheDocument()
    expect(screen.getByText("100")).toBeInTheDocument()
    expect(screen.getByText("80% range 85–100")).toBeInTheDocument()
    expect(screen.getByText("100%")).toBeInTheDocument()
    expect(screen.getByText("49.7412, 30.6873")).toBeInTheDocument()
    expect(screen.getByText("±15 m")).toBeInTheDocument()
    const evidence = screen.getByRole("region", { name: "Evidence" })
    expect(within(evidence).getByText("6")).toBeInTheDocument()
    for (const lane of ["Radar", "Optical", "Thermal"])
      expect(
        within(evidence).getByRole("list", { name: `${lane} observations` })
      ).toBeInTheDocument()
    expect(
      within(evidence).queryByRole("list", { name: "Ground observations" })
    ).not.toBeInTheDocument()
    expect(await screen.findByRole("button", { name: "Confirm" })).toBeEnabled()
    expect(screen.getByRole("button", { name: "Reject" })).toBeEnabled()
    expect(
      screen.queryByText("Decisions are logged under your name.")
    ).not.toBeInTheDocument()
  })

  it("switches the location between DD and DMS", async () => {
    renderPane(1)
    await userEvent.click(
      await screen.findByRole("button", { name: "Coordinate format: DD" })
    )
    await userEvent.click(
      await screen.findByRole("menuitemradio", { name: "DMS" })
    )
    expect(
      await screen.findByText("49°44′28.3″N 30°41′14.3″E")
    ).toBeInTheDocument()
  })

  it("offers DD, DMS and MGRS for the location (coordinate-format-menu)", async () => {
    renderPane(1)
    await userEvent.click(
      await screen.findByRole("button", { name: "Coordinate format: DD" })
    )
    expect(
      (await screen.findAllByRole("menuitemradio")).map(
        (item) => item.textContent
      )
    ).toEqual(["DD", "DMS", "MGRS"])
    await userEvent.click(screen.getByRole("menuitemradio", { name: "MGRS" }))
    expect(await screen.findByText("36U UA 33376 12423")).toBeInTheDocument()
    expect(
      screen.getByRole("button", { name: "Coordinate format: MGRS" })
    ).toBeInTheDocument()
  })

  it("toggles the evidence between timeline and list", async () => {
    renderPane(1)
    await userEvent.click(
      await screen.findByRole("button", { name: "Show list" })
    )
    const list = await screen.findByRole("list", { name: "Evidence list" })
    expect(within(list).getAllByText("Radar backscatter change")).toHaveLength(
      2
    )
    expect(within(list).getByText("−5.1σ")).toBeInTheDocument()
    expect(within(list).getByText("dNBR 0.22")).toBeInTheDocument()
    expect(within(list).getByText("5 pixels")).toBeInTheDocument()
    expect(within(list).getByText("26.4 MW")).toBeInTheDocument()
    expect(within(list).getByText("12 Sep 11:00")).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Show timeline" }))
    expect(
      await screen.findByRole("figure", { name: "Evidence timeline" })
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(
        screen.queryByRole("list", { name: "Evidence list" })
      ).not.toBeInTheDocument()
    )
  })

  it("shows the ground lane and the thermal crop row for ground evidence", async () => {
    const props = candidateOfRank(1).properties
    props.evidence = [
      ...props.evidence,
      createThermalEvidence({
        observed_at: "2026-09-12T14:48:00+00:00",
        attrs: {
          label: "hotspot",
          verified: "static",
          duration_s: 42,
          hits: 6,
        },
      }),
    ]
    props.sensors = [...props.sensors, "thermal-ground"]
    renderPane(1)
    expect(
      await screen.findByRole("list", { name: "Ground observations" })
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Show list" }))
    expect(
      await screen.findByRole("img", {
        name: "Thermal crop, fp-edge-01 14:48 UTC",
      })
    ).toBeInTheDocument()
    expect(screen.getByText("Hotspot · Static")).toBeInTheDocument()
    expect(screen.getByText("42 s · 6 hits")).toBeInTheDocument()
  })

  it("labels ground contrast as relative and shows where the position came from", async () => {
    const props = candidateOfRank(1).properties
    props.evidence = [
      ...props.evidence,
      createThermalEvidence({
        magnitude: 5.84,
        position_uncertainty_m: 150,
        attrs: {
          label: "hotspot",
          position_source: "fixed-site",
          site_name: "Kyiv rooftop mast",
          relative_only: true,
          note: "non-radiometric camera: z = contrast above scene, not temperature",
        },
      }),
    ]
    renderPane(1)
    await screen.findByRole("list", { name: "Ground observations" })
    await userEvent.click(screen.getByRole("button", { name: "Show list" }))
    const contrast = await screen.findByText(
      "contrast 5.8σ above scene (relative, not °C)"
    )
    expect(screen.queryByText(/5\.8 z/)).not.toBeInTheDocument()
    expect(screen.getByText("Position ±150 m")).toBeInTheDocument()
    expect(screen.getByText("Fixed site (entered)")).toBeInTheDocument()
    expect(screen.getByText(", Kyiv rooftop mast")).toBeInTheDocument()
    await userEvent.hover(contrast)
    expect(
      await screen.findByRole("tooltip", {
        name: "non-radiometric camera: z = contrast above scene, not temperature",
      })
    ).toBeInTheDocument()
  })

  it("adds no position source badge to satellite evidence", async () => {
    const props = candidateOfRank(1).properties
    props.evidence = [createEvidence({ attrs: { position_source: "gnss" } })]
    renderPane(1)
    await screen.findByRole("figure", { name: "Evidence timeline" })
    expect(screen.queryByText("GNSS")).not.toBeInTheDocument()
    expect(screen.queryByText(/^Position ±/)).not.toBeInTheDocument()
  })
})

describe("DetailPane thermal crop (evidence-crop)", () => {
  const FIRST_CROP = "https://storage.example.org/crops/first.jpg"
  const FRESH_CROP = "https://storage.example.org/crops/fresh.jpg"
  const OLDER_CROP = "https://storage.example.org/crops/older.jpg"
  const CROP_NAME = "Thermal crop, fp-edge-01 19:22 UTC"

  const addGroundCrop = () => {
    const props = candidateOfRank(1).properties
    const ground = createThermalEvidence({
      observed_at: "2026-11-28T19:22:00+00:00",
      crop_url: FIRST_CROP,
      attrs: { label: "hotspot", verified: "static" },
    })
    props.evidence = [...props.evidence, ground]
    props.sensors = [...props.sensors, "thermal-ground"]
    return ground
  }

  const openList = async () => {
    await screen.findByRole("list", { name: "Ground observations" })
    await userEvent.click(screen.getByRole("button", { name: "Show list" }))
  }

  it("opens the clicked crop in the lightbox, steps with arrows and returns focus on Esc (crop-lightbox)", async () => {
    addGroundCrop()
    const props = candidateOfRank(1).properties
    props.evidence = [
      ...props.evidence,
      createThermalEvidence({
        evidence_id: "ev-ground-older",
        observed_at: "2026-11-28T19:10:00+00:00",
        device_id: "fp-edge-02",
        source: "device:fp-edge-02",
        magnitude: 8.1,
        crop_url: OLDER_CROP,
        attrs: {
          label: "hotspot",
          verified: "static",
          duration_s: 42,
          hits: 6,
        },
      }),
    ]
    renderPane(1)
    await openList()
    const trigger = await screen.findByRole("button", {
      name: "Open Thermal crop, fp-edge-02 19:10 UTC",
    })
    await userEvent.click(trigger)
    expect(
      await screen.findByText("Thermal ground · fp-edge-02 · 28 Nov 19:10 UTC")
    ).toBeInTheDocument()
    expect(
      screen.getByText(
        "Hotspot · Static · 42 s · 6 hits · 8.1σ relative contrast"
      )
    ).toBeInTheDocument()
    expect(screen.getByText("2 / 2")).toBeInTheDocument()
    await userEvent.keyboard("{ArrowLeft}")
    expect(await screen.findByText("1 / 2")).toBeInTheDocument()
    await userEvent.keyboard("{Escape}")
    await waitFor(() =>
      expect(screen.queryByText("1 / 2")).not.toBeInTheDocument()
    )
    await waitFor(() => expect(trigger).toHaveFocus())
  })

  it("refetches the detail once when the presigned crop expires", async () => {
    const ground = addGroundCrop()
    renderPane(1)
    await openList()
    const expired = await screen.findByRole("img", { name: CROP_NAME })
    ground.crop_url = FRESH_CROP
    fireEvent.error(expired)
    expect(screen.getByText("Image expired, reloading…")).toBeInTheDocument()
    await waitFor(() =>
      expect(screen.getByRole("img", { name: CROP_NAME })).toHaveAttribute(
        "src",
        FRESH_CROP
      )
    )
    expect(
      screen.queryByText("Image expired, reloading…")
    ).not.toBeInTheDocument()

    fireEvent.error(screen.getByRole("img", { name: CROP_NAME }))
    expect(screen.getByText("Image unavailable")).toBeInTheDocument()
  })
})

describe("DetailPane states from data (review-history, decision-footer)", () => {
  it("renders a confirmed detection with history and reopen", async () => {
    decide(1, "confirmed", "Denys Lysenok")
    renderPane(1)
    expect(await screen.findByLabelText("Status")).toHaveTextContent(
      "Confirmed by Denys Lysenok"
    )
    const history = screen.getByRole("region", { name: "History" })
    expect(
      within(history).getByText("Denys Lysenok · To review → Confirmed")
    ).toBeInTheDocument()
    expect(
      await screen.findByRole("button", { name: "Reopen detection" })
    ).toBeInTheDocument()
  })

  it("renders a rejected detection with actor, time and reason", async () => {
    decide(1, "rejected", "Denys Lysenok", "Known activity: range day")
    renderPane(1)
    const status = await screen.findByLabelText("Status")
    expect(status).toHaveTextContent(
      /Rejected by Denys Lysenok · \d\d:\d\d UTC/
    )
    expect(screen.getByText(/Reason: Known activity/)).toBeInTheDocument()
    expect(screen.getByText("· range day")).toBeInTheDocument()
    expect(
      await screen.findByRole("button", { name: "Reopen detection" })
    ).toBeInTheDocument()
  })

  it("explains a reopen by the system and shows its history", async () => {
    renderPane(6)
    expect(
      await screen.findByText(
        "Reopened by the system: new evidence after the rejection"
      )
    ).toBeInTheDocument()
    const history = screen.getByRole("region", { name: "History" })
    expect(
      within(history).getByText("System · Rejected → To review")
    ).toBeInTheDocument()
    expect(
      within(history).getByText("Olena Kovalenko · To review → Rejected")
    ).toBeInTheDocument()
    expect(
      await screen.findByRole("button", { name: "Confirm" })
    ).toBeInTheDocument()
  })

  it("shows a merged detection read-only with a link to the survivor", async () => {
    const { onSelectCandidate } = renderPane(MERGED_CANDIDATE_KEY)
    const link = await screen.findByRole("button", { name: "#04" })
    expect(screen.getByText(/Merged into/)).toBeInTheDocument()
    expect(
      screen.queryByRole("button", { name: "Confirm" })
    ).not.toBeInTheDocument()
    expect(screen.queryByText("Read-only access")).not.toBeInTheDocument()
    expect(
      screen.getByRole("button", { name: "Show evidence" })
    ).toBeInTheDocument()
    await userEvent.click(link)
    expect(onSelectCandidate).toHaveBeenCalledWith(candidateOfRank(4).id)
  })

  it("hides every action for a viewer", async () => {
    db.session = entraViewer
    renderPane(1)
    expect(await screen.findByText("Read-only access")).toBeInTheDocument()
    expect(
      screen.queryByRole("button", { name: "Confirm" })
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole("button", { name: "Reject" })
    ).not.toBeInTheDocument()
    expect(
      screen.queryByText("Decisions are logged under your name.")
    ).not.toBeInTheDocument()
  })
})

describe("DetailPane confirm and undo (undo-row)", () => {
  it("confirms in one click and undo restores the previous status", async () => {
    const { candidateKey } = renderPane(1)
    const auditBefore = db.audit.length
    await userEvent.click(
      await screen.findByRole("button", { name: "Confirm" })
    )
    expect(await screen.findByText("Detection confirmed")).toBeInTheDocument()
    expect(await screen.findByLabelText("Status")).toHaveTextContent(
      "Confirmed by Olena Kovalenko"
    )
    expect(candidateOfRank(1).properties.status).toBe("confirmed")
    await userEvent.click(screen.getByRole("button", { name: "Undo" }))
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("pending_review")
    )
    expect(await screen.findByRole("button", { name: "Confirm" })).toBeEnabled()
    expect(screen.getByLabelText("Status")).toHaveTextContent("To review")
    expect(await reviewBodies()).toEqual([
      { status: "confirmed", note: null, expected_revision: 1 },
      { status: "pending_review", note: "Undo", expected_revision: 2 },
    ])
    const audit = db.audit.slice(auditBefore)
    expect(
      audit.map((row) => [row.candidate_key, row.to_status, row.note])
    ).toEqual([
      [candidateKey, "confirmed", null],
      [candidateKey, "pending_review", "Undo"],
    ])
  })

  it("offers reopen once the undo window has passed", async () => {
    vi.useFakeTimers({
      shouldAdvanceTime: true,
      toFake: ["setTimeout", "clearTimeout", "Date"],
    })
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderPane(1)
    await user.click(await screen.findByRole("button", { name: "Confirm" }))
    expect(await screen.findByText("Detection confirmed")).toBeInTheDocument()
    act(() => {
      vi.advanceTimersByTime(UNDO_WINDOW_MS)
    })
    expect(
      await screen.findByRole("button", { name: "Reopen detection" })
    ).toBeInTheDocument()
    expect(screen.queryByText("Detection confirmed")).not.toBeInTheDocument()
    expect(
      screen.getByText("Olena Kovalenko · To review → Confirmed")
    ).toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: "Reopen detection" }))
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("pending_review")
    )
  })
})

describe("DetailPane reject (reject-form)", () => {
  it("requires a reason and sends «reason: note»", async () => {
    renderPane(1)
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }))
    expect(
      await screen.findByRole("heading", { name: "Why reject?" })
    ).toBeInTheDocument()
    const submit = screen.getByRole("button", { name: "Reject detection" })
    expect(submit).toBeDisabled()
    await userEvent.click(screen.getByRole("radio", { name: "Known activity" }))
    expect(submit).toBeEnabled()
    await userEvent.type(screen.getByLabelText("Note"), "range day")
    await userEvent.click(submit)
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("rejected")
    )
    expect(await reviewBodies()).toEqual([
      {
        status: "rejected",
        note: "Known activity: range day",
        expected_revision: 1,
      },
    ])
    expect(
      await screen.findByText(/Reason: Known activity/)
    ).toBeInTheDocument()
    expect(
      await screen.findByRole("button", { name: "Reopen detection" })
    ).toBeInTheDocument()
  })

  it("sends the reason alone when there is no note, and cancel closes the form", async () => {
    renderPane(1)
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }))
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }))
    expect(
      await screen.findByRole("button", { name: "Confirm" })
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Reject" }))
    await userEvent.click(
      await screen.findByRole("radio", { name: "Duplicate" })
    )
    await userEvent.click(
      screen.getByRole("button", { name: "Reject detection" })
    )
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("rejected")
    )
    expect((await reviewBodies())[0].note).toBe("Duplicate")
  })
})

describe("DetailPane changed while reviewing, 409 (conflict-alert)", () => {
  it("shows what changed and «Review again» refetches", async () => {
    renderPane(1)
    const confirm = await screen.findByRole("button", { name: "Confirm" })
    const props = candidateOfRank(1).properties
    props.evidence = [
      ...props.evidence,
      createEvidence({
        kind: "backscatter_change",
        sensor: "sentinel-1",
        observed_at: "2026-11-28T15:03:00+00:00",
        magnitude: 4.2,
        magnitude_unit: "z",
      }),
    ]
    props.revision += 1
    await userEvent.click(confirm)
    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent(
      "This detection changed while you were reviewing. New evidence:"
    )
    expect(
      await within(alert).findByText("Sentinel-1 radar backscatter change")
    ).toBeInTheDocument()
    expect(within(alert).getByText("15:03 UTC")).toBeInTheDocument()
    expect(props.status).toBe("pending_review")
    const requestsBefore = db.requests.length
    await userEvent.click(
      within(alert).getByRole("button", { name: "Review again" })
    )
    await waitFor(() =>
      expect(screen.queryByRole("alert")).not.toBeInTheDocument()
    )
    expect(db.requests).toHaveLength(requestsBefore)
    expect(await screen.findByText("7")).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }))
    await waitFor(() => expect(props.status).toBe("confirmed"))
  })

  it("keeps the operator's reject choice through the conflict", async () => {
    renderPane(1)
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }))
    await userEvent.click(
      await screen.findByRole("radio", { name: "Not a strike" })
    )
    await userEvent.type(screen.getByLabelText("Note"), "flare stack")
    candidateOfRank(1).properties.revision += 1
    await userEvent.click(
      screen.getByRole("button", { name: "Reject detection" })
    )
    expect(await screen.findByRole("alert")).toBeInTheDocument()
    expect(screen.getByRole("radio", { name: "Not a strike" })).toHaveAttribute(
      "aria-checked",
      "true"
    )
    expect(screen.getByLabelText("Note")).toHaveValue("flare stack")
    await userEvent.click(screen.getByRole("button", { name: "Review again" }))
    await waitFor(() =>
      expect(screen.queryByRole("alert")).not.toBeInTheDocument()
    )
    await userEvent.click(
      screen.getByRole("button", { name: "Reject detection" })
    )
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("rejected")
    )
    expect((await reviewBodies()).at(-1)).toEqual({
      status: "rejected",
      note: "Not a strike: flare stack",
      expected_revision: 2,
    })
  })
})

describe("DetailPane: keyboard", () => {
  it("C confirms, U undoes, R opens reject, Esc cancels", async () => {
    renderPane(1)
    await screen.findByRole("button", { name: "Confirm" })
    await userEvent.keyboard("c")
    expect(await screen.findByText("Detection confirmed")).toBeInTheDocument()
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("confirmed")
    )
    await userEvent.keyboard("u")
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("pending_review")
    )
    await screen.findByRole("button", { name: "Confirm" })
    await userEvent.keyboard("r")
    expect(
      await screen.findByRole("heading", { name: "Why reject?" })
    ).toBeInTheDocument()
    await userEvent.keyboard("{Escape}")
    await waitFor(() =>
      expect(
        screen.queryByRole("heading", { name: "Why reject?" })
      ).not.toBeInTheDocument()
    )
  })

  it("matches C, R and U by physical key on a Cyrillic layout", async () => {
    renderPane(1)
    await screen.findByRole("button", { name: "Confirm" })
    fireEvent.keyDown(document.body, { key: "с", code: "KeyC" })
    expect(await screen.findByText("Detection confirmed")).toBeInTheDocument()
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("confirmed")
    )
    fireEvent.keyDown(document.body, { key: "г", code: "KeyU" })
    await waitFor(() =>
      expect(candidateOfRank(1).properties.status).toBe("pending_review")
    )
    await screen.findByRole("button", { name: "Confirm" })
    fireEvent.keyDown(document.body, { key: "к", code: "KeyR" })
    expect(
      await screen.findByRole("heading", { name: "Why reject?" })
    ).toBeInTheDocument()
  })

  it("leaves Ctrl+C to the browser", async () => {
    renderPane(1)
    await screen.findByRole("button", { name: "Confirm" })
    fireEvent.keyDown(document.body, { key: "c", code: "KeyC", ctrlKey: true })
    fireEvent.keyDown(document.body, { key: "с", code: "KeyC", metaKey: true })
    expect(db.requests).toHaveLength(0)
  })

  it("ignores shortcuts while typing a note", async () => {
    renderPane(1)
    await userEvent.click(await screen.findByRole("button", { name: "Reject" }))
    await userEvent.type(await screen.findByLabelText("Note"), "c")
    expect(candidateOfRank(1).properties.status).toBe("pending_review")
    expect(db.requests).toHaveLength(0)
  })

  it("does nothing for a viewer", async () => {
    db.session = entraViewer
    renderPane(1)
    await screen.findByText("Read-only access")
    await userEvent.keyboard("c")
    await userEvent.keyboard("r")
    expect(db.requests).toHaveLength(0)
    expect(screen.queryByText("Why reject?")).not.toBeInTheDocument()
  })
})

describe("DetailPane: loading", () => {
  afterEach(() => vi.useRealTimers())

  it("shows no skeleton for the first second, then shows it", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] })
    server.use(
      http.get("*/api/v1/candidates/:key", async () => {
        await delay("infinite")
      })
    )
    renderPane(1)
    expect(
      screen.getByRole("button", { name: "Collapse detail" })
    ).toBeInTheDocument()
    act(() => {
      vi.advanceTimersByTime(SKELETON_DELAY_MS - 1)
    })
    expect(screen.queryByLabelText("Loading detection")).not.toBeInTheDocument()
    act(() => {
      vi.advanceTimersByTime(1)
    })
    expect(screen.getByLabelText("Loading detection")).toBeInTheDocument()
  })
})

describe("DetailPane: collapsed rail", () => {
  it("shows the selected rank and expands", async () => {
    const { onCollapsedChange } = renderPane(1, { collapsed: true })
    expect(
      await screen.findByLabelText("Selected detection 1")
    ).toHaveTextContent("01")
    await userEvent.click(screen.getByRole("button", { name: "Expand detail" }))
    expect(onCollapsedChange).toHaveBeenCalledWith(false)
  })

  it("collapses from the header button", async () => {
    const { onCollapsedChange } = renderPane(1)
    await screen.findByRole("heading", { name: "Energy site A (synthetic)" })
    await userEvent.click(
      await screen.findByRole("button", { name: "Collapse detail" })
    )
    expect(onCollapsedChange).toHaveBeenCalledWith(true)
  })

  it("puts the collapse button on the map-facing left edge before the rank", async () => {
    renderPane(1)
    await screen.findByRole("heading", { name: "Energy site A (synthetic)" })
    const collapse = screen.getByRole("button", { name: "Collapse detail" })
    const rank = screen.getByText("#01")
    expect(collapse.parentElement).toBe(rank.parentElement)
    expect(collapse.parentElement?.firstElementChild).toBe(collapse)
  })
})
