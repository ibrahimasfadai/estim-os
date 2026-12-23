// New project: drop the tender folder, or choose it, and the project opens at once on its wait screen. A tender
// dropped on Start arrives here and is sent the same way.
import { Navigate, useLocation, useParams } from 'react-router'
import { useCanUpload } from '../app/me'
import PrivateUpload from './PrivateUpload'

export default function Upload() {
  const { tender } = useParams()
  const { key } = useLocation()
  const can = useCanUpload()
  if (!can) return <Navigate to="/projekt" replace />
  // each way in starts the screen anew, with nothing chosen
  return <PrivateUpload key={key} tender={tender} />
}
