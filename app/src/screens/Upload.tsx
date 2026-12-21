// New project: drop the tender folder, or choose it, and the project opens at once on its wait screen. A tender
// dropped on Start arrives here and is sent the same way.
import { useEffect } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router'
import { upload } from '../app/readings'
import { useCanUpload } from '../app/me'
import { askToNotify } from '../app/ends'
import { takeDropped } from '../app/dropped'
import type { Drop } from '../app/upload'
import { privateSession } from '../projects'
import PrivateUpload from './PrivateUpload'
import DropZone from './DropZone'

export default function Upload() {
  const { tender } = useParams()
  const { key } = useLocation()
  const can = useCanUpload()
  if (!can) return <Navigate to="/projekt" replace />
  // each way in starts the screen anew, with nothing chosen
  if (privateSession()) return <PrivateUpload key={key} tender={tender} />
  return tender ? <Navigate to="/" replace /> : <LocalUpload />
}

function LocalUpload() {
  const nav = useNavigate()
  // the first slug opens the project; one the API had taken is replaced by the next, in place
  const start = (d: Drop, replace = false) => {
    askToNotify()
    let first = true
    upload(d, (slug) => { nav(`/p/${slug}/oversikt`, { replace: replace || !first }); first = false })
  }
  useEffect(() => {
    const dropped = takeDropped()
    if (dropped) start(dropped, true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return (
    <div style={{ padding: '12vh 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' }}>
      <div style={{ width: '100%', maxWidth: 560 }}>
        <DropZone onAccepted={(d) => start(d)} />
      </div>
    </div>
  )
}
