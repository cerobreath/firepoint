import * as maplibregl from "maplibre-gl"
import type { GeoJSONSource, MapMouseEvent } from "maplibre-gl"
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url"
import { useEffect, useMemo, useRef, useState } from "react"
import { createPortal } from "react-dom"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { paths } from "@/config/paths"
import { useAppTheme } from "@/hooks/use-app-theme"
import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { useDevices } from "@/lib/api/devices/get-devices"
import { useSites } from "@/lib/api/sites/get-sites"
import { storeMapViewport } from "@/lib/map-viewport"
import { DURATION } from "@/lib/motion"
import type { Candidate, Surface } from "@/types/api"
import type { CoordinateFormat } from "@/utils/coordinates"
import { accessStateOf } from "@/utils/passability"

import { useNewDetectionPulse } from "../hooks/use-new-detection-pulse"
import {
  heatFeaturesForAllResolutions,
  resolutionForZoom,
  resolutionZoomRanges,
  surfaceCells,
} from "../utils/h3-aggregation"
import {
  BASEMAP_ATTRIBUTION,
  type Basemap,
  basemapLayerVisibility,
  basemapSprite,
  createBasemapErrorReporter,
  dimColor,
  HEAT_PAINT,
  heatLayerId,
  heatPalette,
  initialStyle,
  LAYER,
  SOURCE,
  WORLD_POLYGON,
} from "../utils/map-style"
import { MarkerHosts } from "../utils/marker-hosts"
import { mergeMarkers, type ProjectedMarker } from "../utils/marker-merge"
import { registerPmtilesProtocol } from "../utils/pmtiles-protocol"
import { scaleBarFor } from "../utils/scale-bar"

import { MapLayerControl } from "./map-layer-control"
import { MapLegend } from "./map-legend"
import { MapMarker } from "./map-marker"
import { MapStatusBar } from "./map-status-bar"
import { MapZoomRail } from "./map-zoom-rail"

maplibregl.setWorkerUrl(workerUrl)
registerPmtilesProtocol(maplibregl.addProtocol)

const INITIAL_CENTER: [number, number] = [30.6, 50.3]
const INITIAL_ZOOM = 8.7
const FIT_MAX_ZOOM = 12
const LOCATE_MIN_ZOOM = 12
const FIT_PADDING = { top: 64, right: 64, bottom: 48, left: 48 }
const VISIBLE_MARGIN_PX = 64
const EASE_MS = DURATION.page * 1000
const ZOOM_MS = DURATION.panel * 1000
const RANGE_RECALC_LATITUDE_DEG = 1
const GEOLOCATION_TIMEOUT_MS = 10_000
const GEOLOCATION_MAX_AGE_MS = 60_000
const PERMISSION_DENIED = 1

type OwnPosition = { lng: number; lat: number; accuracyM: number }

const accuracyCircle = ({ lng, lat, accuracyM }: OwnPosition) => {
  const steps = 64
  const latRadius = accuracyM / 111_320
  const lngRadius = latRadius / Math.cos((lat * Math.PI) / 180)
  const ring = Array.from({ length: steps + 1 }, (_, index) => {
    const angle = (index / steps) * 2 * Math.PI
    return [lng + lngRadius * Math.cos(angle), lat + latRadius * Math.sin(angle)]
  })
  return {
    type: "Feature" as const,
    properties: {},
    geometry: { type: "Polygon" as const, coordinates: [ring] },
  }
}

const CROSS_GLYPH =
  '<svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true"><path d="M10 3v14M3 10h14" stroke="#12110D" stroke-width="5" stroke-linecap="round"/><path d="M10 3v14M3 10h14" stroke="#E6DCC3" stroke-width="2" stroke-linecap="round"/></svg>'

