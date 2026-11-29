import { beforeEach, describe, expect, it, vi } from "vitest"

import { setOperatorToken } from "@/lib/auth"
import {
  createAccessObstruction,
  createCandidate,
  createEvidence,
} from "@/testing/data-generators"
import { db, entraOperator, resetDb } from "@/testing/mocks/handlers"
import { renderWithProviders, screen, within } from "@/testing/test-utils"
import type { CandidateDetail } from "@/types/api"

import { UNVERIFIED_TEXT } from "../camera-task-section"
import { DetailPane } from "../detail-pane"

const ROAD_KEY = "55555555-5555-4555-8555-555555555555"
const PLAIN_KEY = "66666666-6666-4666-8666-666666666666"

const roadTask = {
  task_id: "road-seg-1",
  kind: "road_check",
  road: "Street C6 (synthetic) (osm way 18)",
  look_at: [31.124716, 50.455581],
  road_bearing_deg: 2.0,
  corridor_length_m: 150,
  obstruction_likelihood: 0.59,
  indication: "likely_obstruction",
  sites: ["Aid delivery point A (demo)"],
  check_for: [
    "debris, a stopped vehicle, a crater or surface damage across the carriageway",
  ],
  sensors: ["sentinel-1", "sentinel-2"],
  fire_nearby: false,
  priority: 0.89,
}

const roadSuspect = (cameraLooked = false): CandidateDetail =>
  createCandidate({
    candidate_key: ROAD_KEY,
    rank: 1,
    sensors: cameraLooked ? ["sentinel-2", "thermal-ground"] : ["sentinel-2"],
    evidence: [
      createEvidence({
        kind: "road_surface_change",
        magnitude: 7.4,
        magnitude_unit: "z",
        observed_at: "2026-11-27T09:20:00+00:00",
        attrs: { camera_task: roadTask },
      }),
      ...(cameraLooked
        ? [createAccessObstruction({ observed_at: "2026-11-27T21:40:00Z" })]
        : []),
    ],
  })

const plain = (): CandidateDetail =>
  createCandidate({
    candidate_key: PLAIN_KEY,
    rank: 2,
    evidence: [createEvidence()],
  })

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

const taskSection = async () =>
  screen.findByRole("region", { name: "Camera task" })

beforeEach(() => {
  resetDb({ candidates: [roadSuspect(), plain()] })
  setOperatorToken(null)
  db.session = entraOperator
})

describe("camera-task-section", () => {
  it("tells the operator where to point the camera and what to check, as an unverified indication", async () => {
    renderPane(ROAD_KEY)
    const section = await taskSection()
    expect(
      within(section).getByText(
        "Likely obstruction on Street C6 (synthetic) (osm way 18) (59%)"
      )
    ).toBeInTheDocument()
    expect(
      within(section).getByText("Access route to Aid delivery point A (demo)")
    ).toBeInTheDocument()
    expect(
      within(section).getByText(
        "Look at 50.4556, 31.1247 · road runs N–S · 150 m of road"
      )
    ).toBeInTheDocument()
    expect(within(section).getByText(roadTask.check_for[0])).toBeInTheDocument()
    expect(
      within(section).getByText("Waiting for the camera")
    ).toBeInTheDocument()
    expect(within(section).getByText(UNVERIFIED_TEXT)).toBeInTheDocument()
    expect(within(section).queryByText(/blocked/i)).not.toBeInTheDocument()
  })

  it("reports when the camera has looked after the satellite", async () => {
    resetDb({ candidates: [roadSuspect(true)] })
    db.session = entraOperator
    renderPane(ROAD_KEY)
    const section = await taskSection()
    expect(
      within(section).getByText(/^Camera observed this spot 1× · last /)
    ).toBeInTheDocument()
  })

  it("stays hidden for candidates without a road task", async () => {
    renderPane(PLAIN_KEY)
    await screen.findByRole("complementary", { name: "Detection detail" })
    expect(
      screen.queryByRole("region", { name: "Camera task" })
    ).not.toBeInTheDocument()
  })
})
