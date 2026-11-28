import type { TargetAndTransition, Transition } from "framer-motion"

import { DURATION, productive, rowStaggerDelay } from "@/lib/motion"

export const ROW_ENTER_OFFSET_PX = 4

export const rowEnter = (
  index: number
): {
  initial: TargetAndTransition
  animate: TargetAndTransition
  transition: Transition
} => ({
  initial: { opacity: 0, y: ROW_ENTER_OFFSET_PX },
  animate: { opacity: 1, y: 0 },
  transition: { ...productive(DURATION.panel), delay: rowStaggerDelay(index) },
})
