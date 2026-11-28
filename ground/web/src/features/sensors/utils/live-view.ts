import type { DeviceState, StreamStatus } from "@/types/api"
import { formatAge } from "@/utils/format-time"

export const STALL_AFTER_MS = 3000
export const CONNECT_GRACE_MS = 12_000
export const RECONNECT_DELAY_MS = 3000

export type LiveSource = "probing" | "direct" | "relay"

export type PlayerState =
  | { kind: "paused" }
  | { kind: "connecting" }
  | { kind: "no-frames" }
  | { kind: "unavailable" }
  | { kind: "offline"; lastFrameAt: string | null | undefined }
  | { kind: "live"; latencyMs: number | null; fps: number | null }
  | { kind: "stalled"; frameAgeMs: number }

export type PlayerInputs = {
  deviceState: DeviceState
  paused: boolean
  source: LiveSource
  status: StreamStatus | undefined
  statusFailed: boolean
  directShowing: boolean
  nodeFps: number | null
  openedAt: number
  now: number
}

const NODE_GONE: ReadonlySet<DeviceState> = new Set(["offline", "revoked"])

function relayState({
  status,
  statusFailed,
  openedAt,
  now,
}: PlayerInputs): PlayerState {
  if (!status) return { kind: statusFailed ? "unavailable" : "connecting" }
  const stillWaiting = now - openedAt < CONNECT_GRACE_MS
  if (status.last_frame_at === null)
    return { kind: stillWaiting ? "connecting" : "no-frames" }
  const capturedAt = Date.parse(status.last_frame_at)
  const frameAgeMs = Math.max(0, now - capturedAt)
  if (frameAgeMs <= STALL_AFTER_MS)
    return {
      kind: "live",
      latencyMs: frameAgeMs,
      fps: status.frames_per_s_recent,
    }
  const predatesOpening = capturedAt < openedAt - STALL_AFTER_MS
  if (predatesOpening && stillWaiting) return { kind: "connecting" }
  return { kind: "stalled", frameAgeMs }
}

export function playerState(inputs: PlayerInputs): PlayerState {
  if (NODE_GONE.has(inputs.deviceState))
    return {
      kind: "offline",
      lastFrameAt: inputs.status?.last_frame_at,
    }
  if (inputs.paused) return { kind: "paused" }
  if (inputs.source === "probing") return { kind: "connecting" }
  if (inputs.source === "direct")
    return inputs.directShowing
      ? { kind: "live", latencyMs: null, fps: inputs.nodeFps }
      : { kind: "connecting" }
  return relayState(inputs)
}

export const SOURCE_LABEL: Record<LiveSource, string> = {
  probing: "Checking the local network…",
  direct: "Direct, local network",
  relay: "Relayed via ground station",
}

export function formatStreamLatency(ms: number | null) {
  if (ms === null) return "Latency not measured"
  if (ms < 1000) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(1)} s`
}

export const formatStreamFps = (fps: number | null) =>
  fps === null ? "Frame rate unknown" : `${fps.toFixed(1)} fps`

export function stateHeadline(state: PlayerState) {
  switch (state.kind) {
    case "paused":
      return "Paused"
    case "connecting":
      return "Connecting…"
    case "no-frames":
      return "No frames yet"
    case "unavailable":
      return "Stream unavailable"
    case "offline":
      return "Node offline"
    case "live":
      return "Live"
    case "stalled":
      return `Stalled ${formatAge(state.frameAgeMs)}`
  }
}

export function stateDetail(state: PlayerState, now: number) {
  switch (state.kind) {
    case "paused":
      return "The stream is closed while paused"
    case "connecting":
      return "Waiting for the node"
    case "no-frames":
      return "The node starts sending on its next heartbeat"
    case "unavailable":
      return "Stream status could not be loaded"
    case "offline":
      if (state.lastFrameAt === undefined) return "Looking for the last frame"
      return state.lastFrameAt
        ? `Last frame ${formatAge(now - Date.parse(state.lastFrameAt))} ago`
        : "No frame received"
    case "live":
      return `${formatStreamLatency(state.latencyMs)} · ${formatStreamFps(state.fps)}`
    case "stalled":
      return "No new frame from the node"
  }
}

export const isDimmed = (state: PlayerState) =>
  state.kind === "stalled" ||
  state.kind === "offline" ||
  state.kind === "paused" ||
  state.kind === "connecting"

export function snapshotFilename(deviceId: string, capturedAt: string) {
  const stamp = new Date(capturedAt)
    .toISOString()
    .slice(0, 19)
    .replace(/:/g, "-")
  return `${deviceId}_${stamp}Z.jpg`
}
