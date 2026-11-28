import { useQueryClient } from "@tanstack/react-query"
import { useEffect } from "react"

import { getCandidateQueryOptions } from "@/lib/api/candidates/get-candidate"

export function usePrefetchCandidateDetails(keys: readonly string[]) {
  const queryClient = useQueryClient()
  const signature = keys.join(",")
  useEffect(() => {
    if (!signature) return
    for (const key of signature.split(","))
      void queryClient.prefetchQuery(getCandidateQueryOptions(key))
  }, [queryClient, signature])
}
