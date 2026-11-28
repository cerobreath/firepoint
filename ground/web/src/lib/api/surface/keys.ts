import type { BBox } from "../candidates/keys"

export type SurfaceParams = {
  minP?: number
  bbox?: BBox
  limit?: number
}

export const surfaceKeys = {
  all: ["surface"] as const,
  detail: (params: SurfaceParams = {}) => [...surfaceKeys.all, params] as const,
}
