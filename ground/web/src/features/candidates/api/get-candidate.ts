import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Candidate, candidateSchema } from "@/types/api"

export const getCandidate = async (key: string): Promise<Candidate> =>
  parse(candidateSchema, await api.get(`/api/v1/candidates/${key}`))

export const getCandidateQueryOptions = (key: string) =>
  queryOptions({
    queryKey: ["candidate", key],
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
