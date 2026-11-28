import { queryOptions, useQuery } from "@tanstack/react-query"
import { z } from "zod"

import { api, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Device, deviceSchema } from "@/types/api"

export const getDevices = async (): Promise<Device[]> =>
  parse(z.array(deviceSchema), await api.get("/api/v1/devices"))

export const getDevicesQueryOptions = () =>
  queryOptions({
    queryKey: ["devices"],
    queryFn: getDevices,
    refetchInterval: 10_000,
  })

type UseDevicesOptions = {
  queryConfig?: QueryConfig<typeof getDevicesQueryOptions>
}

export const useDevices = ({ queryConfig }: UseDevicesOptions = {}) =>
  useQuery({ ...getDevicesQueryOptions(), ...queryConfig })
