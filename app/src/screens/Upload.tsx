// Owner: U1. New project: drop the tender folder, or choose it, and the project opens at once on its wait screen.
import { Navigate, useLocation, useNavigate, useParams } from 'react-router'
import { upload } from '../app/readings'
import { useCanUpload } from '../app/me'
import { askToNotify } from '../app/ends'
import type { Drop } from '../app/upload'
import { privateSession } from '../projects'
import { homePath } from '../lib/truth'
import PrivateUpload from './PrivateUpload'
import DropZone from './DropZone'

export default function Upload() {
  const nav = useNavigate()
  const { tender } = useParams()
  const { key } = useLocation()
  const can = useCanUpload()
  if (!can) return <Navigate to="/projekt" replace />
  if (tender && !privateSession()) return <Navigate to={homePath()} replace />
  // each way in starts the screen anew, with nothing chosen
  if (privateSession()) return <PrivateUpload key={key} tender={tender} />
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
        <div style={{ display: 'grid', gap: 10, margin: '20px 4px 0', fontSize: 14, lineHeight: 1.55, color: 'var(--ink-2)' }}>
          <p style={{ margin: 0 }}>
            Ladda upp hela förfrågningsunderlaget som du fick det, med ritningarna som PDF. DWG-ritningar och Excel-filer i
            det gamla .xls-formatet läses inte. Om ett av firmans egna anbud finns med läses inte underlaget.
          </p>
          <p style={{ margin: 0 }}>
            En läsning brukar ta mellan 10 minuter och en timme. När filerna är uppladdade kan du stänga fliken medan
            underlaget läses.
          </p>
        </div>
      </div>
    </div>
  )
}
