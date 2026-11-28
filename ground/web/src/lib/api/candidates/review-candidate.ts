import { useMutation, useQueryClient } from "@tanstack/react-query"
import { z } from "zod"

import { api, ApiError, parse } from "@/lib/api-client"
import type { MutationConfig } from "@/lib/react-query"
import {
  type ReviewResult,
  reviewResultSchema,
  reviewStatusSchema,
} from "@/types/api"

import { reviewKeys } from "../reviews/keys"
import { statsKeys } from "../stats/keys"

import { candidateKeys } from "./keys"

export const reviewCandidateInputSchema = z.object({
  status: reviewStatusSchema,
  note: z.string().max(2000).nullable(),
  expected_revision: z.number().int().min(1),
})

export type ReviewCandidateInput = z.infer<typeof reviewCandidateInputSchema>

export type ReviewConflictError = ApiError & { status: 409 }

export const isReviewConflict = (
  error: unknown
): error is ReviewConflictError =>
  error instanceof ApiError && error.status === 409

export const reviewCandidate = async ({
  candidateKey,
  data,
}: {
  candidateKey: string
  data: ReviewCandidateInput
}): Promise<ReviewResult> =>
  parse(
    reviewResultSchema,
    await api.post(
      `/api/v1/candidates/${encodeURIComponent(candidateKey)}/review`,
      reviewCandidateInputSchema.parse(data)
    )
  )

type UseReviewCandidateOptions = {
  mutationConfig?: MutationConfig<typeof reviewCandidate>
}

export const useReviewCandidate = ({
  mutationConfig,
}: UseReviewCandidateOptions = {}) => {
  const queryClient = useQueryClient()
  const { onSuccess, onError, ...restConfig } = mutationConfig ?? {}
  return useMutation({
    onSuccess: (...args) => {
      const [, { candidateKey }] = args
      queryClient.invalidateQueries({ queryKey: candidateKeys.lists() })
      queryClient.invalidateQueries({
        queryKey: candidateKeys.detail(candidateKey),
      })
      queryClient.invalidateQueries({ queryKey: statsKeys.all })
      queryClient.invalidateQueries({ queryKey: reviewKeys.all })
      onSuccess?.(...args)
    },
    onError: (...args) => {
      const [error, { candidateKey }] = args
      if (isReviewConflict(error)) {
        queryClient.invalidateQueries({
          queryKey: candidateKeys.detail(candidateKey),
        })
        queryClient.invalidateQueries({ queryKey: candidateKeys.lists() })
      }
      onError?.(...args)
    },
    ...restConfig,
    mutationFn: reviewCandidate,
  })
}
