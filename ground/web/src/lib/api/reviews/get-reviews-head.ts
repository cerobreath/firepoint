import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type AuditHead, auditHeadSchema } from "@/types/api"

import { reviewKeys } from "./keys"

export const getReviewsHead = async (): Promise<AuditHead> =>
  parse(auditHeadSchema, await api.get("/api/v1/reviews/head"))

export const getReviewsHeadQueryOptions = () =>
  queryOptions<AuditHead, ApiError>({
    queryKey: reviewKeys.head(),
    queryFn: getReviewsHead,
  })

type UseReviewsHeadOptions = {
  queryConfig?: QueryConfig<typeof getReviewsHeadQueryOptions>
}

export const useReviewsHead = ({ queryConfig }: UseReviewsHeadOptions = {}) =>
  useQuery({ ...getReviewsHeadQueryOptions(), ...queryConfig })
