// Owner: U2. Inställningar (Main.dc.html tabSet 1094–1126): the hours, and what stands outside them. The setting groups
// (Bemanning, …) show only with prices on in the reference design; montörer are set on Översikt.
import { useProject } from '../context'
import { fmtH } from '../../lib/format'
import { hasCalc, partialText } from '../../lib/truth'
import { OutsideFlag } from './parts/ov-shared'

export default function Installningar() {
  const { b, calc } = useProject()
  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div>
        <div className="card" style={{ padding: '16px 20px', display: 'flex', flexWrap: 'wrap', gap: '8px 24px', alignItems: 'baseline' }}>
          <span style={{ fontSize: 14, color: 'var(--ink-2)' }}>Timmar totalt</span>
          <span className="num" data-testid="in-total" style={{ fontSize: 22, fontWeight: 500, letterSpacing: '-0.02em' }}>{hasCalc(b) ? `${fmtH(calc.total)} h` : '–'}</span>
          {hasCalc(b) && partialText(b) && <OutsideFlag />}
        </div>
      </div>
    </main>
  )
}
