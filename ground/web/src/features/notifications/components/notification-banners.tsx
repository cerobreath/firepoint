import { AnimatePresence } from "framer-motion"
import { useEffect, useRef } from "react"
import { useNavigate } from "react-router"

import { paths } from "@/config/paths"

import { useConnectionLost } from "../hooks/use-connection-lost"
import { useDetectionBanner } from "../hooks/use-detection-banner"
import { recordConnection } from "../stores/notification-center"
import { bestRanked } from "../utils/detection-banner-policy"

import { BannerFrame, StaleGlyph } from "./banner-frame"
import { DetectionBanner } from "./detection-banner"

export function NotificationBanners() {
  const connectionLost = useConnectionLost()
  const { shown, close } = useDetectionBanner()
  const navigate = useNavigate()
  const wasLost = useRef(false)

  useEffect(() => {
    if (connectionLost === wasLost.current) return
    wasLost.current = connectionLost
    recordConnection(
      connectionLost ? "connection-lost" : "connection-restored",
      Date.now()
    )
  }, [connectionLost])

  const showDetection = () => {
    const target = bestRanked(shown)
    close()
    navigate(paths.dashboard.getHref({ candidate: target?.key }))
  }

  return (
    <div aria-live="polite" className="flex shrink-0 flex-col">
      <AnimatePresence initial={false}>
        {connectionLost && (
          <BannerFrame
            key="connection-lost"
            label="Connection lost"
            glyph={<StaleGlyph />}
            bottomLineClassName="bg-stale"
          >
            <span className="truncate">
              Connection to the ground station lost. Reconnecting…
            </span>
          </BannerFrame>
        )}
        {shown.length > 0 && (
          <DetectionBanner
            key="detection"
            arrivals={shown}
            onShow={showDetection}
            onClose={close}
          />
        )}
      </AnimatePresence>
    </div>
  )
}
