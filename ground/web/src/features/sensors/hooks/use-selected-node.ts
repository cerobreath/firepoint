import { useCallback } from "react"
import { useSearchParams } from "react-router"

export const NODE_PARAM = "node"

export function useSelectedNode() {
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedNodeId = searchParams.get(NODE_PARAM)

  const selectNode = useCallback(
    (deviceId: string | null) =>
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current)
          if (deviceId) next.set(NODE_PARAM, deviceId)
          else next.delete(NODE_PARAM)
          return next
        },
        { replace: true }
      ),
    [setSearchParams]
  )

  const toggleNode = useCallback(
    (deviceId: string) =>
      selectNode(deviceId === selectedNodeId ? null : deviceId),
    [selectNode, selectedNodeId]
  )

  return { selectedNodeId, selectNode, toggleNode }
}
