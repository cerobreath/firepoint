import { QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import { http, HttpResponse } from "msw"
import type { ReactNode } from "react"
import { describe, expect, it, vi } from "vitest"

import { server } from "@/testing/mocks/server"
import { createTestQueryClient } from "@/testing/test-utils"

import { candidateKeys } from "../candidates/keys"
import {
  isReviewConflict,
  useReviewCandidate,
} from "../candidates/review-candidate"
import { reviewKeys } from "../reviews/keys"
import { statsKeys } from "../stats/keys"

const KEY = "33333333-3333-4333-8333-333333333333"

function setup() {
  const client = createTestQueryClient()
  const invalidate = vi.spyOn(client, "invalidateQueries")
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  const hook = renderHook(() => useReviewCandidate(), { wrapper })
  const invalidated = () =>
    invalidate.mock.calls.map(([filters]) => filters?.queryKey)
  return { hook, invalidated }
}

describe("useReviewCandidate", () => {
  it("posts status, note and expected revision, then refreshes candidates, stats and the audit log", async () => {
    let body: unknown
    server.use(
      http.post(`*/api/v1/candidates/${KEY}/review`, async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({
          candidate_key: KEY,
          status: "rejected",
          revision: 4,
          status_changed_at: "2026-11-28T15:04:00+00:00",
        })
      })
    )
    const { hook, invalidated } = setup()
    await act(() =>
      hook.result.current.mutateAsync({
        candidateKey: KEY,
        data: {
          status: "rejected",
          note: "Known activity: range day",
          expected_revision: 3,
        },
      })
    )
    expect(body).toEqual({
      status: "rejected",
      note: "Known activity: range day",
      expected_revision: 3,
    })
    expect(invalidated()).toEqual(
      expect.arrayContaining([
        candidateKeys.lists(),
        candidateKeys.detail(KEY),
        statsKeys.all,
        reviewKeys.all,
      ])
    )
  })

  it("surfaces a stale revision as a typed conflict and reloads the candidate", async () => {
    server.use(
      http.post(`*/api/v1/candidates/${KEY}/review`, () =>
        HttpResponse.json(
          { detail: "revision is 5, expected 3: someone changed it" },
          { status: 409 }
        )
      )
    )
    const { hook, invalidated } = setup()
    act(() =>
      hook.result.current.mutate({
        candidateKey: KEY,
        data: { status: "confirmed", note: null, expected_revision: 3 },
      })
    )
    await waitFor(() => expect(hook.result.current.isError).toBe(true))
    const error = hook.result.current.error
    expect(isReviewConflict(error)).toBe(true)
    expect(error?.message).toContain("someone changed it")
    expect(invalidated()).toEqual(
      expect.arrayContaining([candidateKeys.detail(KEY)])
    )
    expect(invalidated()).not.toContainEqual(statsKeys.all)
  })

  it("does not treat other failures as conflicts", () => {
    expect(isReviewConflict(new Error("boom"))).toBe(false)
  })
})
