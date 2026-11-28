import { useQueryClient } from "@tanstack/react-query"
import { useCallback, useRef, useState } from "react"
import { toast } from "sonner"

import { getLatestFrameQueryOptions } from "@/lib/api/devices/get-latest-frame"
import { isNotFound } from "@/lib/api-error"

import { downloadFile } from "../utils/download-file"
import { snapshotFilename } from "../utils/live-view"

export const NO_FRAME_TO_SAVE = "No frame to save yet."
export const SNAPSHOT_FAILED = "The snapshot could not be saved."

export function useSnapshot(deviceId: string) {
  const queryClient = useQueryClient()
  const busy = useRef(false)
  const [saving, setSaving] = useState(false)

  const save = useCallback(async () => {
    if (busy.current) return
    busy.current = true
    setSaving(true)
    try {
      const frame = await queryClient.fetchQuery(
        getLatestFrameQueryOptions(deviceId)
      )
      const filename = snapshotFilename(
        deviceId,
        frame.capturedAt ?? new Date().toISOString()
      )
      downloadFile(frame.image, filename)
      toast.success(`Saved ${filename}`)
    } catch (error) {
      toast.error(isNotFound(error) ? NO_FRAME_TO_SAVE : SNAPSHOT_FAILED)
    } finally {
      busy.current = false
      setSaving(false)
    }
  }, [deviceId, queryClient])

  return { save, saving }
}
