import { type RefObject, useLayoutEffect, useReducer, useState } from "react"

const overflows = (element: HTMLElement) =>
  element.scrollWidth > element.clientWidth

export function useFitLevel(
  container: RefObject<HTMLElement | null>,
  watched: RefObject<HTMLElement | null>,
  maxLevel: number
) {
  const [level, setLevel] = useState(0)
  const [measurement, remeasure] = useReducer((count: number) => count + 1, 0)

  useLayoutEffect(() => {
    const element = container.current
    if (!element || typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(() => {
      setLevel(0)
      remeasure()
    })
    observer.observe(element)
    if (watched.current) observer.observe(watched.current)
    return () => observer.disconnect()
  }, [container, watched])

  useLayoutEffect(() => {
    const element = container.current
    if (!element || level >= maxLevel || !overflows(element)) return
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLevel(level + 1)
  }, [container, level, maxLevel, measurement])

  return level
}
