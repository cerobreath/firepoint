export const deviceKeys = {
  all: ["devices"] as const,
  streamStatus: (deviceId: string) =>
    [...deviceKeys.all, "stream-status", deviceId] as const,
  latestFrame: (deviceId: string) =>
    [...deviceKeys.all, "latest-frame", deviceId] as const,
}
