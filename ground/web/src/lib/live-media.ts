import { env } from "@/config/env"

import { getOperatorToken } from "./auth"

const devicePath = (deviceId: string) =>
  `${env.API_URL}/api/v1/devices/${encodeURIComponent(deviceId)}`

const withAccessToken = (url: string, query: Record<string, string> = {}) => {
  const params = new URLSearchParams(query)
  const token = getOperatorToken()
  if (token) params.set("access_token", token)
  const search = params.toString()
  return search ? `${url}?${search}` : url
}

export const liveStreamUrl = (deviceId: string, attempt = 0) =>
  withAccessToken(
    `${devicePath(deviceId)}/live.mjpg`,
    attempt > 0 ? { attempt: String(attempt) } : {}
  )

export const latestFrameUrl = (deviceId: string, seq: number | null) =>
  withAccessToken(
    `${devicePath(deviceId)}/frame`,
    seq === null ? {} : { seq: String(seq) }
  )

export const PREVIEW_PROBE_TIMEOUT_MS = 1500

export const previewProbeKey = (previewUrl: string) =>
  ["preview-probe", previewUrl] as const

export function probePreview(
  previewUrl: string,
  timeoutMs = PREVIEW_PROBE_TIMEOUT_MS
): Promise<boolean> {
  return new Promise((resolve) => {
    const probe = new Image()
    const finish = (reachable: boolean) => {
      clearTimeout(timer)
      probe.onload = null
      probe.onerror = null
      probe.removeAttribute("src")
      resolve(reachable)
    }
    const timer = setTimeout(() => finish(false), timeoutMs)
    probe.onload = () => finish(true)
    probe.onerror = () => finish(false)
    probe.src = previewUrl
  })
}
