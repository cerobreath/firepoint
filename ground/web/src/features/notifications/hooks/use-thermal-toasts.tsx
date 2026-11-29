import { type QueryClient, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { paths } from "@/config/paths"
import { candidateKeys } from "@/lib/api/candidates/keys"
import {
  isDecisionActive,
  subscribeDecisionActivity,
} from "@/lib/decision-activity"
import { useStreamEvent } from "@/lib/live-stream"
import type {
  Candidate,
  CandidateCollection,
  CandidateDetail,
} from "@/types/api"
import { formatUtcDayTime } from "@/utils/format-time"
import { type GroundCrop, groundCropImage } from "@/utils/ground-evidence"

import {
  type CropOpenHandler,
  type ThermalNotice,
  ThermalToast,
} from "../components/thermal-toast"
import { deviceOfSource } from "../utils/notification-format"

export const NOTIFICATION_TOASTER_ID = "notifications"
export const MAX_VISIBLE_TOASTS = 4
export const TOAST_DURATION_MS = 10_000

type CachedCandidates = CandidateCollection | CandidateDetail

const candidatesIn = (data: CachedCandidates | undefined): Candidate[] => {
  if (!data) return []
  return "features" in data ? data.features : [data]
}

export const candidateWithEvidence = (
  queryClient: QueryClient,
  evidenceId: string
) =>
  queryClient
    .getQueriesData<CachedCandidates>({ queryKey: candidateKeys.all })
    .flatMap(([, data]) => candidatesIn(data))
    .find((candidate) =>
      candidate.properties.evidence.some(
        (evidence) => evidence.evidence_id === evidenceId
      )
    )

export type ToastCropViewer = { crop: GroundCrop; open: boolean }

const cropImage = (crop: GroundCrop) =>
  groundCropImage(crop, formatUtcDayTime(crop.observed_at))

export function useThermalToasts() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [viewer, setViewer] = useState<ToastCropViewer | null>(null)
  const returnFocus = useRef<HTMLElement | null>(null)
  const deferred = useRef<ThermalNotice[]>([])
  const visible = useRef<string[]>([])
  const closeTimers = useRef(new Map<string, ReturnType<typeof setTimeout>>())

  const forget = useCallback((evidenceId: string) => {
    visible.current = visible.current.filter((id) => id !== evidenceId)
    clearTimeout(closeTimers.current.get(evidenceId))
    closeTimers.current.delete(evidenceId)
  }, [])

  useEffect(() => {
    const timers = closeTimers.current
    return () => {
      for (const timer of timers.values()) clearTimeout(timer)
      timers.clear()
    }
  }, [])

  const show = useCallback(
    (notice: ThermalNotice) => {
      toast.dismiss(notice.evidenceId)
      const candidate = candidateWithEvidence(queryClient, notice.evidenceId)
      navigate(paths.dashboard.getHref({ candidate: candidate?.id }))
    },
    [navigate, queryClient]
  )

  const openCrop = useCallback<CropOpenHandler>((crop, trigger) => {
    returnFocus.current = trigger
    setViewer({ crop, open: true })
  }, [])

  const present = useCallback(
    (notice: ThermalNotice) => {
      visible.current = [...visible.current, notice.evidenceId]
      while (visible.current.length > MAX_VISIBLE_TOASTS) {
        const [oldest, ...rest] = visible.current
        visible.current = rest
        toast.dismiss(oldest)
      }
      toast.custom(
        () => (
          <ThermalToast
            notice={notice}
            onShow={() => show(notice)}
            onOpenCrop={openCrop}
          />
        ),
        {
          id: notice.evidenceId,
          toasterId: NOTIFICATION_TOASTER_ID,
          duration: Number.POSITIVE_INFINITY,
          unstyled: true,
          onDismiss: () => forget(notice.evidenceId),
        }
      )
      clearTimeout(closeTimers.current.get(notice.evidenceId))
      closeTimers.current.set(
        notice.evidenceId,
        setTimeout(() => toast.dismiss(notice.evidenceId), TOAST_DURATION_MS)
      )
    },
    [forget, openCrop, show]
  )

  useStreamEvent("evidence.ingested", (payload) => {
    if (payload.sensor !== "thermal-ground" || !payload.evidence_id) return
    const notice: ThermalNotice = {
      evidenceId: payload.evidence_id,
      device: deviceOfSource(payload.source),
      receivedAt: Date.now(),
    }
    if (isDecisionActive()) deferred.current.push(notice)
    else present(notice)
  })

  useEffect(
    () =>
      subscribeDecisionActivity(() => {
        if (isDecisionActive() || deferred.current.length === 0) return
        const queued = deferred.current
        deferred.current = []
        queued.forEach(present)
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
