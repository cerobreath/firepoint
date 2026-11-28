const MESSAGES: Record<string, string> = {
  access_denied:
    "Sign-in was cancelled or declined. Try again when you are ready.",
  not_assigned:
    "Your account has no access to EmergencySky. Ask your administrator.",
  state_mismatch:
    "The sign-in session expired or was started in another tab. Start again.",
  server_error:
    "The ground station could not finish signing you in. Try again in a minute.",
}

export const GENERIC_SIGN_IN_ERROR =
  "Sign-in failed. Try again, or ask your administrator."

export const signInErrorMessage = (code: string | null): string | null =>
  code === null ? null : (MESSAGES[code] ?? GENERIC_SIGN_IN_ERROR)
