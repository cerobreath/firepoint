import { queryOptions, useQuery } from "@tanstack/react-query"
import type { AxiosResponseHeaders, RawAxiosResponseHeaders } from "axios"

import { api, type ApiError } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"

import { deviceKeys } from "./keys"

export type LatestFrame = {
  image: Blob
  capturedAt: string | null
  seq: number | null
}

const header = (
  headers: AxiosResponseHeaders | RawAxiosResponseHeaders,
  name: string
) => {
  const value = headers[name.toLowerCase()]
  return typeof value === "string" && value.length > 0 ? value : null
}

const toLatestFrame = (
  image: Blob,
  headers: AxiosResponseHeaders | RawAxiosResponseHeaders
): LatestFrame => {
  const seq = Number(header(headers, "X-Frame-Seq"))
  return {
    image,
    capturedAt: header(headers, "X-Captured-At"),
    seq: Number.isFinite(seq) && header(headers, "X-Frame-Seq") ? seq : null,
  }
}

export const getLatestFrame = async (deviceId: string): Promise<LatestFrame> =>
  (await api.get(`/api/v1/devices/${encodeURIComponent(deviceId)}/frame`, {
    responseType: "blob",
    silent: true,
    transformResponse: [toLatestFrame],
  })) as unknown as LatestFrame

export const getLatestFrameQueryOptions = (deviceId: string) =>
  queryOptions<LatestFrame, ApiError>({
    queryKey: deviceKeys.latestFrame(deviceId),
    queryFn: () => getLatestFrame(deviceId),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  })

type UseLatestFrameOptions = {
  deviceId: string
  queryConfig?: QueryConfig<typeof getLatestFrameQueryOptions>
}

export const useLatestFrame = ({
  deviceId,
  queryConfig,
}: UseLatestFrameOptions) =>
  useQuery({ ...getLatestFrameQueryOptions(deviceId), ...queryConfig })
