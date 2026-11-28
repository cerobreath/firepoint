import { useCallback } from "react"
import { useSearchParams } from "react-router"

import {
  AUDIT_ACTIONS,
  type AuditAction,
  parseActions,
} from "../utils/audit-entries"

export const AUDIT_PARAM = { actions: "actions", search: "search" } as const

export function useAuditParams() {
  const [params, setParams] = useSearchParams()
  const actions = parseActions(params.get(AUDIT_PARAM.actions))
  const search = params.get(AUDIT_PARAM.search) ?? ""

  const update = useCallback(
    (name: string, value: string) =>
      setParams(
        (previous) => {
          const next = new URLSearchParams(previous)
          if (value) next.set(name, value)
          else next.delete(name)
          return next
        },
        { replace: true }
      ),
    [setParams]
  )

  const setActions = useCallback(
    (next: readonly AuditAction[]) =>
      update(
        AUDIT_PARAM.actions,
        AUDIT_ACTIONS.filter((action) => next.includes(action)).join(",")
      ),
    [update]
  )

  const setSearch = useCallback(
    (next: string) => update(AUDIT_PARAM.search, next),
    [update]
  )

  return { actions, search, setActions, setSearch }
}
