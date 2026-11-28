import { useParams } from "react-router"

import { CameraPage } from "@/features/sensors/components/camera-page"

export default function CameraRoute() {
  const { deviceId = "" } = useParams()
  return <CameraPage key={deviceId} deviceId={deviceId} />
}
