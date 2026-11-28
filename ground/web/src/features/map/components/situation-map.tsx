import * as maplibregl from "maplibre-gl"
import type { GeoJSONSource, MapMouseEvent } from "maplibre-gl"
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url"
import { useEffect, useMemo, useRef, useState } from "react"

import { useAppTheme } from "@/hooks/use-app-theme"
import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { storeMapViewport } from "@/lib/map-viewport"
import { DURATION } from "@/lib/motion"
import type { Candidate, Surface } from "@/types/api"
import type { CoordinateFormat } from "@/utils/coordinates"

import { useNewDetectionPulse } from "../hooks/use-new-detection-pulse"
import {
  heatFeatures,
  resolutionForZoom,
  surfaceCells,
} from "../utils/h3-aggregation"
import {
  BASEMAP_ATTRIBUTION,
  type Basemap,
  baseLayer,
  basemapSource,
  dimColor,
  HEAT_PAINT,
  heatPalette,
  initialStyle,
  LAYER,
  SOURCE,
  WORLD_POLYGON,
} from "../utils/map-style"
import { mergeMarkers, type ProjectedMarker } from "../utils/marker-merge"
import { scaleBarFor } from "../utils/scale-bar"

import { MapLayerControl } from "./map-layer-control"
import { MapLegend } from "./map-legend"
import { MapMarker } from "./map-marker"
import { MapStatusBar } from "./map-status-bar"
import { MapZoomRail } from "./map-zoom-rail"

maplibregl.setWorkerUrl(workerUrl)

const INITIAL_CENTER: [number, number] = [30.6, 50.3]
const INITIAL_ZOOM = 8.7
const FIT_MAX_ZOOM = 12
const LOCATE_MIN_ZOOM = 12
const FIT_PADDING = { top: 64, right: 64, bottom: 48, left: 48 }
const VISIBLE_MARGIN_PX = 64
const EASE_MS = DURATION.page * 1000
const ZOOM_MS = DURATION.panel * 1000

type MapView = {
  zoom: number
  lng: number
  lat: number
  width: number
  height: number
}

type Position = { lng: number; lat: number }

const viewOf = (map: maplibregl.Map): MapView => {
  const center = map.getCenter()
  const container = map.getContainer()
  return {
    zoom: map.getZoom(),
    lng: center.lng,
    lat: center.lat,
    width: container.clientWidth,
    height: container.clientHeight,
  }
}

const isComfortablyVisible = (point: { x: number; y: number }, view: MapView) =>
  point.x >= VISIBLE_MARGIN_PX &&
  point.y >= VISIBLE_MARGIN_PX &&
  point.x <= view.width - VISIBLE_MARGIN_PX &&
  point.y <= view.height - VISIBLE_MARGIN_PX

type SituationMapProps = {
  candidates: Candidate[] | undefined
  surface: Surface | undefined
  selectedKey: string | null
  onSelect: (candidateKey: string) => void
}

