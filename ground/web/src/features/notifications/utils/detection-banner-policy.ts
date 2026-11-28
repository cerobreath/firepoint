export const HIGH_PRIORITY_MAX_RANK = 3
export const BANNER_WINDOW_MS = 10 * 60_000

export type Arrival = { key: string; rank: number }

export type DetectionBannerState = {
  shown: Arrival[]
  held: Arrival[]
  closedKeys: readonly string[]
  lastShownAt: number | null
}

export type DetectionBannerAction =
  | { type: "arrived"; arrival: Arrival; at: number }
  | { type: "retired"; key: string }
  | { type: "closed" }
  | { type: "window-elapsed"; at: number }

export const initialDetectionBannerState: DetectionBannerState = {
  shown: [],
  held: [],
  closedKeys: [],
  lastShownAt: null,
}

export const isHighPriority = (rank: number | undefined): rank is number =>
  rank !== undefined && rank >= 1 && rank <= HIGH_PRIORITY_MAX_RANK

const windowOpen = (state: DetectionBannerState, at: number) =>
  state.lastShownAt !== null && at - state.lastShownAt < BANNER_WINDOW_MS

const knows = (state: DetectionBannerState, key: string) =>
  state.closedKeys.includes(key) ||
  state.shown.some((arrival) => arrival.key === key) ||
  state.held.some((arrival) => arrival.key === key)

const withoutKey = (arrivals: Arrival[], key: string) =>
  arrivals.filter((arrival) => arrival.key !== key)

export const heldUntil = (state: DetectionBannerState) =>
  state.held.length > 0 && state.lastShownAt !== null
    ? state.lastShownAt + BANNER_WINDOW_MS
    : null

export function detectionBannerReducer(
  state: DetectionBannerState,
  action: DetectionBannerAction
): DetectionBannerState {
  switch (action.type) {
    case "arrived": {
      if (knows(state, action.arrival.key)) return state
      if (state.shown.length > 0)
        return { ...state, shown: [...state.shown, action.arrival] }
      if (windowOpen(state, action.at))
        return { ...state, held: [...state.held, action.arrival] }
      return { ...state, shown: [action.arrival], lastShownAt: action.at }
    }
    case "retired":
      return {
        ...state,
        shown: withoutKey(state.shown, action.key),
        held: withoutKey(state.held, action.key),
      }
    case "closed":
      return {
        ...state,
        shown: [],
        closedKeys: [
          ...state.closedKeys,
          ...state.shown.map((arrival) => arrival.key),
        ],
      }
    case "window-elapsed": {
      if (state.shown.length > 0 || state.held.length === 0) return state
      if (windowOpen(state, action.at)) return state
      return { ...state, shown: state.held, held: [], lastShownAt: action.at }
    }
  }
}

export const bestRanked = (arrivals: Arrival[]) =>
  arrivals.reduce<Arrival | null>(
    (best, arrival) => (!best || arrival.rank < best.rank ? arrival : best),
    null
  )
