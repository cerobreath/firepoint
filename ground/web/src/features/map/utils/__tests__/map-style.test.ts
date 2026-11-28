import type { RasterSourceSpecification } from "maplibre-gl"
import { describe, expect, it, vi } from "vitest"

import {
  BASEMAP_ATTRIBUTION,
  BASEMAP_SOURCE,
  BASEMAPS,
  basemapLayerVisibility,
  basemapSprite,
  COPERNICUS_ATTRIBUTION,
  createBasemapErrorReporter,
  IMAGERY_DETAIL,
  initialStyle,
  PROTOMAPS_ATTRIBUTION,
} from "../map-style"

const ORIGIN = "http://ground.test:5173"
const OFFLINE_FONTS = [
  "Noto Sans Regular",
  "Noto Sans Medium",
  "Noto Sans Italic",
  "Noto Sans Devanagari Regular v1",
]

const styleOf = (basemap: (typeof BASEMAPS)[number] = "satellite") =>
  initialStyle(basemap, ORIGIN)

const urlsIn = (value: unknown) =>
  JSON.stringify(value).match(/[a-z]+:\/\/[^"\s]+/g) ?? []

const fontStacksIn = (value: unknown) =>
  new Set(JSON.stringify(value).match(/Noto Sans[A-Za-z0-9 ]*/g))

describe("basemap style", () => {
  it("loads every source, glyph and sprite from the local /basemap path", () => {
    for (const basemap of BASEMAPS) {
      const urls = urlsIn(styleOf(basemap))
      expect(urls.length).toBeGreaterThan(0)
      for (const url of urls)
        expect(url).toMatch(
          new RegExp(`^(pmtiles://)?${ORIGIN.replace(/\./g, "\\.")}/basemap/`)
        )
    }
  })

  it("keeps no internet tile service in the style", () => {
    const serialized = JSON.stringify(BASEMAPS.map((b) => styleOf(b)))
    for (const host of [
      "eox.at",
      "openstreetmap.org",
      "protomaps.github.io",
      "api.protomaps.com",
      "https://",
    ])
      expect(serialized).not.toContain(host)
  })

  it("reads the vector and imagery archives through the pmtiles protocol", () => {
    const { sources } = styleOf()
    expect(sources[BASEMAP_SOURCE.vector]).toMatchObject({
      type: "vector",
      url: `pmtiles://${ORIGIN}/basemap/kyiv-oblast.pmtiles`,
    })
    for (const id of [
      BASEMAP_SOURCE.imageryRegion,
      BASEMAP_SOURCE.imageryDetail,
    ])
      expect(sources[id]).toMatchObject({
        type: "raster",
        tiles: [
          `pmtiles://${ORIGIN}/basemap/s2-mosaic-2026q3.pmtiles/{z}/{x}/{y}`,
        ],
      })
  })

  it("stops imagery at z14 and overzooms above it", () => {
    const detail = styleOf().sources[
      BASEMAP_SOURCE.imageryDetail
    ] as RasterSourceSpecification
    expect(detail.maxzoom).toBe(14)
    expect(detail.bounds).toEqual(IMAGERY_DETAIL.bounds)
    const detailLayer = styleOf().layers.find(
      (layer) => layer.id === "satellite:imagery-detail"
    )
    expect(detailLayer).toMatchObject({ minzoom: 12 })
    expect(detailLayer).not.toHaveProperty("maxzoom")
  })

  it("credits Copernicus and OpenStreetMap on the sources and in the caption", () => {
    const { sources } = styleOf()
    expect(sources[BASEMAP_SOURCE.vector]).toHaveProperty(
      "attribution",
      PROTOMAPS_ATTRIBUTION
    )
    expect(sources[BASEMAP_SOURCE.imageryRegion]).toHaveProperty(
      "attribution",
      COPERNICUS_ATTRIBUTION
    )
    expect(COPERNICUS_ATTRIBUTION).toBe(
      "Contains modified Copernicus Sentinel data 2026 (Sentinel-2 L3 quarterly mosaic, CDSE)"
    )
    expect(BASEMAP_ATTRIBUTION.satellite).toContain(COPERNICUS_ATTRIBUTION)
    expect(BASEMAP_ATTRIBUTION.satellite).toContain("© OpenStreetMap")
    expect(BASEMAP_ATTRIBUTION.streets).toContain("Protomaps")
    expect(BASEMAP_ATTRIBUTION.streets).toContain("© OpenStreetMap")
  })

  it("asks only for fonts that the offline asset bundle ships", () => {
    for (const font of fontStacksIn(styleOf().layers))
      expect(OFFLINE_FONTS).toContain(font)
  })

  it("draws imagery between the vector ground and the labels on satellite", () => {
    const ids = styleOf().layers.map((layer) => layer.id)
    const imagery = ids.indexOf("satellite:imagery-region")
    expect(ids.indexOf("satellite:water")).toBeLessThan(imagery)
    expect(ids.indexOf("satellite:imagery-detail")).toBe(imagery + 1)
    expect(ids.indexOf("satellite:places_locality")).toBeGreaterThan(imagery)
    expect(ids.indexOf("satellite:background")).toBe(0)
  })

  it("shows only the chosen basemap and switches by visibility", () => {
    const visible = (basemap: (typeof BASEMAPS)[number]) =>
      styleOf(basemap)
        .layers.filter((layer) => layer.layout?.visibility === "visible")
        .map((layer) => layer.id)
    expect(
      visible("satellite").every((id) => id.startsWith("satellite:"))
    ).toBe(true)
    expect(visible("streets").every((id) => id.startsWith("streets:"))).toBe(
      true
    )
    const switched = basemapLayerVisibility("streets")
    expect(switched.map(({ id }) => id)).toEqual(
      styleOf().layers.map((layer) => layer.id)
    )
    expect(switched).toContainEqual({
      id: "satellite:imagery-region",
      visibility: "none",
    })
    expect(switched).toContainEqual({
      id: "streets:roads_major",
      visibility: "visible",
    })
  })

  it("uses the dark sprite under satellite labels and the light one for streets", () => {
    expect(basemapSprite("satellite", ORIGIN)).toBe(
      `${ORIGIN}/basemap/assets/sprites/v4/dark`
    )
    expect(styleOf("streets").sprite).toBe(
      `${ORIGIN}/basemap/assets/sprites/v4/light`
    )
    expect(styleOf().glyphs).toBe(
      `${ORIGIN}/basemap/assets/fonts/{fontstack}/{range}.pbf`
    )
  })
})

describe("basemap error reporter", () => {
  const notFound = new Error("Bad response code: 404")

  it("warns once per missing archive and keeps the map running", () => {
    const warn = vi.fn()
    const fail = vi.fn()
    const report = createBasemapErrorReporter(warn, fail)
    report({ error: notFound, sourceId: BASEMAP_SOURCE.imageryRegion })
    report({ error: notFound, sourceId: BASEMAP_SOURCE.imageryDetail })
    report({ error: notFound, sourceId: BASEMAP_SOURCE.imageryRegion })
    report({ error: notFound, sourceId: BASEMAP_SOURCE.vector })
    expect(warn).toHaveBeenCalledTimes(2)
    expect(warn.mock.calls[0][0]).toContain("/basemap/s2-mosaic-2026q3.pmtiles")
    expect(warn.mock.calls[1][0]).toContain("/basemap/kyiv-oblast.pmtiles")
    expect(fail).not.toHaveBeenCalled()
  })

  it("passes errors from other sources through", () => {
    const warn = vi.fn()
    const fail = vi.fn()
    const report = createBasemapErrorReporter(warn, fail)
    report({ error: notFound, sourceId: "heat" })
    report({ error: notFound })
    expect(fail).toHaveBeenCalledTimes(2)
    expect(warn).not.toHaveBeenCalled()
  })
})
