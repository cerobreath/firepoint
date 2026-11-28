import { infiniteQueryOptions, useInfiniteQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type AuditPage, auditPageSchema } from "@/types/api"

import { reviewKeys, type ReviewsFilters } from "./keys"

export const DEFAULT_REVIEWS_LIMIT = 100

export const reviewsSearchParams = (
  {
    actor,
    candidate,
    toStatus,
    eventType,
    limit = DEFAULT_REVIEWS_LIMIT,
  }: ReviewsFilters,
  before?: number
) => ({
  limit,
  ...(before ? { before } : {}),
  ...(actor ? { actor } : {}),
  ...(candidate ? { candidate } : {}),
  ...(toStatus ? { to_status: toStatus } : {}),
  ...(eventType ? { event_type: eventType } : {}),
})

export const getReviews = async (
  filters: ReviewsFilters = {},
  before?: number
): Promise<AuditPage> =>
  parse(
    auditPageSchema,
    await api.get("/api/v1/reviews", {
      params: reviewsSearchParams(filters, before),
    })
  )

export const getReviewsQueryOptions = (filters: ReviewsFilters = {}) =>
  infiniteQueryOptions<
    AuditPage,
    ApiError,
    { pages: AuditPage[]; pageParams: (number | undefined)[] },
    ReturnType<typeof reviewKeys.list>,
    number | undefined
  >({
    queryKey: reviewKeys.list(filters),
    queryFn: ({ pageParam }) => getReviews(filters, pageParam),
    initialPageParam: undefined,
    getNextPageParam: (lastPage) => lastPage.next_before ?? undefined,
  })

type UseReviewsOptions = ReviewsFilters & {
  queryConfig?: QueryConfig<typeof getReviewsQueryOptions>
}

export const useReviews = ({
  queryConfig,
  ...filters
}: UseReviewsOptions = {}) =>
  useInfiniteQuery({ ...getReviewsQueryOptions(filters), ...queryConfig })
