import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import {
  type CandidateCollection,
  candidateCollectionSchema,
} from "@/types/api"

import { candidateKeys, type CandidatesParams } from "./keys"

export const DEFAULT_CANDIDATE_LIMIT = 500

export const candidatesSearchParams = ({
  status,
  bbox,
  limit = DEFAULT_CANDIDATE_LIMIT,
}: CandidatesParams) => ({
  limit,
  ...(status ? { status } : {}),
  ...(bbox ? { bbox: bbox.join(",") } : {}),
})

export const getCandidates = async (
  params: CandidatesParams = {}
): Promise<CandidateCollection> =>
  parse(
    candidateCollectionSchema,
    await api.get("/api/v1/candidates", {
      params: candidatesSearchParams(params),
    })
  )

export const getCandidatesQueryOptions = (params: CandidatesParams = {}) =>
  queryOptions<CandidateCollection, ApiError>({
    queryKey: candidateKeys.list(params),
    queryFn: () => getCandidates(params),
  })

type UseCandidatesOptions = CandidatesParams & {
  queryConfig?: QueryConfig<typeof getCandidatesQueryOptions>
}

export const useCandidates = ({
  queryConfig,
  ...params
}: UseCandidatesOptions = {}) =>
  useQuery({ ...getCandidatesQueryOptions(params), ...queryConfig })
