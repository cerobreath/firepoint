import { useEffect, useRef } from "react"

import { type Binding, dispatch } from "@/lib/keys"

export function useKeyBindings(bindings: readonly Binding[], enabled = true) {
  const latest = useRef(bindings)
  useEffect(() => {
    latest.current = bindings
  })

  useEffect(() => {
    if (!enabled) return
    const onKeyDown = (event: KeyboardEvent) => {
      dispatch(event, latest.current)
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [enabled])
}
