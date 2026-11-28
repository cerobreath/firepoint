import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Surface, surfaceSchema } from "@/types/api"

export const getSurface = async (minP = 0.01): Promise<Surface> =>
  parse(
    surfaceSchema,
    await api.get("/api/v1/surface", { params: { min_p: minP } })
  )

export const getSurfaceQueryOptions = (minP = 0.01) =>
  queryOptions({
    queryKey: ["surface", { minP }],
    queryFn: () => getSurface(minP),
  })

type UseSurfaceOptions = {
  minP?: number
  queryConfig?: QueryConfig<typeof getSurfaceQueryOptions>
}

export const useSurface = ({ minP, queryConfig }: UseSurfaceOptions = {}) =>
  useQuery({ ...getSurfaceQueryOptions(minP), ...queryConfig })