const groundNodeElement = (
  label: string,
  online: boolean,
  onOpen: () => void
) => {
  const element = document.createElement("button")
  element.type = "button"
  element.setAttribute("aria-label", `Ground node ${label}, open live camera`)
  element.style.cssText = `display:flex;flex-direction:row-reverse;align-items:center;gap:4px;background:none;border:0;padding:0;cursor:pointer;z-index:0;opacity:${online ? 1 : 0.5}`
  element.innerHTML = CROSS_GLYPH
  const plate = document.createElement("span")
  plate.textContent = label
  plate.style.cssText =
    "font:13px/16px B612,sans-serif;color:#ECE6D6;background:rgba(18,17,13,.75);padding:2px 4px;border-radius:2px;white-space:nowrap"
  element.appendChild(plate)
  element.addEventListener("click", (event) => {
    event.stopPropagation()
    onOpen()
  })
  return element
}

const SITE_GLYPH =
  '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><rect x="2.5" y="2.5" width="11" height="11" fill="#12110D" stroke="#12110D" stroke-width="4"/><rect x="2.5" y="2.5" width="11" height="11" fill="none" stroke="#E6DCC3" stroke-width="1.5"/><path d="M8 5v6M5 8h6" stroke="#E6DCC3" stroke-width="1.5"/></svg>'

const SITE_KIND_NAME: Record<string, string> = {
  aid_delivery: "aid delivery",
  emergency: "emergency response",
  health: "health",
}

const siteElement = (name: string, kind: string) => {
  const element = document.createElement("div")
  element.setAttribute("role", "img")
  element.setAttribute(
    "aria-label",
    `Designated ${SITE_KIND_NAME[kind] ?? kind.replace(/_/g, " ")} site ${name}`
  )
  element.dataset.site = name
  element.style.cssText =
    "display:flex;align-items:center;gap:4px;pointer-events:none;z-index:0"
  element.innerHTML = SITE_GLYPH
  const plate = document.createElement("span")
  plate.textContent = name
  plate.style.cssText =
    "font:12px/14px B612,sans-serif;color:#ECE6D6;background:rgba(18,17,13,.6);padding:1px 4px;border-radius:2px;white-space:nowrap"
  element.appendChild(plate)
  return element
}

