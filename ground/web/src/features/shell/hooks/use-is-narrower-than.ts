import { type RefObject, useLayoutEffect, useState } from "react"

export function useIsNarrowerThan(
  target: RefObject<HTMLElement | null>,
  widthPx: number
) {
  const [narrow, setNarrow] = useState(false)

  useLayoutEffect(() => {
    const element = target.current
    if (!element || typeof ResizeObserver === "undefined") return
    const measure = () =>
      setNarrow(element.getBoundingClientRect().width < widthPx)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [target, widthPx])

  return narrow
}
