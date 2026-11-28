import { cellToChildren, cellToParent, latLngToCell } from "h3-js"
import { describe, expect, it } from "vitest"

import {
  aggregateToResolution,
  cellWidthPx,
  FINEST_HEAT_RES,
  formatCellArea,
  heatClassOf,
  heatFeatures,
  MIN_CELL_PX,
  resolutionForZoom,
} from "../h3-aggregation"

const KYIV_LAT = 50.45

describe("resolution per zoom", () => {
  it("picks res 6 at the Figma overview scale (10 km ≈ 83 px)", () => {
    const zoom = Math.log2(
      (40_075_016.686 * Math.cos((KYIV_LAT * Math.PI) / 180)) / (512 * 120.5)
    )
    expect(resolutionForZoom(zoom, KYIV_LAT)).toBe(6)
  })

  it("chooses the finest resolution whose cell is at least 40 px wide", () => {
    for (const zoom of [6, 8, 10, 12, 14]) {
      const res = resolutionForZoom(zoom, KYIV_LAT)
      if (res < FINEST_HEAT_RES)
        expect(cellWidthPx(res + 1, zoom, KYIV_LAT)).toBeLessThan(MIN_CELL_PX)
      if (res > 4)
        expect(cellWidthPx(res, zoom, KYIV_LAT)).toBeGreaterThanOrEqual(
          MIN_CELL_PX
        )
    }
  })

  it("is monotonic and stops at res 10 when zoomed in", () => {
    const resolutions = [5, 7, 9, 11, 13, 15, 17, 19].map((zoom) =>
      resolutionForZoom(zoom, KYIV_LAT)
    )
    expect([...resolutions].sort((a, b) => a - b)).toEqual(resolutions)
    expect(resolutionForZoom(19, KYIV_LAT)).toBe(FINEST_HEAT_RES)
  })
})

describe("aggregation", () => {
  const cell = latLngToCell(49.7412, 30.6873, 10)
  const parent = cellToParent(cell, 6)

  it("gives each parent the max of its children", () => {
    const siblings = cellToChildren(cellToParent(cell, 9), 10).slice(0, 3)
    const cells = siblings.map((h3, index) => ({
      h3,
      p: [0.2, 0.8, 0.4][index],
    }))
    expect(aggregateToResolution(cells, 6)).toEqual([{ h3: parent, p: 0.8 }])
  })

  it("leaves cells already at the target resolution untouched", () => {
    expect(aggregateToResolution([{ h3: cell, p: 0.3 }], 10)).toEqual([
      { h3: cell, p: 0.3 },
    ])
  })

  it("drops cells below 1 % and classes the rest", () => {
    const far = latLngToCell(49.8, 30.1, 10)
    const collection = heatFeatures(
      [
        { h3: cell, p: 0.72 },
        { h3: far, p: 0.004 },
      ],
      6
    )
    expect(collection.features).toHaveLength(1)
    expect(collection.features[0].properties).toMatchObject({
      h3: parent,
      heatClass: 5,
    })
    expect(collection.features[0].geometry.coordinates[0]).toHaveLength(7)
  })
})

describe("class breaks", () => {
  it.each([
    [0.009, null],
    [0.01, 1],
    [0.049, 1],
    [0.05, 2],
    [0.15, 3],
    [0.349, 3],
    [0.35, 4],
    [0.699, 4],
    [0.7, 5],
    [1, 5],
  ])("p %f → class %s", (p, expected) => {
    expect(heatClassOf(p)).toBe(expected)
  })
})

describe("legend cell area", () => {
  it("reads 36 km² at res 6", () => {
    expect(formatCellArea(6)).toBe("36 km²")
    expect(formatCellArea(7)).toBe("5.2 km²")
    expect(formatCellArea(10)).toBe("0.015 km²")
  })
})
