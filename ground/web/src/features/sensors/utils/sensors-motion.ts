import { DURATION, productive, productiveExit } from "@/lib/motion"

const PANE_OFFSET_PX = 24

export const diagnosticsPaneMotion = (reduceMotion: boolean) => ({
  initial: reduceMotion ? { opacity: 0 } : { opacity: 0, x: PANE_OFFSET_PX },
  animate: { opacity: 1, x: 0, transition: productive(DURATION.panel) },
  exit: reduceMotion
    ? { opacity: 0, transition: productiveExit(DURATION.panel) }
    : {
        opacity: 0,
        x: PANE_OFFSET_PX,
        transition: productiveExit(DURATION.panel),
      },
})
