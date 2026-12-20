// Owner: U2. Översikt, above the other cards with the backend: how to read a result. Closed once, it stays closed in
// this browser.
import { useState } from 'react'
import { X } from 'lucide-react'
import { LevelChip } from '../../../ui/LevelChip'
import { calculationHint, origin } from '../../../lib/truth'
import { useProject } from '../../context'
import { useGoTab } from './ov-shared'

const KEY = 'estim:howto'
/** The marks a quantity of a pipeline result carries (truth.ts origin). */
const MARKS = ['B', 'R', 'A', 'SM'] as const

/** Closed on this page load, also when the browser keeps no site data. */
let closedNow = false
function closedHere(): boolean {
  if (closedNow) return true
  try { return localStorage.getItem(KEY) === 'closed' } catch { return false }
}

export function HowToCard() {
  const { b } = useProject()
  const [closed, setClosed] = useState(closedHere)
  const go = useGoTab()
  if (closed) return null
  const close = () => {
    closedNow = true
    setClosed(true)
    try { localStorage.setItem(KEY, 'closed') } catch { /* closed until the page loads again */ }
  }
  const link = { textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3, color: 'var(--ink)' } as const
  return (
    <section aria-label="Så läser du resultatet" className="card" style={{ position: 'relative', padding: '16px 24px 18px', fontSize: 13.5, color: 'var(--ink-2)', lineHeight: 1.5 }}>
      <button className="ib" onClick={close} aria-label="Dölj" title="Dölj" style={{ position: 'absolute', top: 10, right: 10, width: 30, height: 30, background: 'transparent' }}><X size={15} strokeWidth={1.6} /></button>
      <div style={{ fontSize: 14.5, color: 'var(--ink)', marginBottom: 10, paddingRight: 36 }}>Så läser du resultatet</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(300px,100%),1fr))', gap: '12px 40px', alignItems: 'start' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <p style={{ margin: 0 }}>Klicka på en post med källa eller ett leveranskrav, så visas sidan i underlaget som raden kommer från.</p>
          <p style={{ margin: 0 }}>
            Börja i <button className="b" onClick={() => go('krav')} style={link}>Leveranskrav</button>. Där står de krav som läsningen hittade i underlaget.
            Under <button className="b" onClick={() => go('underlag')} style={link}>Underlag</button> står handlingar som saknas och uppgifter som går isär.
          </p>
        </div>
        <div>
          <p style={{ margin: '0 0 4px' }}>Märket vid en mängd visar var den kommer från.</p>
          {MARKS.map((k) => (
            <div key={k} style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', columnGap: 14 }}>
              <span style={{ minWidth: 120 }}><LevelChip lvl={k} title="" /></span><span style={{ flex: '1 1 180px', fontSize: 12.5 }}>{calculationHint(k, b.qualityReview) ?? origin(k)?.hint}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
