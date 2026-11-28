import { CoverageTimeline } from "./coverage-timeline"
import { NodeTiles } from "./node-tiles"
import { PipelineStatus } from "./pipeline-status"
import { SatelliteFeeds } from "./satellite-feeds"

export function SensorsPage() {
  return (
    <div className="h-full overflow-y-auto bg-surface-0">
      <h1 className="sr-only">Sensors</h1>
      <div className="grid gap-x-6 px-4 pb-4 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(20rem,26rem)]">
        <NodeTiles className="pb-6" />
        <div className="flex flex-col gap-6 border-hairline pb-6 lg:border-l lg:pl-6">
          <SatelliteFeeds />
          <PipelineStatus />
        </div>
        <CoverageTimeline className="-mx-4 border-t border-hairline px-4 sm:-mx-6 sm:px-6 lg:col-span-2" />
      </div>
    </div>
  )
}
