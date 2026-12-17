// Owner: U1. New project: drop the tender folder, or choose it, and the project opens at once on its wait screen.
import { useNavigate } from 'react-router'
import { upload } from '../app/readings'
import { askToNotify } from '../app/ends'
import type { Drop } from '../app/upload'
import DropZone from './DropZone'

export default function Upload() {
  const nav = useNavigate()
  // the first slug opens the project; one the API had taken is replaced by the next, in place
  const start = (d: Drop) => {
    askToNotify()
    let first = true
    upload(d, (slug) => { nav(`/p/${slug}/oversikt`, { replace: !first }); first = false })
  }
  return (
    <div style={{ padding: '12vh 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' }}>
      <div style={{ width: '100%', maxWidth: 560 }}>
        <DropZone onAccepted={start} />
      </div>
    </div>
  )
}
