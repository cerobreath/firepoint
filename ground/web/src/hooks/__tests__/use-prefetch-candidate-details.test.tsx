import { QueryClientProvider } from "@tanstack/react-query"
import { renderHook, waitFor } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { candidateKeys } from "@/lib/api/candidates/keys"
import { db, resetDb } from "@/testing/mocks/handlers"
import { createTestQueryClient } from "@/testing/test-utils"

import { usePrefetchCandidateDetails } from "../use-prefetch-candidate-details"

describe("usePrefetchCandidateDetails", () => {
  it("fills the detail cache so switching detections renders without a loading state", async () => {
    resetDb()
    const keys = db.candidates.slice(0, 3).map((candidate) => candidate.id)
    const client = createTestQueryClient()
    renderHook(() => usePrefetchCandidateDetails(keys), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    })
    await waitFor(() =>
      keys.forEach((key) =>
        expect(client.getQueryData(candidateKeys.detail(key))).toBeDefined()
      )
    )
  })
})
