import { useReducedMotion } from "framer-motion"

export function useShouldReduceMotion(): boolean {
  return Boolean(useReducedMotion())
}
