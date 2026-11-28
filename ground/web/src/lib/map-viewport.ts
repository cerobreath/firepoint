import { z } from "zod"

import type { BBox } from "./api/candidates/keys"

export const MAP_VIEWPORT_STORAGE_KEY = "emergencysky.map-viewport"

const longitude = z.number().min(-180).max(180)
const latitude = z.number().min(-90).max(90)
const bboxSchema = z.tuple([longitude, latitude, longitude, latitude])

export function storeMapViewport(bbox: BBox) {
  sessionStorage.setItem(MAP_VIEWPORT_STORAGE_KEY, JSON.stringify(bbox))
}

export function readMapViewport(): BBox | null {
  const raw = sessionStorage.getItem(MAP_VIEWPORT_STORAGE_KEY)
  if (!raw) return null
  try {
    const parsed = bboxSchema.safeParse(JSON.parse(raw))
    return parsed.success ? parsed.data : null
  } catch {
    return null
  }
}
