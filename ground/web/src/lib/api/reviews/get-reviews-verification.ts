import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type AuditVerdict, auditVerdictSchema } from "@/types/api"

import { reviewKeys } from "./keys"

export const getReviewsVerification = async (): Promise<AuditVerdict> =>
  parse(auditVerdictSchema, await api.get("/api/v1/reviews/verify"))

export const getReviewsVerificationQueryOptions = () =>
  queryOptions<AuditVerdict, ApiError>({
    queryKey: reviewKeys.verification(),
    queryFn: getReviewsVerification,
  })

type UseReviewsVerificationOptions = {
  queryConfig?: QueryConfig<typeof getReviewsVerificationQueryOptions>
}

export const useReviewsVerification = ({
  queryConfig,
}: UseReviewsVerificationOptions = {}) =>
  useQuery({ ...getReviewsVerificationQueryOptions(), ...queryConfig })
