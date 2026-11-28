import { useQuery } from "@tanstack/react-query"
import { useState } from "react"

import { previewProbeKey, probePreview } from "@/lib/live-media"
import type { Device } from "@/types/api"

import type { LiveSource } from "../utils/live-view"

export function useLiveSource(device: Device) {
  const previewUrl = device.status?.preview_url ?? null
  const [directFailedFor, setDirectFailedFor] = useState<string | null>(null)
  const probe = useQuery({
    queryKey: previewProbeKey(previewUrl ?? ""),
    queryFn: () => probePreview(previewUrl ?? ""),
    enabled: previewUrl !== null,
    staleTime: Infinity,
    retry: false,
  })

  const source: LiveSource =
    previewUrl === null || directFailedFor === previewUrl
      ? "relay"
      : probe.data === undefined
        ? "probing"
        : probe.data
          ? "direct"
          : "relay"

  return {
    source,
    previewUrl,
    fallBackToRelay: () => setDirectFailedFor(previewUrl),
  }
}
