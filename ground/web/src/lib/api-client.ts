import Axios, { type InternalAxiosRequestConfig } from "axios"
import { toast } from "sonner"
import type { z } from "zod"

import { env } from "@/config/env"

import { ApiError } from "./api-error"
import { getOperatorToken, reportUnauthorized } from "./auth"
import {
  reportStationReachable,
  reportStationUnreachable,
} from "./station-reachability"

export { ApiError }

declare module "axios" {
  interface AxiosRequestConfig {
    silent?: boolean
  }
}

const SAFE_METHODS = new Set(["get", "head", "options"])
const SILENT_STATUSES = new Set([401, 409])
const GATEWAY_STATUSES = new Set([502, 503, 504])

export const STATION_UNREACHABLE_MESSAGE = "Ground station unreachable."
const STATION_UNREACHABLE_TOAST_ID = "station-unreachable"

const isStationUnreachable = (status: number | undefined, error: unknown) =>
  status === undefined ? !Axios.isCancel(error) : GATEWAY_STATUSES.has(status)

export const CSRF_HEADER = "X-Requested-With"
export const CSRF_HEADER_VALUE = "fetch"

function authRequestInterceptor(config: InternalAxiosRequestConfig) {
  config.headers.Accept = "application/json"
  const token = getOperatorToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  if (!SAFE_METHODS.has((config.method ?? "get").toLowerCase()))
    config.headers[CSRF_HEADER] = CSRF_HEADER_VALUE
  return config
}

export const api = Axios.create({
  baseURL: env.API_URL,
  timeout: 15_000,
  withCredentials: true,
})

api.interceptors.request.use(authRequestInterceptor)
api.interceptors.response.use(
  (response) => {
    reportStationReachable()
    return response.data
  },
  (error) => {
    const status: number | undefined = error.response?.status
    const detail = error.response?.data?.detail
    const silent = error.config?.silent === true
    if (isStationUnreachable(status, error)) {
      reportStationUnreachable()
      if (!silent)
        toast.error(STATION_UNREACHABLE_MESSAGE, {
          id: STATION_UNREACHABLE_TOAST_ID,
        })
      return Promise.reject(new ApiError(STATION_UNREACHABLE_MESSAGE, status))
    }
    if (status !== undefined) reportStationReachable()
    const message =
      typeof detail === "string" ? detail : (error.message ?? "Request failed")
    if (status === 401) reportUnauthorized()
    if (!silent && (status === undefined || !SILENT_STATUSES.has(status)))
      toast.error(message)
    return Promise.reject(new ApiError(message, status))
  }
)

export const parse = <S extends z.ZodType>(schema: S, data: unknown) =>
  schema.parse(data) as z.infer<S>
