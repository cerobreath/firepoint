export const authKeys = {
  config: ["auth-config"] as const,
  whoamiRoot: ["whoami"] as const,
  whoami: (token: string | null) =>
    [
      "whoami",
      token ? "token" : "session",
      token ? token.slice(-6) : null,
    ] as const,
}
