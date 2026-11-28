import { env } from "@/config/env"

export const loginUrl = (returnTo: string) =>
  `${env.API_URL}/api/v1/auth/login?return_to=${encodeURIComponent(returnTo)}`
