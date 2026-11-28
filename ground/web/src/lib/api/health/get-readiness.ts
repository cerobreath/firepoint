import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Readiness, readinessSchema } from "@/types/api"

import { healthKeys } from "./keys"

export const READINESS_POLL_MS = 30_000

const HTTP_OK = 200
const HTTP_SERVICE_UNAVAILABLE = 503

const isReadinessReply = (status: number) =>
  status === HTTP_OK || status === HTTP_SERVICE_UNAVAILABLE

export const getReadiness = async (): Promise<Readiness> =>
  parse(
    readinessSchema,
    await api.get("/readyz", { silent: true, validateStatus: isReadinessReply })
  )

export const getReadinessQueryOptions = () =>
  queryOptions<Readiness, ApiError>({
    queryKey: healthKeys.readiness(),
    queryFn: getReadiness,
    refetchInterval: READINESS_POLL_MS,
  })

type UseReadinessOptions = {
  queryConfig?: QueryConfig<typeof getReadinessQueryOptions>
}

export const useReadiness = ({ queryConfig }: UseReadinessOptions = {}) =>
  useQuery({ ...getReadinessQueryOptions(), ...queryConfig })
