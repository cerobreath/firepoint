import { LazyMotion, MotionConfig } from "framer-motion"
import type { ReactNode } from "react"

const loadMotionFeatures = () =>
  import("./motion-features").then((module) => module.default)

export function MotionProvider({ children }: { children: ReactNode }) {
  return (
    <LazyMotion features={loadMotionFeatures}>
      <MotionConfig reducedMotion="user">{children}</MotionConfig>
    </LazyMotion>
  )
}
