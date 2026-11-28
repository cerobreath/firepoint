import type { TargetAndTransition, Transition } from "framer-motion"

import { DURATION, productive } from "@/lib/motion"

export const freshEntry = (
  fresh: boolean
): {
  initial: TargetAndTransition | false
  animate: TargetAndTransition
  transition: Transition
} => ({
  initial: fresh ? { opacity: 0 } : false,
  animate: { opacity: 1 },
  transition: productive(DURATION.panel),
})
