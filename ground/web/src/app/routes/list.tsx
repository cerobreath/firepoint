import { canReview } from "@/features/auth/utils/roles"
import { CandidateDetail } from "@/features/candidates/components/candidate-detail"
import { ListView } from "@/features/list/components/list-view"
import { useWhoami } from "@/lib/api/auth/get-whoami"

export default function ListRoute() {
  const whoami = useWhoami()
  return (
    <ListView
      renderDetail={(candidateKey) => (
        <CandidateDetail
          candidateKey={candidateKey}
          canReview={canReview(whoami.data)}
        />
      )}
    />
  )
}
