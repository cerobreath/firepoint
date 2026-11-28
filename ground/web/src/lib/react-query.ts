import {
  type DefaultOptions,
  QueryCache,
  QueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query"
import { toast } from "sonner"
import { z } from "zod"

export const queryConfig = {
  queries: {
    refetchOnWindowFocus: false,
    retry: 1,
    staleTime: 1000 * 60,
  },
} satisfies DefaultOptions

export const UNEXPECTED_RESPONSE_MESSAGE =
  "The ground station sent data this console cannot read."

const UNEXPECTED_RESPONSE_TOAST_ID = "unexpected-response"

export const reportQueryError = (error: unknown) => {
  if (error instanceof z.ZodError)
    toast.error(UNEXPECTED_RESPONSE_MESSAGE, {
      id: UNEXPECTED_RESPONSE_TOAST_ID,
    })
}

export const createQueryClient = (
  defaultOptions: DefaultOptions = queryConfig
) =>
  new QueryClient({
    defaultOptions,
    queryCache: new QueryCache({ onError: reportQueryError }),
  })

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type AnyFn = (...args: any) => any

export type ApiFnReturnType<FnType extends AnyFn> = Awaited<ReturnType<FnType>>

export type QueryConfig<T extends AnyFn> = Omit<
  ReturnType<T>,
  "queryKey" | "queryFn"
>

export type MutationConfig<MutationFnType extends AnyFn> = UseMutationOptions<
  ApiFnReturnType<MutationFnType>,
  Error,
  Parameters<MutationFnType>[0]
>
