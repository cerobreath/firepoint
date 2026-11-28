export const healthKeys = {
  all: ["health"] as const,
  readiness: () => [...healthKeys.all, "readiness"] as const,
}
