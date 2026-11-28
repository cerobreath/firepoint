import type { Whoami } from "@/types/api"

export const REVIEWER_ROLE = "writer"

export const canReview = (principal: Whoami | undefined) =>
  !!principal?.roles.includes(REVIEWER_ROLE)
