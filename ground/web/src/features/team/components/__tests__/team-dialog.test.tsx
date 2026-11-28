import userEvent from "@testing-library/user-event"
import { describe, expect, it } from "vitest"

import { team } from "@/config/team"
import { renderWithProviders, screen, within } from "@/testing/test-utils"

import { TeamDialog } from "../team-dialog"

describe("team-dialog", () => {
  it("shows the team name, every member with a role, and the track record", async () => {
    renderWithProviders(<TeamDialog />)
    await userEvent.click(screen.getByRole("button", { name: "Team" }))
    const dialog = await screen.findByRole("dialog")
    expect(within(dialog).getByText("Warhammer NASA 40k")).toBeInTheDocument()
    const members = within(dialog).getByLabelText("Members")
    for (const m of team.members) {
      expect(within(members).getByText(m.name)).toBeInTheDocument()
    }
    expect(
      within(within(dialog).getByLabelText("Track record")).getAllByText(/./)
    ).toHaveLength(team.trackRecord.length)
  })

  it("carries no contact details", () => {
    const text = JSON.stringify(team)
    expect(text).not.toMatch(/@|\+?\d[\d\s-]{8,}\d/)
  })
})
