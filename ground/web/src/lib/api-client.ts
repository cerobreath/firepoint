import Axios, { type InternalAxiosRequestConfig } from "axios"
import { toast } from "sonner"
import type { z } from "zod"

import { env } from "@/config/env"

import { getOperatorToken } from "./auth"

function authRequestInterceptor(config: InternalAxiosRequestConfig) {
  config.headers.Accept = "application/json"
  const token = getOperatorToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
}

export class ApiError extends Error {
  status: number | undefined
  constructor(message: string, status?: number) {
    super(message)
    this.status = status
  }
}

export const api = Axios.create({ baseURL: env.API_URL, timeout: 15_000 })

api.interceptors.request.use(authRequestInterceptor)
api.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status: number | undefined = error.response?.status
    const detail = error.response?.data?.detail
    const message =
      typeof detail === "string" ? detail : (error.message ?? "Request failed")
    if (status !== 409) toast.error(message)
    return Promise.reject(new ApiError(message, status))
  }
)

export const parse = <S extends z.ZodType>(schema: S, data: unknown) =>
  schema.parse(data) as z.infer<S>
