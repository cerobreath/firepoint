import { AnimatePresence } from "framer-motion"
import { useEffect } from "react"

import { useDevices } from "@/lib/api/devices/get-devices"

import { useSelectedNode } from "../hooks/use-selected-node"

import { GroundNodes } from "./ground-nodes"
import { NodeDiagnosticsPane } from "./node-diagnostics-pane"
import { PipelineStatus } from "./pipeline-status"
import { SatelliteFeeds } from "./satellite-feeds"
import { SectionDivider } from "./sensors-section"

export function SensorsPage() {
  const { selectedNodeId, selectNode, toggleNode } = useSelectedNode()
  const devices = useDevices()
  const selectedDevice =
    devices.data?.find((device) => device.device_id === selectedNodeId) ?? null

  useEffect(() => {
    if (!selectedNodeId) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") selectNode(null)
    }
    window.addEventListener("keydown", closeOnEscape)
    return () => window.removeEventListener("keydown", closeOnEscape)
  }, [selectedNodeId, selectNode])

  return (
    <div className="flex h-full bg-surface-0">
      <div className="min-w-0 flex-1 overflow-y-auto">
        <div className="max-w-[1072px] px-8 py-8">
          <h1 className="sr-only">Sensors</h1>
          <SatelliteFeeds />
          <SectionDivider />
          <GroundNodes
            selectedNodeId={selectedDevice?.device_id ?? null}
            onToggleDiagnostics={toggleNode}
          />
          <SectionDivider />
          <PipelineStatus />
        </div>
      </div>
      <AnimatePresence initial={false}>
        {selectedDevice && (
          <NodeDiagnosticsPane
            key={selectedDevice.device_id}
            device={selectedDevice}
            onClose={() => selectNode(null)}
          />
        )}
      </AnimatePresence>
    </div>
  )
}
