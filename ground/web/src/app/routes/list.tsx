import { useSearchParams } from "react-router"

import { DetailPane } from "@/features/detail/components/detail-pane"
import { ListView } from "@/features/list/components/list-view"

const PANE_PARAM = "pane"
const RAIL = "rail"

export default function ListRoute() {
  const [params, setParams] = useSearchParams()
  const collapsed = params.get(PANE_PARAM) === RAIL

  const setCollapsed = (next: boolean) =>
    setParams(
      (current) => {
        const updated = new URLSearchParams(current)
        if (next) updated.set(PANE_PARAM, RAIL)
        else updated.delete(PANE_PARAM)
        return updated
      },
      { replace: true },
    )

  return (
    <ListView
      renderDetail={(candidateKey, select) => (
        <DetailPane
          candidateKey={candidateKey}
          collapsed={collapsed}
          onCollapsedChange={setCollapsed}
          onSelectCandidate={select}
        />
      )}
    />
  )
}
