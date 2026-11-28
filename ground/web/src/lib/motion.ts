import type { Transition } from "framer-motion"

export const DURATION = {
  toggle: 0.11,
  fast: 0.15,
  panel: 0.24,
  page: 0.4,
  imagery: 0.7,
} as const

export const EASE = {
  productive: [0.2, 0, 0.38, 0.9],
  expressive: [0.4, 0.14, 0.3, 1],
} as const satisfies Record<string, [number, number, number, number]>

export const EXIT_FACTOR = 0.7

export const ROW_STAGGER_S = 0.02
export const MAX_STAGGERED_ROWS = 8

export const PULSE = {
  durationS: 1.2,
  scaleFrom: 1,
  scaleTo: 2.5,
  opacityFrom: 0.7,
} as const

export const UNDO_WINDOW_MS = 10_000

export const productive = (duration: number): Transition => ({
  duration,
  ease: EASE.productive,
})

export const productiveExit = (duration: number): Transition => ({
  duration: duration * EXIT_FACTOR,
  ease: EASE.productive,
})

export const rowStaggerDelay = (index: number) =>
  Math.min(index, MAX_STAGGERED_ROWS) * ROW_STAGGER_S
