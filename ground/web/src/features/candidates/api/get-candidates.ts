import { queryOptions, useQuery } from "@tanstack/react-query"

import type { QueueFilter } from "@/config/paths"
import { api, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import {
  type CandidateCollection,
  candidateCollectionSchema,
} from "@/types/api"

export const getCandidates = async (
  filter: QueueFilter = "pending_review"
): Promise<CandidateCollection> => {
  const data = await api.get("/api/v1/candidates", {
    params: { limit: 500, ...(filter === "all" ? {} : { status: filter }) },
  })
  return parse(candidateCollectionSchema, data)
}

export const getCandidatesQueryOptions = (
  filter: QueueFilter = "pending_review"
) =>
  queryOptions({
    queryKey: ["candidates", { filter }],
    queryFn: () => getCandidates(filter),
  })

type UseCandidatesOptions = {
  filter?: QueueFilter
  queryConfig?: QueryConfig<typeof getCandidatesQueryOptions>
}

export const useCandidates = ({
  filter,
  queryConfig,
}: UseCandidatesOptions = {}) =>
  useQuery({ ...getCandidatesQueryOptions(filter), ...queryConfig })
