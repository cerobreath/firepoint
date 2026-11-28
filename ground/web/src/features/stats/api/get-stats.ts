import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Stats, statsSchema } from "@/types/api"

export const getStats = async (): Promise<Stats> =>
  parse(statsSchema, await api.get("/api/v1/stats"))

export const getStatsQueryOptions = () =>
  queryOptions({ queryKey: ["stats"], queryFn: getStats })

type UseStatsOptions = {
  queryConfig?: QueryConfig<typeof getStatsQueryOptions>
}

export const useStats = ({ queryConfig }: UseStatsOptions = {}) =>
  useQuery({ ...getStatsQueryOptions(), ...queryConfig })
