import { queryOptions, useQuery } from "@tanstack/react-query"
import { z } from "zod"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Device, deviceSchema } from "@/types/api"

import { deviceKeys } from "./keys"

export const DEVICE_POLL_MS = 10_000

export const getDevices = async (): Promise<Device[]> =>
  parse(z.array(deviceSchema), await api.get("/api/v1/devices"))

export const getDevicesQueryOptions = () =>
  queryOptions<Device[], ApiError>({
    queryKey: deviceKeys.all,
    queryFn: getDevices,
    refetchInterval: DEVICE_POLL_MS,
  })

type UseDevicesOptions = {
  queryConfig?: QueryConfig<typeof getDevicesQueryOptions>
}

export const useDevices = ({ queryConfig }: UseDevicesOptions = {}) =>
  useQuery({ ...getDevicesQueryOptions(), ...queryConfig })
