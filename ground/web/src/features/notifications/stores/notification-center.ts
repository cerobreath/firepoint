export const NOTICE_RETENTION_MS = 24 * 3_600_000
export const NOTICE_LIMIT = 200
export const THERMAL_GROUP_GAP_MS = 2 * 60_000
const STORAGE_KEY = "fp.notification-center.v1"

type NoticeBase = { id: string; at: number; read: boolean }

export type ThermalNotice = NoticeBase & {
  kind: "thermal"
  device: string
  firstAt: number
  count: number
  lastEvidenceId: string
}

export type DetectionNotice = NoticeBase & {
  kind: "detection"
  candidateKey: string
  rank: number
}

export type ConnectionNotice = NoticeBase & {
  kind: "connection-lost" | "connection-restored"
}

export type Notice = ThermalNotice | DetectionNotice | ConnectionNotice

let notices: readonly Notice[] = load()
const listeners = new Set<() => void>()

function load(): Notice[] {
  if (typeof localStorage === "undefined") return []
  try {
    const parsed: unknown = JSON.parse(
      localStorage.getItem(STORAGE_KEY) ?? "[]"
    )
    return Array.isArray(parsed) ? (parsed as Notice[]) : []
  } catch {
    return []
  }
}

function persist(items: readonly Notice[]) {
  if (typeof localStorage === "undefined") return
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items))
  } catch {
    return
  }
}

function commit(next: readonly Notice[], now: number) {
  notices = next
    .filter((notice) => now - notice.at <= NOTICE_RETENTION_MS)
    .slice(0, NOTICE_LIMIT)
  persist(notices)
  for (const listener of listeners) listener()
}

const thermalGroupOf = (device: string, at: number) =>
  notices.find(
    (notice): notice is ThermalNotice =>
      notice.kind === "thermal" &&
      notice.device === device &&
      at - notice.at <= THERMAL_GROUP_GAP_MS
  )

export function recordThermal({
  device,
  evidenceId,
  at,
}: {
  device: string
  evidenceId: string
  at: number
}): { notice: ThermalNotice; startedGroup: boolean } {
  const group = thermalGroupOf(device, at)
  if (group) {
    const notice: ThermalNotice = {
      ...group,
      at,
      count: group.count + 1,
      lastEvidenceId: evidenceId,
      read: false,
    }
    commit([notice, ...notices.filter((item) => item.id !== group.id)], at)
    return { notice, startedGroup: false }
  }
  const notice: ThermalNotice = {
    kind: "thermal",
    id: `thermal:${device}:${at}`,
    device,
    at,
    firstAt: at,
    count: 1,
    lastEvidenceId: evidenceId,
    read: false,
  }
  commit([notice, ...notices], at)
  return { notice, startedGroup: true }
}

export function recordDetection({
  candidateKey,
  rank,
  at,
}: {
  candidateKey: string
  rank: number
  at: number
}) {
  const id = `detection:${candidateKey}`
  const notice: DetectionNotice = {
    kind: "detection",
    id,
    candidateKey,
    rank,
    at,
    read: false,
  }
  commit([notice, ...notices.filter((item) => item.id !== id)], at)
}

export function recordConnection(kind: ConnectionNotice["kind"], at: number) {
  commit([{ kind, id: `${kind}:${at}`, at, read: false }, ...notices], at)
}

export function markAllRead(now = Date.now()) {
  if (notices.every((notice) => notice.read)) return
  commit(
    notices.map((notice) => ({ ...notice, read: true })),
    now
  )
}

export function clearNotices(now = Date.now()) {
  commit([], now)
}

export function subscribeNotices(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export const noticesSnapshot = () => notices

export function resetNotificationCenter() {
  notices = []
  if (typeof localStorage !== "undefined") localStorage.removeItem(STORAGE_KEY)
  for (const listener of listeners) listener()
}
