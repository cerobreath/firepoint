import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type CandidateDetail, candidateDetailSchema } from "@/types/api"

import { candidateKeys } from "./keys"

export const getCandidate = async (key: string): Promise<CandidateDetail> =>
  parse(
    candidateDetailSchema,
    await api.get(`/api/v1/candidates/${encodeURIComponent(key)}`)
  )

export const getCandidateQueryOptions = (key: string) =>
  queryOptions<CandidateDetail, ApiError>({
    queryKey: candidateKeys.detail(key),
    queryFn: () => getCandidate(key),
  })

type UseCandidateOptions = {
  candidateKey: string
  queryConfig?: QueryConfig<typeof getCandidateQueryOptions>
}

export const useCandidate = ({
  candidateKey,
  queryConfig,
}: UseCandidateOptions) =>
  useQuery({ ...getCandidateQueryOptions(candidateKey), ...queryConfig })
