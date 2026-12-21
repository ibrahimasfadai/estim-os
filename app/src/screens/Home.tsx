// Start: the greeting, the drop zone that hands a tender to Nytt projekt, and the way back to the latest project.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { EstimIcon } from '../ui/Brand'
import { useStore } from '../state/store'
import { useBundles } from '../app/data'
import { preloadKolven } from '../app/preload'
import { useReadings } from '../app/readings'
import { pending, phaseOf, type Phase } from '../app/reading'
import { handOver } from '../app/dropped'
import { projectPath } from '../app/nav'
import { nextStep, screenShown } from '../lib/truth'
import DropZone from './DropZone'

let visits = 0
/** Decision D18's words for a tender whose reading has not given a result; a finished managed reading has none here. */
const readingWord = (phase: Phase) => (pending(phase) ? 'Läser' : phase === 'cancelled' ? 'Läsningen är stoppad' : phase === 'done' ? '' : 'Läsningen stannade')

export default function Home() {
  const nav = useNavigate()
  const [play] = useState(() => ++visits)
  const reading = useReadings((s) => s.list[0])
  const names = useReadings((s) => s.names)
  const latest = useStore((s) => s.added[0])
  const bundles = useBundles(latest ? [latest] : [])
  const bundle = latest ? bundles[latest] : undefined
  useEffect(() => { preloadKolven() }, [])

  const hr = new Date().getHours()
  const greeting = hr < 10 ? 'God morgon' : hr < 17 ? 'God eftermiddag' : 'God kväll'
  const done = latest && bundle ? { id: latest, name: names[latest] || bundle.meta.name, meta: nextStep(bundle).text } : null
  const cont = reading && (!latest || (bundle && reading.addedAt >= bundle.meta.addedAt))
    ? { id: reading.id, name: reading.name, meta: readingWord(phaseOf(reading.reading)) } : done

  return (
    <div style={{ padding: '12vh 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' }}>
      <div style={{ width: '100%', maxWidth: 560, display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10, fontSize: 28, fontWeight: 500, letterSpacing: '-0.02em', color: 'var(--ink)' }}>
          <EstimIcon size={30} play={play} />
          <span>{greeting}</span>
        </h1>
        {screenShown('upload') && (
          <div style={{ width: '100%', marginTop: 36 }}>
            <DropZone onAccepted={(drop) => { handOver(drop); nav('/nytt') }} />
          </div>
        )}
        <div style={{ width: '100%', marginTop: 40, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, flexWrap: 'wrap' }}>
          {cont && (
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 13, color: 'var(--ink-2)' }}>Fortsätt där du var</div>
              <button className="b" data-testid="continue" onClick={() => nav(projectPath(cont))} style={{ fontSize: 14, color: 'var(--ink)', marginTop: 6, minHeight: 28, maxWidth: '100%', overflowWrap: 'anywhere' }}>
                {cont.name}{cont.meta && ` · ${cont.meta}`} →
              </button>
            </div>
          )}
          <button className="b" onClick={() => nav('/projekt')} style={{ fontSize: 13, color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3, minHeight: 28 }}>Aktiva projekt</button>
        </div>
      </div>
    </div>
  )
}
