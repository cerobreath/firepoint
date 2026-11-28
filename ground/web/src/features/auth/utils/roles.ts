import type { Whoami } from "@/types/api"

export const REVIEWER_ROLE = "writer"

export const canReview = (principal: Whoami | undefined) =>
  !!principal?.can_review
