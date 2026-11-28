import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type SiteCollection, siteCollectionSchema } from "@/types/api"

import { siteKeys } from "./keys"

export const SITES_STALE_MS = 5 * 60_000

export const getSites = async (): Promise<SiteCollection> =>
  parse(siteCollectionSchema, await api.get("/api/v1/sites"))

export const getSitesQueryOptions = () =>
  queryOptions<SiteCollection, ApiError>({
    queryKey: siteKeys.all,
    queryFn: getSites,
    staleTime: SITES_STALE_MS,
  })

type UseSitesOptions = {
  queryConfig?: QueryConfig<typeof getSitesQueryOptions>
}

export const useSites = ({ queryConfig }: UseSitesOptions = {}) =>
  useQuery({ ...getSitesQueryOptions(), ...queryConfig })