export function SituationMap({
  candidates,
  surface,
  selectedKey,
  onSelect,
}: SituationMapProps) {
  const container = useRef<HTMLDivElement>(null)
  const fitted = useRef(false)
  const shownBasemap = useRef<Basemap>("satellite")
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const [view, setView] = useState<MapView | null>(null)
  const [heatResolution, setHeatResolution] = useState(() =>
    resolutionForZoom(INITIAL_ZOOM, INITIAL_CENTER[1])
  )
  const [cursor, setCursor] = useState<Position | null>(null)
  const [basemap, setBasemap] = useState<Basemap>("satellite")
  const [showHeat, setShowHeat] = useState(true)
  const [legendVisible, setLegendVisible] = useState(true)
  const [format, setFormat] = useState<CoordinateFormat>("DD")
  const reduceMotion = useShouldReduceMotion()
  const { theme } = useAppTheme()
  const { pulsing, finishPulse } = useNewDetectionPulse()

  useEffect(() => {
    if (!container.current) return
    const instance = new maplibregl.Map({
      container: container.current,
      style: initialStyle("satellite"),
      center: INITIAL_CENTER,
      zoom: INITIAL_ZOOM,
      attributionControl: false,
    })
    let frame = 0
    const syncView = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => setView(viewOf(instance)))
    }
    const syncResolution = () => {
      const current = viewOf(instance)
      setHeatResolution(resolutionForZoom(current.zoom, current.lat))
    }
    instance.on("style.load", () => {
      instance.addSource(SOURCE.dim, { type: "geojson", data: WORLD_POLYGON })
      instance.addLayer({
        id: LAYER.dim,
        type: "fill",
        source: SOURCE.dim,
        paint: { "fill-color": dimColor() },
      })
      instance.addSource(SOURCE.heat, {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      })
      instance.addLayer({
        id: LAYER.heat,
        type: "fill",
        source: SOURCE.heat,
        paint: HEAT_PAINT,
      })
      setMap(instance)
      setView(viewOf(instance))
      syncResolution()
    })
    instance.on("move", syncView)
    instance.on("resize", syncView)
    instance.on("zoomend", syncResolution)
    instance.on("moveend", () => {
      const bounds = instance.getBounds()
      storeMapViewport([
        bounds.getWest(),
        bounds.getSouth(),
        bounds.getEast(),
        bounds.getNorth(),
      ])
    })
    instance.on("mousemove", (event: MapMouseEvent) =>
      setCursor({ lng: event.lngLat.lng, lat: event.lngLat.lat })
    )
    instance.on("mouseout", () => setCursor(null))
    const resizeObserver = new ResizeObserver(() => instance.resize())
    resizeObserver.observe(container.current)
    return () => {
      resizeObserver.disconnect()
      cancelAnimationFrame(frame)
      instance.remove()
      setMap(null)
    }
  }, [])

  useEffect(() => {
    if (!map) return
    const frame = requestAnimationFrame(() =>
      map.setPaintProperty(LAYER.dim, "fill-color", dimColor())
    )
    return () => cancelAnimationFrame(frame)
  }, [map, theme])

  useEffect(() => {
    if (!map) return
    const palette = heatPalette()
    const collection = heatFeatures(surfaceCells(surface), heatResolution)
    const source = map.getSource<GeoJSONSource>(SOURCE.heat)
    source?.setData({
      ...collection,
      features: collection.features.map((feature) => ({
        ...feature,
        properties: {
          ...feature.properties,
          ...palette.get(feature.properties.heatClass),
        },
      })),
    })
  }, [map, surface, heatResolution])

  useEffect(() => {
    if (!map) return
    map.setLayoutProperty(
      LAYER.heat,
      "visibility",
      showHeat ? "visible" : "none"
    )
  }, [map, showHeat])

  useEffect(() => {
    if (!map || shownBasemap.current === basemap) return
    shownBasemap.current = basemap
    map.removeLayer(LAYER.base)
    map.removeSource(SOURCE.base)
    map.addSource(SOURCE.base, basemapSource(basemap))
    map.addLayer(baseLayer(), LAYER.dim)
  }, [map, basemap])

  useEffect(() => {
    if (!map || fitted.current || !candidates?.length) return
    fitted.current = true
    const bounds = new maplibregl.LngLatBounds()
    candidates.forEach((candidate) =>
      bounds.extend(candidate.properties.centroid)
    )
    map.fitBounds(bounds, {
      padding: FIT_PADDING,
      maxZoom: FIT_MAX_ZOOM,
      duration: 0,
    })
  }, [map, candidates])

  const selected = candidates?.find((candidate) => candidate.id === selectedKey)
  const selectedCentroid = selected?.properties.centroid

  useEffect(() => {
    if (!map || !selectedCentroid || !fitted.current) return
    const current = viewOf(map)
    if (isComfortablyVisible(map.project(selectedCentroid), current)) return
    map.easeTo({
      center: selectedCentroid,
      duration: reduceMotion ? 0 : EASE_MS,
    })
  }, [map, selectedCentroid, reduceMotion])

  const clusters = useMemo(() => {
    if (!map || !view || !candidates) return []
    const projected: ProjectedMarker[] = candidates.map((candidate) => {
      const point = map.project(candidate.properties.centroid)
      return {
        key: candidate.id,
        rank: candidate.properties.rank,
        score: candidate.properties.score,
        status: candidate.properties.status,
        x: point.x,
        y: point.y,
      }
    })
    return mergeMarkers(projected, selectedKey)
  }, [map, view, candidates, selectedKey])

  const zoomBy = (direction: 1 | -1) => {
    const options = { duration: reduceMotion ? 0 : ZOOM_MS }
    if (direction === 1) map?.zoomIn(options)
    else map?.zoomOut(options)
  }

  const locateSelected = () => {
    if (!map || !selectedCentroid) return
    map.easeTo({
      center: selectedCentroid,
      zoom: Math.max(map.getZoom(), LOCATE_MIN_ZOOM),
      duration: reduceMotion ? 0 : EASE_MS,
    })
  }

  const scale = scaleBarFor(
    view?.zoom ?? INITIAL_ZOOM,
    view?.lat ?? INITIAL_CENTER[1]
  )
  const position = cursor ?? (view ? { lng: view.lng, lat: view.lat } : null)

  return (
    <div className="relative size-full overflow-hidden bg-surface-0">
      <div ref={container} className="size-full" aria-label="Situation map" />
      <div
        aria-label="Detections on the map"
        className="pointer-events-none absolute inset-x-0 top-0 bottom-7 overflow-hidden"
      >
        {clusters.map((cluster) => (
          <MapMarker
            key={cluster.lead.key}
            cluster={cluster}
            x={cluster.lead.x}
            y={cluster.lead.y}
            containerWidth={view?.width ?? 0}
            selected={cluster.members.some(
              (member) => member.key === selectedKey
            )}
            pulsing={cluster.members.some((member) => pulsing.has(member.key))}
            onSelect={onSelect}
            onPulseEnd={() =>
              cluster.members.forEach((member) => finishPulse(member.key))
            }
          />
        ))}
      </div>
      <div className="absolute top-4 left-4">
        <MapLayerControl
          basemap={basemap}
          onBasemapChange={setBasemap}
          showHeat={showHeat}
          onShowHeatChange={setShowHeat}
        />
      </div>
      <div className="absolute top-4 right-4">
        <MapZoomRail
          onZoomIn={() => zoomBy(1)}
          onZoomOut={() => zoomBy(-1)}
          onLocate={locateSelected}
          canLocate={!!selectedCentroid}
          legendVisible={legendVisible}
          onLegendVisibleChange={setLegendVisible}
        />
      </div>
      <div
        data-testid="map-bottom-right"
        className="pointer-events-none absolute right-4 bottom-7 left-4 flex flex-col items-end gap-2"
      >
        {legendVisible && (
          <div className="pointer-events-auto">
            <MapLegend resolution={heatResolution} showHeat={showHeat} />
          </div>
        )}
        <p className="h-[18px] max-w-full truncate bg-surface-0 px-1.5 py-0.5 text-[13px] leading-[14px] text-text-2">
          {BASEMAP_ATTRIBUTION[basemap]}
        </p>
      </div>
      <div className="absolute inset-x-0 bottom-0">
        <MapStatusBar
          position={position}
          format={format}
          onFormatChange={setFormat}
          scale={scale}
        />
      </div>
    </div>
  )
}
