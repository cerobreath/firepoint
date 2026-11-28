import { type RefObject, useLayoutEffect } from "react"

export const FIT_ATTRIBUTE = "data-fit"

const overflows = (element: HTMLElement) =>
  element.scrollWidth > element.clientWidth

const fitToWidth = (element: HTMLElement, maxLevel: number) => {
  let level = 0
  element.setAttribute(FIT_ATTRIBUTE, String(level))
  while (level < maxLevel && overflows(element)) {
    level += 1
    element.setAttribute(FIT_ATTRIBUTE, String(level))
  }
}

export function useFitToWidth(
  container: RefObject<HTMLElement | null>,
  content: RefObject<HTMLElement | null>,
  maxLevel: number
) {
  useLayoutEffect(() => {
    const element = container.current
    if (!element) return
    const fit = () => fitToWidth(element, maxLevel)
    fit()
    if (typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(fit)
    observer.observe(element)
    if (content.current) observer.observe(content.current)
    return () => observer.disconnect()
  }, [container, content, maxLevel])
}
