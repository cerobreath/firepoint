import { DURATION, productive, productiveExit } from "@/lib/motion"

export const BANNER_HEIGHT_PX = 36

const enter = productive(DURATION.panel)
const exit = productiveExit(DURATION.panel)

export const bannerMotion = (reduceMotion: boolean) =>
  reduceMotion
    ? {
        initial: { opacity: 0 },
        animate: { opacity: 1, transition: enter },
        exit: { opacity: 0, transition: exit },
      }
    : {
        initial: { height: 0 },
        animate: { height: BANNER_HEIGHT_PX, transition: enter },
        exit: { height: 0, transition: exit },
      }

export const bannerContentMotion = (reduceMotion: boolean) =>
  reduceMotion
    ? {}
    : {
        initial: { y: -BANNER_HEIGHT_PX },
        animate: { y: 0, transition: enter },
        exit: { y: -BANNER_HEIGHT_PX, transition: exit },
      }
