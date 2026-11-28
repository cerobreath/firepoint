import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import { useOperatorToken } from "@/lib/auth"
import type { QueryConfig } from "@/lib/react-query"
import { type Whoami, whoamiSchema } from "@/types/api"

import { authKeys } from "./keys"

export const getWhoami = async (): Promise<Whoami> =>
  parse(whoamiSchema, await api.get("/api/v1/whoami"))

export const getWhoamiQueryOptions = (token: string | null) =>
  queryOptions<Whoami, ApiError>({
    queryKey: authKeys.whoami(token),
    queryFn: getWhoami,
    retry: false,
  })

type UseWhoamiOptions = {
  queryConfig?: QueryConfig<typeof getWhoamiQueryOptions>
}

export const useWhoami = ({ queryConfig }: UseWhoamiOptions = {}) => {
  const token = useOperatorToken()
  return useQuery({ ...getWhoamiQueryOptions(token), ...queryConfig })
}
