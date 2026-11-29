import { type CSSProperties, lazy, Suspense } from "react"

import { Toaster } from "@/components/ui/sonner"

import {
  MAX_VISIBLE_TOASTS,
  NOTIFICATION_TOASTER_ID,
  useThermalToasts,
} from "../hooks/use-thermal-toasts"

const ImageLightbox = lazy(() =>
  import("@/lib/image-lightbox").then((module) => ({
    default: module.ImageLightbox,
  }))
)

const noIndexChange = () => {}

const TOAST_STACK_OFFSET = { right: 20, bottom: 113 }
const TOAST_GAP_PX = 8
const TOAST_STACK_STYLE: CSSProperties & Record<"--width", string> = {
  "--width": "320px",
}

export function NotificationToaster() {
  const { lightbox } = useThermalToasts()
  return (
    <>
      <Toaster
        id={NOTIFICATION_TOASTER_ID}
        position="bottom-right"
        offset={TOAST_STACK_OFFSET}
        visibleToasts={MAX_VISIBLE_TOASTS}
        gap={TOAST_GAP_PX}
        expand
        style={TOAST_STACK_STYLE}
        containerAriaLabel="Detection notifications"
      />
      {lightbox && (
        <Suspense fallback={null}>
          <ImageLightbox
            {...lightbox}
            index={0}
            onIndexChange={noIndexChange}
          />
        </Suspense>
      )}
    </>
  )
}
