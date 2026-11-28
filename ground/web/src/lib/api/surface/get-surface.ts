import { queryOptions, useQuery } from "@tanstack/react-query"

import { api, type ApiError, parse } from "@/lib/api-client"
import type { QueryConfig } from "@/lib/react-query"
import { type Surface, surfaceSchema } from "@/types/api"

import { surfaceKeys, type SurfaceParams } from "./keys"

export const DEFAULT_SURFACE_MIN_P = 0.01

export const surfaceSearchParams = ({
  minP = DEFAULT_SURFACE_MIN_P,
  bbox,
  limit,
}: SurfaceParams) => ({
  min_p: minP,
  ...(bbox ? { bbox: bbox.join(",") } : {}),
  ...(limit ? { limit } : {}),
})

export const getSurface = async (
  params: SurfaceParams = {}
): Promise<Surface> =>
  parse(
    surfaceSchema,
    await api.get("/api/v1/surface", { params: surfaceSearchParams(params) })
  )

export const getSurfaceQueryOptions = (params: SurfaceParams = {}) =>
  queryOptions<Surface, ApiError>({
    queryKey: surfaceKeys.detail(params),
    queryFn: () => getSurface(params),
  })

type UseSurfaceOptions = SurfaceParams & {
  queryConfig?: QueryConfig<typeof getSurfaceQueryOptions>
}

export const useSurface = ({
  queryConfig,
  ...params
}: UseSurfaceOptions = {}) =>
  useQuery({ ...getSurfaceQueryOptions(params), ...queryConfig })
