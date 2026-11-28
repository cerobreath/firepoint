import type { ReviewEntry } from "@/types/api"

import {
  actorName,
  formatReviewTime,
  reviewsNewestFirst,
  STATUS_TEXT,
} from "../utils/review-status"

export function ReviewHistory({
  reviews,
  now,
}: {
  reviews: ReviewEntry[]
  now: number
}) {
  if (reviews.length === 0) return null
  return (
    <section aria-label="History" className="flex flex-col gap-2">
      <h3 className="text-[15px] leading-[21px] font-bold text-text-1">
        History
      </h3>
      <ol className="flex flex-col gap-1">
        {reviewsNewestFirst(reviews).map((review) => (
          <li
            key={`${review.at}-${review.to_status}-${review.actor}`}
            className="flex items-baseline gap-1.5"
          >
            <time
              dateTime={review.at}
              className="min-w-[72px] shrink-0 text-xs leading-4 whitespace-nowrap text-text-2"
            >
              {formatReviewTime(review.at, now)}
            </time>
            <span className="text-[13px] leading-5 text-text-1">
              {actorName(review.actor)} · {STATUS_TEXT[review.from_status]} →{" "}
              {STATUS_TEXT[review.to_status]}
            </span>
          </li>
        ))}
      </ol>
    </section>
  )
}
