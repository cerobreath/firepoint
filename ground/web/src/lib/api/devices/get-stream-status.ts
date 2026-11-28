import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type StreamStatus, streamStatusSchema } from "@/types/api"

import { deviceKeys } from "./keys"

export const STREAM_STATUS_POLL_MS = 1000

const devicePath = (deviceId: string) =>
  `/api/v1/devices/${encodeURIComponent(deviceId)}`

export const getStreamStatus = async (
  deviceId: string
): Promise<StreamStatus> =>
  parse(
    streamStatusSchema,
    await api.get(`${devicePath(deviceId)}/stream-status`, { silent: true })
  )

export const getStreamStatusQueryOptions = (deviceId: string) =>
  queryOptions<StreamStatus, ApiError>({
    queryKey: deviceKeys.streamStatus(deviceId),
    queryFn: () => getStreamStatus(deviceId),
    refetchInterval: STREAM_STATUS_POLL_MS,
    refetchIntervalInBackground: true,
    staleTime: 0,
    retry: false,
  })

type UseStreamStatusOptions = {
  deviceId: string
  queryConfig?: QueryConfig<typeof getStreamStatusQueryOptions>
}

export const useStreamStatus = ({
  deviceId,
  queryConfig,
}: UseStreamStatusOptions) =>
  useQuery({ ...getStreamStatusQueryOptions(deviceId), ...queryConfig })
