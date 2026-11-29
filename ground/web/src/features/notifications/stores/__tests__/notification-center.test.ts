import { beforeEach, describe, expect, it } from "vitest"

import {
  markAllRead,
  NOTICE_RETENTION_MS,
  noticesSnapshot,
  recordConnection,
  recordDetection,
  recordThermal,
  resetNotificationCenter,
  THERMAL_GROUP_GAP_MS,
} from "../notification-center"

const T0 = Date.parse("2026-11-28T23:44:00.000Z")

beforeEach(() => resetNotificationCenter())

describe("notification-center store", () => {
  it("folds hits from one node into one notice while they keep coming", () => {
    recordThermal({ device: "fp-edge-01", evidenceId: "a", at: T0 })
    const second = recordThermal({
      device: "fp-edge-01",
      evidenceId: "b",
      at: T0 + 30_000,
    })
    expect(second.startedGroup).toBe(false)
    expect(noticesSnapshot()).toHaveLength(1)
    expect(noticesSnapshot()[0]).toMatchObject({
      count: 2,
      firstAt: T0,
      at: T0 + 30_000,
      lastEvidenceId: "b",
    })
  })

  it("starts a new notice after a quiet gap or from another node", () => {
    recordThermal({ device: "fp-edge-01", evidenceId: "a", at: T0 })
    recordThermal({ device: "fp-edge-02", evidenceId: "b", at: T0 + 1000 })
    const later = recordThermal({
      device: "fp-edge-01",
      evidenceId: "c",
      at: T0 + THERMAL_GROUP_GAP_MS + 2000,
    })
    expect(later.startedGroup).toBe(true)
    expect(noticesSnapshot()).toHaveLength(3)
  })

  it("keeps one notice per detection, newest first, and marks all read", () => {
    recordDetection({ candidateKey: "k1", rank: 2, at: T0 })
    recordConnection("connection-lost", T0 + 1000)
    recordDetection({ candidateKey: "k1", rank: 1, at: T0 + 2000 })
    expect(noticesSnapshot().map((notice) => notice.kind)).toEqual([
      "detection",
      "connection-lost",
    ])
    markAllRead(T0 + 3000)
    expect(noticesSnapshot().every((notice) => notice.read)).toBe(true)
  })

  it("forgets notices older than 24 hours and persists the rest", () => {
    recordConnection("connection-lost", T0)
    recordConnection("connection-restored", T0 + NOTICE_RETENTION_MS + 1)
    expect(noticesSnapshot().map((notice) => notice.kind)).toEqual([
      "connection-restored",
    ])
    expect(
      JSON.parse(localStorage.getItem("fp.notification-center.v1") ?? "[]")
    ).toHaveLength(1)
  })
})
