import type { CSSProperties } from "react"

import { Toaster } from "@/components/ui/sonner"

import {
  MAX_VISIBLE_TOASTS,
  NOTIFICATION_TOASTER_ID,
  useThermalToasts,
} from "../hooks/use-thermal-toasts"

const TOAST_STACK_OFFSET = { right: 20, bottom: 113 }
const TOAST_GAP_PX = 8
const TOAST_STACK_STYLE: CSSProperties & Record<"--width", string> = {
  "--width": "320px",
}

export function NotificationToaster() {
  useThermalToasts()
  return (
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
  )
}
