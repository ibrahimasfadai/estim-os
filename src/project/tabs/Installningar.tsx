// Owner: U2. Inställningar (Main.dc.html tabSet 1094–1126): setting groups with steppers, plus the editable tillägg.
import { RotateCcw } from 'lucide-react'
import { useProject } from '../context'
import { fmtH } from '../../lib/format'
import { setOverride, useStore } from '../../state/store'
import { toast } from '../../export/download'
import { NumInput } from './parts/mo-input'
import { crewSpan, fmtH1, fmtQ } from './parts/ov-shared'
import { fmtRate } from './parts/mo-row'

function Stepper({ value, step, min, max, onSet, testId, label, unit, dec }: { value: number; step: number; min?: number; max?: number; onSet: (v: number) => void; testId: string; label: string; unit?: string; dec: number }) {
  const clamp = (v: number) => Math.round(Math.max(min ?? -Infinity, Math.min(max ?? Infinity, v)) * 10 ** dec) / 10 ** dec
  const btn = { width: 34, height: 34, borderRadius: 999, color: 'var(--ink-2)', textAlign: 'center' as const, fontSize: 17 }
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2, borderRadius: 999, background: 'var(--chip)', padding: 2 }}>
        <button className="b hovp" style={btn} aria-label={`Minska ${label}`} disabled={min != null && value <= min} onClick={() => onSet(clamp(value - step))}>−</button>
        <NumInput value={value} format={fmtQ} width={64} testId={testId} label={label} onCommit={(v) => onSet(clamp(v ?? value))} style={{ height: 30, border: 0, background: 'transparent', textAlign: 'center' }} />
        <button className="b hovp" style={btn} aria-label={`Öka ${label}`} disabled={max != null && value >= max} onClick={() => onSet(clamp(value + step))}>+</button>
      </span>
      <span style={{ fontSize: 13.5, color: 'var(--ink-2)', minWidth: 36 }}>{unit}</span>
    </span>
  )
}


export default function Installningar() {
  const { id, b, calc, st } = useProject()
  const patch = useStore((s) => s.patch)
  const rates = b.posts.filter((p) => p.pctOf && p.editableRate)
  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div>
        <div className="card" style={{ padding: '16px 20px', display: 'flex', flexWrap: 'wrap', gap: '8px 24px', alignItems: 'baseline' }}>
          <span style={{ fontSize: 14, color: 'var(--ink-2)' }}>Timmar totalt</span>
          <span className="num" data-testid="in-total" style={{ fontSize: 22, fontWeight: 500, letterSpacing: '-0.02em' }}>{fmtH(calc.total)} h</span>
          <span className="num" style={{ fontSize: 14, color: 'var(--ink-2)' }}>≈ {crewSpan(calc, calc.mont).n} {crewSpan(calc, calc.mont).unit} med {calc.mont} {calc.mont === 1 ? 'montör' : 'montörer'}</span>
        </div>

        <h2 style={{ margin: '24px 2px 8px', fontSize: 15, fontWeight: 500 }}>Prislista</h2>
        <div className="card" style={{ padding: '0 18px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14, padding: '14px 0' }}>
            <span style={{ width: 40, height: 40, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><img src="/brand/export/excel.webp" alt="" style={{ display: 'block', width: 34, height: 'auto' }} /></span>
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>Ladda upp prislista</span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>
                {st.pl && <span style={{ width: 7, height: 7, borderRadius: '50%', background: '#5E8A70', flex: 'none' }} />}
                {st.pl ? 'Prislista_grossist.xlsx · inläst' : 'Excel eller CSV från din grossist'}
              </span>
            </span>
            <button className={st.pl ? 'btn' : 'btnp'} data-testid="pl-upload" onClick={() => { patch(id, (s) => { s.pl = true }); toast('Prislistan är inläst. Priserna används i kalkylen.') }} style={{ height: 34, padding: '0 14px', fontSize: 13, flex: 'none' }}>{st.pl ? 'Byt fil' : 'Ladda upp'}</button>
          </div>
        </div>

        {/* The setting groups (Bemanning, …) show only with prices on in the reference design; montörer are set on Översikt. */}
        {rates.length > 0 && (
          <section aria-labelledby="in-rates">
            <h2 id="in-rates" style={{ margin: '24px 2px 8px', fontSize: 15, fontWeight: 500 }}>Tillägg i kalkylen</h2>
            <div className="card" style={{ padding: '0 18px' }}>
              {rates.map((p, i) => {
                const c = calc.posts[p.nr]
                const changed = c.tOverridden
                return (
                  <div key={p.nr} style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 16px', alignItems: 'center', padding: '11px 0', borderTop: i ? '1px solid var(--row)' : undefined }}>
                    <span style={{ flex: '1 1 260px', minWidth: 0 }}>
                      <span style={{ display: 'block', fontSize: 14.5 }}><span className="num" style={{ color: 'var(--ink-2)', marginRight: 8 }}>{p.nr}</span>{p.name}</span>
                      <span className="num" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{fmtRate(c.t)} % av {fmtH1(c.q ?? 0)} h = {fmtH1(c.hRaw)} h{changed ? ` · ändrad av dig, underlaget ${fmtRate(p.t)} %` : ''}</span>
                    </span>
                    {changed && <button className="b" onClick={() => setOverride(id, p.nr, { t: undefined })} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 13, color: 'var(--ink)' }}><RotateCcw size={14} strokeWidth={1.6} />Återställ</button>}
                    <Stepper value={Math.round(c.t * 1000) / 10} step={1} dec={1} unit="%" testId={`set-rate-${p.nr}`} label={p.name}
                      onSet={(nv) => setOverride(id, p.nr, { t: Math.abs(nv / 100 - p.t) < 1e-9 ? undefined : nv / 100 })} />
                  </div>
                )
              })}
            </div>
          </section>
        )}
      </div>
    </main>
  )
}
