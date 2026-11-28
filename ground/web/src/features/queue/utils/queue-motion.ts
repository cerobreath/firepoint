import type { Variants } from "framer-motion"

import {
  DURATION,
  productive,
  productiveExit,
  rowStaggerDelay,
} from "@/lib/motion"

export const PANEL_WIDTH_PX = 360
export const RAIL_WIDTH_PX = 48

export const PANEL_WIDTH_TRANSITION_CLASS =
  "transition-[width] duration-240 ease-[cubic-bezier(0.2,0,0.38,0.9)] motion-reduce:transition-none"

export const queueRowVariants: Variants = {
  hidden: { opacity: 0, y: 4 },
  visible: (index: number) => ({
    opacity: 1,
    y: 0,
    transition: {
      ...productive(DURATION.panel),
      delay: rowStaggerDelay(index),
    },
  }),
  exit: { opacity: 0, transition: productiveExit(DURATION.panel) },
}

export const selectionTransition = productive(DURATION.fast)
