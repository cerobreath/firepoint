import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it } from "vitest"

import {
  createCandidate,
  createEvidence,
  createThermalEvidence,
} from "@/testing/data-generators"
import { db, resetDb } from "@/testing/mocks/handlers"
import {
  fireEvent,
  renderApp,
  screen,
  waitFor,
  within,
} from "@/testing/test-utils"

const OLDER_CROP = "https://storage.example.org/crops/list-older.jpg"
const NEWEST_CROP = "https://storage.example.org/crops/list-newest.jpg"
const FRESH_CROP = "https://storage.example.org/crops/list-newest-fresh.jpg"
const NEWEST_NAME = "Thermal crop, fp-edge-02 15:10 UTC"

beforeEach(() => {
  resetDb({
    candidates: [
      createCandidate({
        rank: 1,
        candidate_key: "11111111-1111-4111-8111-111111111111",
        evidence: [
          createEvidence(),
          createThermalEvidence({
            evidence_id: "list-ground-older",
            observed_at: "2026-11-28T14:52:10+00:00",
            crop_url: OLDER_CROP,
          }),
          createThermalEvidence({
            evidence_id: "list-ground-newest",
            observed_at: "2026-11-28T15:10:00+00:00",
            device_id: "fp-edge-02",
            source: "device:fp-edge-02",
            crop_url: NEWEST_CROP,
          }),
        ],
      }),
      createCandidate({
        rank: 2,
        candidate_key: "22222222-2222-4222-8222-222222222222",
        sensors: ["sentinel-2"],
        evidence: [createEvidence()],
      }),
      createCandidate({
        rank: 3,
        candidate_key: "33333333-3333-4333-8333-333333333333",
        evidence: [createThermalEvidence({ crop_url: null })],
      }),
    ],
  })
})

const rowOfRank = async (rank: string) => {
  const table = await screen.findByRole(
    "table",
    { name: "Detections" },
    { timeout: 5000 }
  )
  await waitFor(() =>
    expect(within(table).getAllByRole("row").length).toBeGreaterThan(3)
  )
  const row = within(table)
    .getAllByRole("row")
    .find((candidate) => within(candidate).queryByText(rank) !== null)
  if (!row) throw new Error(`no row ranked ${rank}`)
  return row
}

describe("detections-table crop column (crop-thumbnail)", () => {
  it("shows the newest ground crop only on rows that have one", async () => {
    renderApp("/list")
    const table = await screen.findByRole(
      "table",
      { name: "Detections" },
      { timeout: 5000 }
    )
    expect(
      within(table).getByRole("columnheader", { name: "Crop" })
    ).toBeInTheDocument()
    const first = await rowOfRank("01")
    const image = await within(first).findByRole("img", { name: NEWEST_NAME })
    expect(image).toHaveAttribute("src", NEWEST_CROP)
    expect(image).toHaveAttribute("loading", "lazy")
    expect(within(await rowOfRank("02")).queryByRole("img")).toBeNull()
    expect(within(await rowOfRank("03")).queryByRole("img")).toBeNull()
    expect(within(table).getAllByRole("img")).toHaveLength(1)
  }, 15_000)

  it("opens the crop series in the lightbox from the keyboard and returns focus", async () => {
    renderApp("/list")
    const first = await rowOfRank("01")
    const trigger = within(first).getByRole("button", {
      name: `Open ${NEWEST_NAME}`,
    })
    trigger.focus()
    await userEvent.keyboard("{Enter}")
    expect(
      await screen.findByText(
        "Thermal ground · fp-edge-02 · 28 Nov 15:10 UTC",
        undefined,
        { timeout: 5000 }
      )
    ).toBeInTheDocument()
    expect(screen.getByText("1 / 2")).toBeInTheDocument()
    await userEvent.keyboard("{Escape}")
    await waitFor(() =>
      expect(screen.queryByText("1 / 2")).not.toBeInTheDocument()
    )
    await waitFor(() => expect(trigger).toHaveFocus())
  }, 15_000)

  it("refetches an expired crop once, then shows a placeholder", async () => {
    renderApp("/list")
    const first = await rowOfRank("01")
    const expired = within(first).getByRole("img", { name: NEWEST_NAME })
    const newest = db.candidates[0].properties.evidence[2]
    newest.crop_url = FRESH_CROP
    fireEvent.error(expired)
    expect(
      within(first).getByText("Image expired, reloading")
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(
        within(first).getByRole("img", { name: NEWEST_NAME })
      ).toHaveAttribute("src", FRESH_CROP)
    )
    fireEvent.error(within(first).getByRole("img", { name: NEWEST_NAME }))
    expect(within(first).getByText("Image unavailable")).toBeInTheDocument()
    expect(within(first).queryByRole("img")).toBeNull()
  }, 15_000)
})
