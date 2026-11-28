export type Point = readonly [number, number]

export const HERO_SIZE = { width: 880, height: 900 } as const
export const LOOP_MS = 14_000
export const LOOP_DELAY_MS = 1_200

const HOLD_UNTIL = 0.88
const GONE_AT = 0.96
const RING_SCALE = 96 / 18

export const LONGITUDES = [
  { x: 19, label: "29°54′E" },
  { x: 87, label: "30°00′E" },
  { x: 155, label: "30°06′E" },
  { x: 223, label: "30°12′E" },
  { x: 291, label: "30°18′E" },
  { x: 359, label: "30°24′E" },
  { x: 426, label: "30°30′E" },
  { x: 494, label: "30°36′E" },
  { x: 562, label: "30°42′E" },
  { x: 630, label: "30°48′E" },
  { x: 698, label: "30°54′E" },
  { x: 766, label: "31°00′E" },
  { x: 834, label: null },
] as const

export const LATITUDES = [
  { y: 22, label: null },
  { y: 129, label: "50°42′N" },
  { y: 236, label: "50°36′N" },
  { y: 343, label: "50°30′N" },
  { y: 450, label: "50°24′N" },
  { y: 557, label: "50°18′N" },
  { y: 663, label: "50°12′N" },
  { y: 769, label: "50°06′N" },
  { y: 875, label: null },
] as const

export const SWATH = {
  left: -34.4,
  fromY: -373,
  toY: 927,
  angleDeg: 12,
  length: 1000,
  band: 140,
  sweepEndsAt: 0.6,
} as const

export type HeatTone = "core" | "near" | "far"
export type HeatCell = { x: number; y: number; tone: HeatTone }

export const HEAT_FILL: Record<HeatTone, { color: string; opacity: number }> = {
  core: { color: "#8f96e3", opacity: 0.59 },
  near: { color: "#4272bc", opacity: 0.52 },
  far: { color: "#274e82", opacity: 0.46 },
}

export const HEX_PATH = "M39.6 17.15 29.7 34.29H9.9L0 17.15 9.9 0h19.8z"
export const PING_PATH =
  "M-4.5-4.5A4.5 4.5 0 0 1 4.5-4.5 4.5 4.5 0 0 1 4.5 4.5 4.5 4.5 0 0 1-4.5 4.5 4.5 4.5 0 0 1-4.5-4.5z"
export const HEAD_PATH = "M6 0-6 5.2-3.2 0-6-5.2z"

export type Ping = {
  id: string
  center: Point
  appearsAt: number
  heatAt: number
  cells: HeatCell[]
}

export const PINGS: Ping[] = [
  {
    id: "ping-1",
    center: [300, 250],
    appearsAt: 0.22,
    heatAt: 0.28,
    cells: [
      { x: 313.2, y: 213.8, tone: "near" },
      { x: 280.2, y: 270.96, tone: "far" },
      { x: 247.2, y: 213.8, tone: "near" },
      { x: 280.2, y: 232.85, tone: "core" },
    ],
  },
  {
    id: "ping-3",
    center: [735, 330],
    appearsAt: 0.34,
    heatAt: 0.44,
    cells: [
      { x: 748.2, y: 331.9, tone: "far" },
      { x: 715.2, y: 274.75, tone: "near" },
      { x: 682.2, y: 331.9, tone: "near" },
      { x: 715.2, y: 312.85, tone: "core" },
    ],
  },
  {
    id: "ping-2",
    center: [690, 660],
    appearsAt: 0.5,
    heatAt: 0.58,
    cells: [
      { x: 637.2, y: 623.8, tone: "near" },
      { x: 703.2, y: 623.8, tone: "near" },
      { x: 670.2, y: 642.85, tone: "core" },
    ],
  },
]

export type Track = {
  id: string
  points: readonly Point[]
  drawFrom: number
  drawTo: number
}

export const TRACKS: Track[] = [
  {
    id: "track-a",
    points: [
      [880, 140],
      [760, 210],
      [640, 300],
      [548, 400],
    ],
    drawFrom: 0.14,
    drawTo: 0.34,
  },
  {
    id: "track-c",
    points: [
      [486.75, 0],
      [500.75, 120],
      [520.75, 230],
    ],
    drawFrom: 0.36,
    drawTo: 0.52,
  },
  {
    id: "track-b",
    points: [
      [880, 610],
      [770, 560],
      [660, 520],
      [580, 470],
    ],
    drawFrom: 0.4,
    drawTo: 0.58,
  },
]

