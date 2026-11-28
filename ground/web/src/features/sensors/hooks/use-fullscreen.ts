import { useCallback, useEffect, useRef, useState } from "react"

const fullscreenAvailable = () =>
  typeof document !== "undefined" && document.fullscreenEnabled === true

export function useFullscreen<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [active, setActive] = useState(false)

  useEffect(() => {
    const sync = () =>
      setActive(
        ref.current !== null && document.fullscreenElement === ref.current
      )
    document.addEventListener("fullscreenchange", sync)
    return () => document.removeEventListener("fullscreenchange", sync)
  }, [])

  const toggle = useCallback(() => {
    const element = ref.current
    if (!element || !fullscreenAvailable()) return
    const change = document.fullscreenElement
      ? document.exitFullscreen()
      : element.requestFullscreen()
    void change?.catch(() => undefined)
  }, [])

  return { ref, active, supported: fullscreenAvailable(), toggle }
}
