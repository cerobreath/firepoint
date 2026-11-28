import { hashKey, useQueryClient } from "@tanstack/react-query"
import { useEffect, useSyncExternalStore } from "react"

import { deviceKeys } from "@/lib/api/devices/keys"
import type { Device } from "@/types/api"

import {
  nodeSamples,
  recordDevices,
  subscribeNodeHistory,
} from "../stores/node-history"

const DEVICES_HASH = hashKey(deviceKeys.all)

export function useNodeHistory(deviceId: string) {
  const queryClient = useQueryClient()

  useEffect(() => {
    const known = queryClient.getQueryData<Device[]>(deviceKeys.all)
    if (known) recordDevices(known, Date.now())
    return queryClient.getQueryCache().subscribe((event) => {
      if (event.type !== "updated" || event.action.type !== "success") return
      if (event.query.queryHash !== DEVICES_HASH) return
      const devices = event.query.state.data as Device[] | undefined
      if (devices) recordDevices(devices, Date.now())
    })
  }, [queryClient])

  return useSyncExternalStore(subscribeNodeHistory, () => nodeSamples(deviceId))
}