export const pointsToPath = (points: readonly Point[]) =>
  points.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x} ${y}`).join(" ")

const translate = ([x, y]: Point, deg = 0) =>
  `translate(${x}px, ${y}px) rotate(${deg}deg)`

export const swathTransform = (y: number) =>
  translate([SWATH.left, y], SWATH.angleDeg)

export const visibleBetween = (from: number, to: number): Keyframe[] => [
  { offset: 0, opacity: 0 },
  { offset: from, opacity: 0 },
  { offset: to, opacity: 1 },
  { offset: HOLD_UNTIL, opacity: 1 },
  { offset: GONE_AT, opacity: 0 },
  { offset: 1, opacity: 0 },
]

export const swathKeyframes = (): Keyframe[] => [
  { offset: 0, transform: swathTransform(SWATH.fromY) },
  { offset: SWATH.sweepEndsAt, transform: swathTransform(SWATH.toY) },
  { offset: 1, transform: swathTransform(SWATH.toY) },
]

export const markerKeyframes = (at: number): Keyframe[] => [
  { offset: 0, opacity: 0, transform: "scale(0.4)" },
  { offset: at, opacity: 0, transform: "scale(0.4)" },
  { offset: at + 0.012, opacity: 1, transform: "scale(1.15)" },
  { offset: at + 0.02, opacity: 1, transform: "scale(1)" },
  { offset: HOLD_UNTIL, opacity: 1, transform: "scale(1)" },
  { offset: GONE_AT, opacity: 0, transform: "scale(1)" },
  { offset: 1, opacity: 0, transform: "scale(1)" },
]

export const ringKeyframes = (at: number): Keyframe[] => [
  { offset: 0, opacity: 0, transform: "scale(1)" },
  { offset: at, opacity: 0.9, transform: "scale(1)" },
  { offset: at + 0.1, opacity: 0, transform: `scale(${RING_SCALE})` },
  { offset: 1, opacity: 0, transform: `scale(${RING_SCALE})` },
]

export const trailRevealKeyframes = (track: Track): Keyframe[] => [
  { offset: 0, strokeDashoffset: 1 },
  { offset: track.drawFrom, strokeDashoffset: 1 },
  { offset: track.drawTo, strokeDashoffset: 0 },
  { offset: 1, strokeDashoffset: 0 },
]

const angleOf = ([x1, y1]: Point, [x2, y2]: Point) =>
  (Math.atan2(y2 - y1, x2 - x1) * 180) / Math.PI

export const headKeyframes = (track: Track): Keyframe[] => {
  const { points, drawFrom, drawTo } = track
  const segments = points.slice(1).map((to, i) => ({
    to,
    length: Math.hypot(to[0] - points[i][0], to[1] - points[i][1]),
    angle: angleOf(points[i], to),
  }))
  const total = segments.reduce((sum, s) => sum + s.length, 0)
  const frames: Keyframe[] = [
    { offset: 0, transform: translate(points[0], segments[0].angle) },
    { offset: drawFrom, transform: translate(points[0], segments[0].angle) },
  ]
  let travelled = 0
  segments.forEach((segment, i) => {
    travelled += segment.length
    const offset = drawFrom + ((drawTo - drawFrom) * travelled) / total
    frames.push({ offset, transform: translate(segment.to, segment.angle) })
    const next = segments[i + 1]
    if (next)
      frames.push({ offset, transform: translate(segment.to, next.angle) })
  })
  const last = segments[segments.length - 1]
  frames.push({ offset: 1, transform: translate(last.to, last.angle) })
  return frames
}

export const headRestTransform = (track: Track) =>
  translate(track.points[0], angleOf(track.points[0], track.points[1]))

export type ScenarioAnimation = { target: string; keyframes: Keyframe[] }

export const scenarioAnimations = (): ScenarioAnimation[] => [
  { target: "swath", keyframes: swathKeyframes() },
  ...PINGS.flatMap((ping) => [
    { target: `${ping.id}-marker`, keyframes: markerKeyframes(ping.appearsAt) },
    { target: `${ping.id}-ring`, keyframes: ringKeyframes(ping.appearsAt) },
    {
      target: `${ping.id}-heat`,
      keyframes: visibleBetween(ping.heatAt, ping.heatAt + 0.05),
    },
  ]),
  ...TRACKS.flatMap((track) => [
    {
      target: `${track.id}-trail`,
      keyframes: visibleBetween(track.drawFrom, track.drawFrom + 0.005),
    },
    { target: `${track.id}-reveal`, keyframes: trailRevealKeyframes(track) },
    {
      target: `${track.id}-head`,
      keyframes: visibleBetween(track.drawFrom, track.drawFrom + 0.01),
    },
    { target: `${track.id}-head-path`, keyframes: headKeyframes(track) },
  ]),
]
