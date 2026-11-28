import { useCallback, useEffect, useState } from "react"

import { useNow } from "@/hooks/use-now"
import {
  STREAM_STATUS_POLL_MS,
  useStreamStatus,
} from "@/lib/api/devices/get-stream-status"
import { latestFrameUrl, liveStreamUrl } from "@/lib/live-media"
import type { Device } from "@/types/api"

import {
  type PlayerState,
  playerState,
  RECONNECT_DELAY_MS,
} from "../utils/live-view"

import { useLiveSource } from "./use-live-source"

export type PlayerImage =
  | { kind: "stream"; src: string }
  | { kind: "still"; src: string }
  | { kind: "none" }

const NODE_GONE = new Set<Device["state"]>(["offline", "revoked"])

export type LivePlayerApi = ReturnType<typeof useLivePlayer>

export function useLivePlayer(device: Device) {
  const deviceId = device.device_id
  const nodeGone = NODE_GONE.has(device.state)
  const [paused, setPaused] = useState(false)
  const [openedAt, setOpenedAt] = useState(() => Date.now())
  const [attempt, setAttempt] = useState(0)
  const [relayBroken, setRelayBroken] = useState(false)
  const [directShowing, setDirectShowing] = useState(false)
  const now = useNow()
  const { source, previewUrl, fallBackToRelay } = useLiveSource(device)
  const status = useStreamStatus({
    deviceId,
    queryConfig: { refetchInterval: paused ? false : STREAM_STATUS_POLL_MS },
  })

  useEffect(() => {
    if (!relayBroken) return
    const timer = setTimeout(() => {
      setRelayBroken(false)
      setAttempt((current) => current + 1)
    }, RECONNECT_DELAY_MS)
    return () => clearTimeout(timer)
  }, [relayBroken])

  const state: PlayerState = playerState({
    deviceState: device.state,
    paused,
    source,
    status: status.data,
    statusFailed: status.isError,
    directShowing,
    nodeFps: device.status?.fps ?? null,
    openedAt,
    now,
  })

  const lastSeq = status.data?.last_frame_seq ?? null
  const showStill = nodeGone || (paused && source === "relay")
  const image: PlayerImage = showStill
    ? lastSeq === null
      ? { kind: "none" }
      : { kind: "still", src: latestFrameUrl(deviceId, lastSeq) }
    : paused || source === "probing" || relayBroken
      ? { kind: "none" }
      : source === "direct" && previewUrl
        ? { kind: "stream", src: previewUrl }
        : { kind: "stream", src: liveStreamUrl(deviceId, attempt) }

  const togglePause = useCallback(() => {
    if (nodeGone) return
    if (paused) {
      setOpenedAt(Date.now())
      setAttempt((current) => current + 1)
      setDirectShowing(false)
    }
    setPaused(!paused)
  }, [nodeGone, paused])

  const onStreamLoad = useCallback(() => {
    if (source === "direct") setDirectShowing(true)
  }, [source])

  const onStreamError = useCallback(() => {
    if (source === "direct") {
      setDirectShowing(false)
      fallBackToRelay()
      return
    }
    setRelayBroken(true)
  }, [source, fallBackToRelay])

  return {
    state,
    source,
    frameAt: status.data?.last_frame_at ?? null,
    image,
    paused,
    canPause: !nodeGone,
    hasFrame: lastSeq !== null,
    now,
    togglePause,
    onStreamLoad,
    onStreamError,
  }
}
