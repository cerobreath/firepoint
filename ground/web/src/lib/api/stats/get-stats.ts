import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Stats, statsSchema } from "@/types/api"

import { statsKeys } from "./keys"

export const getStats = async (): Promise<Stats> =>
  parse(statsSchema, await api.get("/api/v1/stats"))

export const getStatsQueryOptions = () =>
  queryOptions<Stats, ApiError>({ queryKey: statsKeys.all, queryFn: getStats })

type UseStatsOptions = {
  queryConfig?: QueryConfig<typeof getStatsQueryOptions>
}

export const useStats = ({ queryConfig }: UseStatsOptions = {}) =>
  useQuery({ ...getStatsQueryOptions(), ...queryConfig })
