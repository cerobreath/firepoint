import { type RefObject, useEffect, useRef } from "react"

import {
  LOOP_DELAY_MS,
  LOOP_MS,
  scenarioAnimations,
} from "../utils/hero-scenario"

export const canAnimate = () =>
  typeof Element !== "undefined" &&
  typeof Element.prototype.animate === "function"

export function useScenarioLoop(
  root: RefObject<SVGSVGElement | null>,
  { enabled, paused }: { enabled: boolean; paused: boolean }
) {
  const running = useRef<Animation[]>([])

  useEffect(() => {
    const svg = root.current
    if (!enabled || !svg || !canAnimate()) return
    running.current = scenarioAnimations().flatMap(({ target, keyframes }) => {
      const element = svg.querySelector(`[data-anim="${target}"]`)
      return element
        ? [
            element.animate(keyframes, {
              duration: LOOP_MS,
              delay: LOOP_DELAY_MS,
              iterations: Infinity,
              fill: "both",
            }),
          ]
        : []
    })
    return () => {
      running.current.forEach((a) => a.cancel())
      running.current = []
    }
  }, [root, enabled])

  useEffect(() => {
    running.current.forEach((a) => (paused ? a.pause() : a.play()))
  }, [paused, enabled])
}
