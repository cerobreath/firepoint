import {
  type AccessState,
  type CandidateProperties,
  type Evidence,
  type Passability,
  UNASSESSED,
} from "@/types/api"

export const ACCESS_OBSTRUCTION = "access_obstruction"

export const PASSABILITY_ORDER: Passability[] = [
  "passable",
  "passable_with_difficulties",
  "not_passable",
]

export const ACCESS_STATE_ORDER: AccessState[] = [
  ...PASSABILITY_ORDER,
  UNASSESSED,
]

export const ACCESS_STATE_NAME: Record<AccessState, string> = {
  passable: "Passable",
  passable_with_difficulties: "Passable with difficulties",
  not_passable: "Not passable",
  unassessed: "Not assessed",
}

export const ACCESS_STATE_SHORT: Record<AccessState, string> = {
  passable: "Passable",
  passable_with_difficulties: "Difficult",
  not_passable: "Not passable",
  unassessed: "Not assessed",
}

export const ACCESS_GLYPH_PATH: Record<AccessState, string> = {
  passable: "M3 1.5v9M9 1.5v9",
  passable_with_difficulties: "M3 1.5v9M9 1.5v9M3 8.5 9 3.5",
  not_passable: "M3 1.5v9M9 1.5v9M1.5 6h9",
  unassessed: "M3 1.5v2M3 5v2M3 8.5v2M9 1.5v2M9 5v2M9 8.5v2",
}

export const ACCESS_GLYPH_STROKE: Record<AccessState, string> = {
  passable: "stroke-text-1",
  passable_with_difficulties: "stroke-status-pending",
  not_passable: "stroke-status-confirmed",
  unassessed: "stroke-text-2",
}

export const ACCESS_MAP_STROKE: Record<AccessState, string> = {
  passable: "stroke-ops-text",
  passable_with_difficulties: "stroke-map-pending",
  not_passable: "stroke-map-confirmed",
  unassessed: "stroke-ops-muted",
}

export const isAccessObstruction = (evidence: Pick<Evidence, "kind">) =>
  evidence.kind === ACCESS_OBSTRUCTION

export const hasAccessObstruction = (evidence: readonly Evidence[]) =>
  evidence.some(isAccessObstruction)

type AccessFields = Pick<CandidateProperties, "evidence" | "passability">

export const accessStateOf = (candidate: AccessFields): AccessState | null => {
  if (!hasAccessObstruction(candidate.evidence)) return null
  return candidate.passability ?? UNASSESSED
}

const SEVERITY: Record<AccessState, number> = {
  not_passable: 3,
  passable_with_difficulties: 2,
  unassessed: 1,
  passable: 0,
}

export const mostSevereAccess = (
  states: readonly (AccessState | null)[]
): AccessState | null =>
  states.reduce<AccessState | null>(
    (worst, state) =>
      state !== null && (worst === null || SEVERITY[state] > SEVERITY[worst])
        ? state
        : worst,
    null
  )
