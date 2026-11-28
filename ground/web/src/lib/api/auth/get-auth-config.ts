import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type AuthConfig, authConfigSchema } from "@/types/api"

import { authKeys } from "./keys"

export const getAuthConfig = async (): Promise<AuthConfig> =>
  parse(
    authConfigSchema,
    await api.get("/api/v1/auth/config", { silent: true })
  )

export const getAuthConfigQueryOptions = () =>
  queryOptions<AuthConfig, ApiError>({
    queryKey: authKeys.config,
    queryFn: getAuthConfig,
    retry: false,
    staleTime: Infinity,
  })

type UseAuthConfigOptions = {
  queryConfig?: QueryConfig<typeof getAuthConfigQueryOptions>
}

export const useAuthConfig = ({ queryConfig }: UseAuthConfigOptions = {}) =>
  useQuery({ ...getAuthConfigQueryOptions(), ...queryConfig })