const ownPositionElement = () => {
  const element = document.createElement("div")
  element.setAttribute("aria-label", "Your location")
  element.style.cssText =
    "width:14px;height:14px;border-radius:9999px;background:#E6DCC3;box-shadow:0 0 0 2px #12110D"
  return element
}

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
  const [clusterZoom, setClusterZoom] = useState(INITIAL_ZOOM)
  const markerHosts = useMemo(() => new MarkerHosts(), [])
  const easedKey = useRef<string | null>(null)
  const [ownPosition, setOwnPosition] = useState<OwnPosition | null>(null)
  const devices = useDevices()
  const sites = useSites()
  const navigate = useNavigate()
  const [locating, setLocating] = useState(false)
  const [cursor, setCursor] = useState<Position | null>(null)
  const [basemap, setBasemap] = useState<Basemap>("satellite")
  const [showHeat, setShowHeat] = useState(true)
  const [format, setFormat] = useState<CoordinateFormat>("DD")
  const reduceMotion = useShouldReduceMotion()
  const { theme } = useAppTheme()
  const { pulsing, finishPulse } = useNewDetectionPulse()

  useEffect(() => {
    if (!container.current) return
    const instance = new maplibregl.Map({
      container: container.current,
      style: initialStyle("satellite", window.location.origin),
      center: INITIAL_CENTER,
      zoom: INITIAL_ZOOM,
      attributionControl: false,
    })
    let frame = 0
    let rangeLatitude = INITIAL_CENTER[1]
    const syncView = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const current = viewOf(instance)
        setView(current)
        setHeatResolution(resolutionForZoom(current.zoom, current.lat))
      })
    }
    const applyHeatZoomRanges = (latitude: number) => {
      rangeLatitude = latitude
      for (const { res, minzoom, maxzoom } of resolutionZoomRanges(latitude))
        instance.setLayerZoomRange(heatLayerId(res), minzoom, maxzoom)
    }
    const settle = () => {
      const current = viewOf(instance)
      setClusterZoom(current.zoom)
      if (Math.abs(current.lat - rangeLatitude) > RANGE_RECALC_LATITUDE_DEG)
        applyHeatZoomRanges(current.lat)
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
      for (const { res, minzoom, maxzoom } of resolutionZoomRanges(
        rangeLatitude
      ))
        instance.addLayer({
          id: heatLayerId(res),
          type: "fill",
          source: SOURCE.heat,
          filter: ["==", ["get", "res"], res],
          minzoom,
          maxzoom,
          paint: HEAT_PAINT,
        })
      instance.addSource(SOURCE.nodeAccuracy, {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      })
      instance.addLayer({
        id: LAYER.nodeAccuracy,
        type: "line",
        source: SOURCE.nodeAccuracy,
        paint: {
          "line-color": "#E6DCC3",
          "line-opacity": 0.7,
          "line-width": 1,
          "line-dasharray": [3, 3],
        },
      })
      instance.addSource(SOURCE.ownAccuracy, {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      })
      instance.addLayer({
        id: LAYER.ownAccuracy,
        type: "fill",
        source: SOURCE.ownAccuracy,
        paint: { "fill-color": "#E6DCC3", "fill-opacity": 0.12 },
      })
      setMap(instance)
      syncView()
      settle()
    })
    instance.on("error", createBasemapErrorReporter())
    instance.on("move", syncView)
    instance.on("resize", syncView)
    instance.on("resize", settle)
    instance.on("moveend", settle)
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
    const resizeObserver = new ResizeObserver(() => {
      instance.resize()
      instance.redraw()
    })
    resizeObserver.observe(container.current)
    return () => {
      resizeObserver.disconnect()
      cancelAnimationFrame(frame)
      markerHosts.detach()
      instance.remove()
      setMap(null)
    }
  }, [markerHosts])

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
    const collection = heatFeaturesForAllResolutions(surfaceCells(surface))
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
  }, [map, surface])

  useEffect(() => {
    if (!map) return
    for (const { res } of resolutionZoomRanges(INITIAL_CENTER[1]))
      map.setLayoutProperty(
        heatLayerId(res),
        "visibility",
        showHeat ? "visible" : "none"
      )
  }, [map, showHeat])

  useEffect(() => {
    if (!map || shownBasemap.current === basemap) return
    shownBasemap.current = basemap
    map.setSprite(basemapSprite(basemap, window.location.origin))
    for (const { id, visibility } of basemapLayerVisibility(basemap))
      map.setLayoutProperty(id, "visibility", visibility)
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
    if (!map || !selectedKey || !selectedCentroid || !fitted.current) return
    if (easedKey.current === selectedKey) return
    easedKey.current = selectedKey
    const current = viewOf(map)
    if (isComfortablyVisible(map.project(selectedCentroid), current)) return
    map.easeTo({
      center: selectedCentroid,
      duration: reduceMotion ? 0 : EASE_MS,
    })
  }, [map, selectedKey, selectedCentroid, reduceMotion])

  const clusters = useMemo(() => {
    if (!map || !candidates || clusterZoom < 0) return []
    const projected: ProjectedMarker[] = candidates.map((candidate) => {
      const point = map.project(candidate.properties.centroid)
      return {
        key: candidate.id,
        rank: candidate.properties.rank,
        score: candidate.properties.score,
        status: candidate.properties.status,
        access: accessStateOf(candidate.properties),
        x: point.x,
        y: point.y,
      }
    })
    return mergeMarkers(projected, selectedKey)
  }, [map, clusterZoom, candidates, selectedKey])

  useEffect(() => {
    if (!map) return
    const centroidByKey = new Map(
      (candidates ?? []).map((candidate) => [
        candidate.id,
        candidate.properties.centroid,
      ])
    )
    markerHosts.place(
      map,
      clusters.flatMap((cluster) => {
        const lngLat = centroidByKey.get(cluster.lead.key)
        if (!lngLat) return []
        return [
          {
            key: cluster.lead.key,
            lngLat,
            raised: cluster.members.some((member) => member.key === selectedKey),
          },
        ]
      })
    )
  }, [map, markerHosts, clusters, candidates, selectedKey])

  useEffect(() => {
    if (!map || !ownPosition) return
    map
      .getSource<GeoJSONSource>(SOURCE.ownAccuracy)
      ?.setData(accuracyCircle(ownPosition))
    const marker = new maplibregl.Marker({
      element: ownPositionElement(),
      anchor: "center",
    })
      .setLngLat([ownPosition.lng, ownPosition.lat])
      .addTo(map)
    return () => {
      marker.remove()
    }
  }, [map, ownPosition])

  const groundNodes = useMemo(
    () =>
      (devices.data ?? []).flatMap((device) => {
        const site = device.status?.site
        if (!site || device.revoked_at) return []
        return [
          {
            id: device.device_id,
            label: device.label ?? device.device_id,
            online: device.state === "online",
            site,
          },
        ]
      }),
    [devices.data]
  )

  useEffect(() => {
    if (!map) return
    map.getSource<GeoJSONSource>(SOURCE.nodeAccuracy)?.setData({
      type: "FeatureCollection",
      features: groundNodes.map(({ site }) =>
        accuracyCircle({
          lng: site.lon,
          lat: site.lat,
          accuracyM: site.uncertainty_m,
        })
      ),
    })
    const markers = groundNodes.map(({ id, label, online, site }) =>
      new maplibregl.Marker({
        element: groundNodeElement(label, online, () =>
          navigate(paths.camera.getHref(id))
        ),
        anchor: "right",
        offset: [10, 0],
      })
        .setLngLat([site.lon, site.lat])
        .addTo(map)
    )
    return () => markers.forEach((marker) => marker.remove())
  }, [map, groundNodes, navigate])

  useEffect(() => {
    if (!map) return
    const markers = (sites.data?.features ?? []).map((site) =>
      new maplibregl.Marker({
        element: siteElement(site.properties.name, site.properties.kind),
        anchor: "left",
        offset: [-8, 0],
      })
        .setLngLat(site.geometry.coordinates)
        .addTo(map)
    )
    return () => markers.forEach((marker) => marker.remove())
  }, [map, sites.data])

  const showMyLocation = () => {
    if (!("geolocation" in navigator)) {
      toast.error("Location is not available in this browser.")
      return
    }
    setLocating(true)
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setLocating(false)
        setOwnPosition({
          lng: coords.longitude,
          lat: coords.latitude,
          accuracyM: coords.accuracy,
        })
        map?.easeTo({
          center: [coords.longitude, coords.latitude],
          zoom: Math.max(map.getZoom(), LOCATE_MIN_ZOOM),
          duration: reduceMotion ? 0 : EASE_MS,
        })
      },
      (error) => {
        setLocating(false)
        toast.error(
          error.code === PERMISSION_DENIED
            ? "Location access was denied."
            : "Your location could not be determined."
        )
      },
      {
        enableHighAccuracy: true,
        timeout: GEOLOCATION_TIMEOUT_MS,
        maximumAge: GEOLOCATION_MAX_AGE_MS,
      }
    )
  }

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
      <div
        ref={container}
        className="isolate size-full"
        aria-label="Situation map"
      />
      {clusters.map((cluster) =>
        createPortal(
          <MapMarker
            cluster={cluster}
            x={cluster.lead.x}
            containerWidth={view?.width ?? 0}
            selected={cluster.members.some(
              (member) => member.key === selectedKey
            )}
            pulsing={cluster.members.some((member) => pulsing.has(member.key))}
            onSelect={onSelect}
            onPulseEnd={() =>
              cluster.members.forEach((member) => finishPulse(member.key))
            }
          />,
          markerHosts.elementFor(cluster.lead.key),
          cluster.lead.key
        )
      )}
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
          onShowMyLocation={showMyLocation}
          myLocationShown={!!ownPosition}
          locating={locating}
        />
      </div>
      <div
        data-testid="map-bottom-right"
        className="pointer-events-none absolute right-4 bottom-7 left-4 flex flex-col items-end gap-2"
      >
        <div className="pointer-events-auto">
          <MapLegend resolution={heatResolution} showHeat={showHeat} />
        </div>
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
