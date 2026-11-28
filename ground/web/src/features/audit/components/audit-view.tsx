import { useWhoami } from "@/lib/api/auth/get-whoami"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import type { ReviewsFilters } from "@/lib/api/reviews/keys"

import { useAuditParams } from "../hooks/use-audit-params"
import { rankInQuery, serverFiltersOf } from "../utils/audit-entries"

import { AuditLog } from "./audit-log"
import { AuditToolbar } from "./audit-toolbar"

export function AuditView() {
  const { actions, search, setActions, setSearch } = useAuditParams()
  const whoami = useWhoami()
  const candidates = useCandidates()
  const features = candidates.data?.features ?? []
  const rankByKey = new Map(
    features.map((candidate) => [candidate.id, candidate.properties.rank])
  )
  const queriedRank = rankInQuery(search)
  const queriedCandidate =
    queriedRank === null
      ? undefined
      : features.find((candidate) => candidate.properties.rank === queriedRank)
          ?.id
  const serverFilters: ReviewsFilters = {
    ...serverFiltersOf(actions),
    ...(queriedCandidate ? { candidate: queriedCandidate } : {}),
  }

  return (
    <section
      aria-labelledby="audit-log-title"
      className="flex h-full min-h-0 flex-col bg-surface-0"
    >
      <h1 id="audit-log-title" className="sr-only">
        Audit log
      </h1>
      <AuditToolbar
        search={search}
        actions={actions}
        onSearchChange={setSearch}
        onActionsChange={setActions}
      />
      <AuditLog
        key={JSON.stringify(serverFilters)}
        serverFilters={serverFilters}
        actions={actions}
        search={search}
        rankOf={(candidateKey) => rankByKey.get(candidateKey) ?? null}
        canVerify={whoami.data?.can_review === true}
      />
    </section>
  )
}
