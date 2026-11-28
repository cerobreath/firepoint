import type { Device, DeviceDiagnostics } from "@/types/api"

export const HISTORY_WINDOW_MS = 30 * 60_000
const MIN_SAMPLE_SPACING_MS = 2000

export type NodeSample = {
  at: number
  online: boolean
  link: DeviceDiagnostics["link"] | null
  fps: number | null
  latencyMs: number | null
  cameraMoves: number | null
}

const NO_SAMPLES: readonly NodeSample[] = []
const samplesByDevice = new Map<string, readonly NodeSample[]>()
const listeners = new Set<() => void>()

const sampleOf = (device: Device, at: number): NodeSample => ({
  at,
  online: device.state === "online" || device.state === "degraded",
  link: device.status?.link ?? null,
  fps: device.status?.fps ?? null,
  latencyMs: device.status?.latency_ms_p95 ?? null,
  cameraMoves: device.status?.camera_moves ?? null,
})

export function recordDevices(devices: readonly Device[], at: number) {
  let changed = false
  for (const device of devices) {
    const previous = samplesByDevice.get(device.device_id) ?? NO_SAMPLES
    const last = previous.at(-1)
    if (last && at - last.at < MIN_SAMPLE_SPACING_MS) continue
    const kept = previous.filter(
      (sample) => at - sample.at <= HISTORY_WINDOW_MS
    )
    samplesByDevice.set(device.device_id, [...kept, sampleOf(device, at)])
    changed = true
  }
  if (changed) for (const listener of listeners) listener()
}

export function subscribeNodeHistory(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export const nodeSamples = (deviceId: string) =>
  samplesByDevice.get(deviceId) ?? NO_SAMPLES

export function clearNodeHistory() {
  samplesByDevice.clear()
}
