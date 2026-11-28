import { beforeEach, describe, expect, it } from "vitest"

import {
  createAccessObstruction,
  createCandidate,
  createEvidence,
} from "@/testing/data-generators"
import { resetDb } from "@/testing/mocks/handlers"
import { renderApp, screen } from "@/testing/test-utils"

beforeEach(() => {
  resetDb({
    candidates: [
      createCandidate({
        rank: 1,
        candidate_key: "66666666-6666-4666-8666-666666666666",
        nearest_site: {
          name: "Aid delivery point A (demo)",
          kind: "aid_delivery",
          distance_m: 180,
          source: "demo:designated-sites-demo",
        },
        evidence: [createAccessObstruction()],
        passability: "passable_with_difficulties",
      }),
      createCandidate({
        rank: 2,
        candidate_key: "77777777-7777-4777-8777-777777777777",
        evidence: [createEvidence()],
      }),
    ],
  })
})

describe("detections-table access", () => {
  it("tags the site cell with the passability only where an access obstruction exists", async () => {
    renderApp("/list")
    const tag = await screen.findByText(
      "Access route: Passable with difficulties",
      undefined,
      { timeout: 5000 }
    )
    const row = tag.closest("tr")
    expect(row).toHaveTextContent("Aid delivery point A (demo)")
    expect(row).toHaveTextContent("Difficult")
    expect(screen.getAllByText(/^Access route:/)).toHaveLength(1)
  })
})
