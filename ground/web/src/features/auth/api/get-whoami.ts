import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, parse } from "@/lib/api-client"
import { useOperatorToken } from "@/lib/auth"
import type { QueryConfig } from "@/lib/react-query"
import { type Whoami, whoamiSchema } from "@/types/api"

export const getWhoami = async (): Promise<Whoami> =>
  parse(whoamiSchema, await api.get("/api/v1/whoami"))

export const getWhoamiQueryOptions = (token: string | null) =>
  queryOptions({
    queryKey: ["whoami", token ? "token" : "anonymous", token?.slice(-6)],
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
