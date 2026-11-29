import { useSyncExternalStore } from "react"

import {
  noticesSnapshot,
  subscribeNotices,
} from "../stores/notification-center"

export function useNotices() {
  const notices = useSyncExternalStore(subscribeNotices, noticesSnapshot)
  const unread = notices.filter((notice) => !notice.read).length
  return { notices, unread }
}
