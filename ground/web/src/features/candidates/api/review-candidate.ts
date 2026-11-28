import { useMutation, useQueryClient } from "@tanstack/react-query"
import { z } from "zod"

import { api, ApiError, parse } from "@/lib/api-client"
import type { MutationConfig } from "@/lib/react-query"
import {
  type ReviewResult,
  reviewResultSchema,
  reviewStatusSchema,
} from "@/types/api"

export const reviewCandidateInputSchema = z.object({
  status: reviewStatusSchema,
  note: z.string().max(2000).nullable(),
  expected_revision: z.number().int().min(1),
})

export type ReviewCandidateInput = z.infer<typeof reviewCandidateInputSchema>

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
      `/api/v1/candidates/${candidateKey}/review`,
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
  const { onSuccess, onError, ...restConfig } = mutationConfig || {}
  return useMutation({
    onSuccess: (...args) => {
      queryClient.invalidateQueries({ queryKey: ["candidates"] })
      queryClient.invalidateQueries({
        queryKey: ["candidate", args[1].candidateKey],
      })
      queryClient.invalidateQueries({ queryKey: ["stats"] })
      onSuccess?.(...args)
    },
    onError: (...args) => {
      queryClient.invalidateQueries({
        queryKey: ["candidate", args[1].candidateKey],
      })
      onError?.(...args)
    },
    ...restConfig,
    mutationFn: reviewCandidate,
  })
}

export const isReviewConflict = (error: unknown) =>
  error instanceof ApiError && error.status === 409
