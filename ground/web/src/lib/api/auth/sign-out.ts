import { useMutation } from "@tanstack/react-query"
import { z } from "zod"

import { api, parse } from "@/lib/api-client"
import type { MutationConfig } from "@/lib/react-query"
import { type SignOutResult, signOutResultSchema } from "@/types/api"

export const signOutInputSchema = z.void()

export const signOut = async (): Promise<SignOutResult> =>
  parse(signOutResultSchema, await api.post("/api/v1/auth/logout"))

type UseSignOutOptions = {
  mutationConfig?: MutationConfig<typeof signOut>
}

export const useSignOut = ({ mutationConfig }: UseSignOutOptions = {}) =>
  useMutation({ ...mutationConfig, mutationFn: signOut })
