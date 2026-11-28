import { queryOptions, useQuery } from "@tanstack/react-query"
import { z } from "zod"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Feed, feedSchema } from "@/types/api"

import { feedKeys } from "./keys"

export const FEED_POLL_MS = 60_000

export const getFeeds = async (): Promise<Feed[]> =>
  parse(z.array(feedSchema), await api.get("/api/v1/feeds"))

export const getFeedsQueryOptions = () =>
  queryOptions<Feed[], ApiError>({
    queryKey: feedKeys.all,
    queryFn: getFeeds,
    refetchInterval: FEED_POLL_MS,
  })

type UseFeedsOptions = {
  queryConfig?: QueryConfig<typeof getFeedsQueryOptions>
}

export const useFeeds = ({ queryConfig }: UseFeedsOptions = {}) =>
  useQuery({ ...getFeedsQueryOptions(), ...queryConfig })
