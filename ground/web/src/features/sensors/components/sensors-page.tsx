import { AnimatePresence } from "framer-motion"

import { useKeyBindings } from "@/hooks/use-key-bindings"
import { useDevices } from "@/lib/api/devices/get-devices"
import { KEYMAP } from "@/lib/keymap"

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

  useKeyBindings(
    [
      {
        keys: KEYMAP.closePane,
        run: () => selectNode(null),
        whileTyping: true,
      },
    ],
    selectedNodeId !== null
  )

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
