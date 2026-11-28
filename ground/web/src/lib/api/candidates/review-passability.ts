import { useMutation, useQueryClient } from "@tanstack/react-query"
import { z } from "zod"

import { api, parse } from "@/lib/api-client"
import type { MutationConfig } from "@/lib/react-query"
import {
  type PassabilityResult,
  passabilityResultSchema,
  passabilitySchema,
} from "@/types/api"

import { reviewKeys } from "../reviews/keys"

import { candidateKeys } from "./keys"
import { isReviewConflict } from "./review-candidate"

export const reviewPassabilityInputSchema = z.object({
  passability: passabilitySchema.nullable(),
  note: z.string().max(2000).nullable(),
  expected_revision: z.number().int().min(1),
})

export type ReviewPassabilityInput = z.infer<
  typeof reviewPassabilityInputSchema
>

export const reviewPassability = async ({
  candidateKey,
  data,
}: {
  candidateKey: string
  data: ReviewPassabilityInput
}): Promise<PassabilityResult> =>
  parse(
    passabilityResultSchema,
    await api.post(
      `/api/v1/candidates/${encodeURIComponent(candidateKey)}/passability`,
      reviewPassabilityInputSchema.parse(data)
    )
  )

type UseReviewPassabilityOptions = {
  mutationConfig?: MutationConfig<typeof reviewPassability>
}

export const useReviewPassability = ({
  mutationConfig,
}: UseReviewPassabilityOptions = {}) => {
  const queryClient = useQueryClient()
  const { onSuccess, onError, ...restConfig } = mutationConfig ?? {}
  return useMutation({
    onSuccess: (...args) => {
      const [, { candidateKey }] = args
      queryClient.invalidateQueries({ queryKey: candidateKeys.lists() })
      queryClient.invalidateQueries({
        queryKey: candidateKeys.detail(candidateKey),
      })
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
    mutationFn: reviewPassability,
  })
}
