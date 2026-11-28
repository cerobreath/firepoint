import { renderHook } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { useShouldReduceMotion } from "../use-should-reduce-motion"

describe("useShouldReduceMotion", () => {
  it("is a plain boolean even before the media query resolves", () => {
    const { result } = renderHook(() => useShouldReduceMotion())
    expect(typeof result.current).toBe("boolean")
  })
})
