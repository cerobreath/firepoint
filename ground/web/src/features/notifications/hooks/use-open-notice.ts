import { useQueryClient } from "@tanstack/react-query"
import { useCallback } from "react"
import { useNavigate } from "react-router"

import { paths } from "@/config/paths"

import type { Notice } from "../stores/notification-center"
import { candidateWithEvidence } from "../utils/candidate-lookup"

export function useOpenNotice() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  return useCallback(
    (notice: Notice) => {
      if (notice.kind === "detection") {
        navigate(paths.dashboard.getHref({ candidate: notice.candidateKey }))
        return
      }
      if (notice.kind === "thermal") {
        const candidate = candidateWithEvidence(
          queryClient,
          notice.lastEvidenceId
        )
        navigate(
          candidate
            ? paths.dashboard.getHref({ candidate: candidate.id })
            : paths.camera.getHref(notice.device)
        )
        return
      }
      navigate(paths.sensors.getHref())
    },
    [navigate, queryClient]
  )
}
