import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import {
  isDecisionActive,
  subscribeDecisionActivity,
} from "@/lib/decision-activity"
import { useStreamEvent } from "@/lib/live-stream"
import { formatUtcDayTime } from "@/utils/format-time"
import { type GroundCrop, groundCropImage } from "@/utils/ground-evidence"

import { type CropOpenHandler, ThermalToast } from "../components/thermal-toast"
import {
  noticesSnapshot,
  recordThermal,
  type ThermalNotice,
} from "../stores/notification-center"
import { deviceOfSource } from "../utils/notification-format"

import { useOpenNotice } from "./use-open-notice"

export const NOTIFICATION_TOASTER_ID = "notifications"
export const MAX_VISIBLE_TOASTS = 4
export const TOAST_DURATION_MS = 10_000

const latestVersion = (id: string) =>
  noticesSnapshot().find(
    (notice): notice is ThermalNotice =>
      notice.kind === "thermal" && notice.id === id
  )

export type ToastCropViewer = { crop: GroundCrop; open: boolean }

const cropImage = (crop: GroundCrop) =>
  groundCropImage(crop, formatUtcDayTime(crop.observed_at))

export function useThermalToasts() {
  const openNotice = useOpenNotice()
  const [viewer, setViewer] = useState<ToastCropViewer | null>(null)
  const returnFocus = useRef<HTMLElement | null>(null)
  const deferred = useRef<string[]>([])
  const visible = useRef<string[]>([])
  const closeTimers = useRef(new Map<string, ReturnType<typeof setTimeout>>())

  const forget = useCallback((id: string) => {
    visible.current = visible.current.filter((visibleId) => visibleId !== id)
    clearTimeout(closeTimers.current.get(id))
    closeTimers.current.delete(id)
  }, [])

  useEffect(() => {
    const timers = closeTimers.current
    return () => {
      for (const timer of timers.values()) clearTimeout(timer)
      timers.clear()
    }
  }, [])

  const openCrop = useCallback<CropOpenHandler>((crop, trigger) => {
    returnFocus.current = trigger
    setViewer({ crop, open: true })
  }, [])

  const render = useCallback(
    (notice: ThermalNotice) => {
      toast.custom(
        () => (
          <ThermalToast
            notice={notice}
            onShow={() => {
              toast.dismiss(notice.id)
              openNotice(notice)
            }}
            onOpenCrop={openCrop}
          />
        ),
        {
          id: notice.id,
          toasterId: NOTIFICATION_TOASTER_ID,
          duration: Number.POSITIVE_INFINITY,
          unstyled: true,
          onDismiss: () => forget(notice.id),
        }
      )
      clearTimeout(closeTimers.current.get(notice.id))
      closeTimers.current.set(
        notice.id,
        setTimeout(() => toast.dismiss(notice.id), TOAST_DURATION_MS)
      )
    },
    [forget, openCrop, openNotice]
  )

  const present = useCallback(
    (notice: ThermalNotice) => {
      visible.current = [...visible.current, notice.id]
      while (visible.current.length > MAX_VISIBLE_TOASTS) {
        const [oldest, ...rest] = visible.current
        visible.current = rest
        toast.dismiss(oldest)
      }
      render(notice)
    },
    [render]
  )

  useStreamEvent("evidence.ingested", (payload) => {
    if (payload.sensor !== "thermal-ground" || !payload.evidence_id) return
    const { notice, startedGroup } = recordThermal({
      device: deviceOfSource(payload.source),
      evidenceId: payload.evidence_id,
      at: Date.now(),
    })
    if (visible.current.includes(notice.id)) {
      render(notice)
      return
    }
    if (!startedGroup) return
    if (isDecisionActive()) deferred.current.push(notice.id)
    else present(notice)
  })

  useEffect(
    () =>
      subscribeDecisionActivity(() => {
        if (isDecisionActive() || deferred.current.length === 0) return
        const queued = deferred.current
        deferred.current = []
        for (const id of queued) {
          const notice = latestVersion(id)
          if (notice) present(notice)
        }
      }),
    [present]
  )

  return {
    lightbox: viewer && {
      images: [cropImage(viewer.crop)],
      open: viewer.open,
      onClose: () =>
        setViewer((current) => current && { ...current, open: false }),
      onClosed: () => {
        setViewer(null)
        if (returnFocus.current?.isConnected) returnFocus.current.focus()
      },
    },
  }
}
