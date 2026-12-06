// Owner: U1. Start screen: greeting, drop zone, recent projects.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { ArrowRight } from 'lucide-react'
import { EstimIcon } from '../ui/Brand'
import { useStore } from '../state/store'
import { useBundles } from '../app/data'
import { preloadKolven } from '../app/preload'
import DropZone from './DropZone'

let visits = 0

export default function Home() {
  const nav = useNavigate()
  const [play] = useState(() => ++visits)
  const added = useStore((s) => s.added)
  const queued = useStore((s) => s.queued)
  const recent = added.slice(0, 3)
  const bundles = useBundles(recent)
  useEffect(() => { preloadKolven() }, [])

  const hr = new Date().getHours()
  const greeting = hr < 10 ? 'God morgon' : hr < 17 ? 'God eftermiddag' : 'God kväll'

  return (
    <div style={{ padding: '15vh 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' }}>
      <div style={{ width: '100%', maxWidth: 580, display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, fontSize: 30, fontWeight: 500, letterSpacing: '-0.02em', color: 'var(--ink)' }}>
          <EstimIcon size={34} play={play} />
          <span>{greeting}</span>
        </h1>
        <div style={{ width: '100%', marginTop: 38 }}>
          <DropZone onAccepted={() => nav('/nytt')} />
        </div>
        {(recent.length > 0 || queued.length > 0) && (
          <div style={{ width: '100%', marginTop: 40, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16 }}>
            <div style={{ minWidth: 0 }}>
              {recent.length > 0 && <div style={{ fontSize: 13.5, color: 'var(--ink-2)', marginBottom: 4 }}>Fortsätt där du var</div>}
              {recent.map((id) => {
                const b = bundles[id]
                return (
                  <button key={id} className="b" onClick={() => nav(`/p/${id}/oversikt`)}
                    style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 15, color: 'var(--ink)', minHeight: 32, maxWidth: '100%' }}>
                    {b ? <span className="ell">{b.meta.name} <span style={{ color: 'var(--ink-2)' }}>· {b.meta.status}</span></span> : <span style={{ display: 'block', width: 220, height: 12, borderRadius: 6, background: 'var(--chip)' }} />}
                    <ArrowRight size={14} strokeWidth={1.6} style={{ flex: 'none', color: 'var(--ink-2)' }} />
                  </button>
                )
              })}
            </div>
            <button className="b" onClick={() => nav('/projekt')} style={{ fontSize: 13.5, color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3, minHeight: 32, flex: 'none' }}>Aktiva projekt</button>
          </div>
        )}
      </div>
    </div>
  )
}
