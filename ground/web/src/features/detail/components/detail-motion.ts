import type { Transition, Variants } from "framer-motion"

import { DURATION, productive, productiveExit } from "@/lib/motion"

export const crossFade: Variants = {
  initial: { opacity: 0 },
  animate: { opacity: 1, transition: productive(DURATION.fast) },
  exit: { opacity: 0, transition: productiveExit(DURATION.fast) },
}

export const stateChange: Variants = {
  initial: { opacity: 0, y: 4 },
  animate: { opacity: 1, y: 0, transition: productive(DURATION.panel) },
  exit: { opacity: 0, transition: productiveExit(DURATION.fast) },
}

export const expand: Variants = {
  initial: { opacity: 0, height: 0 },
  animate: {
    opacity: 1,
    height: "auto",
    transition: productive(DURATION.panel),
  },
  exit: { opacity: 0, height: 0, transition: productiveExit(DURATION.panel) },
}

export const undoCountdown = (remainingMs: number): Transition => ({
  duration: remainingMs / 1000,
  ease: "linear",
})
