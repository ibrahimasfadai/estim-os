/** Symbol counts per drawing sheet (useProject().sym). Click a code -> 'sym:<doc>:<code>' opens the sheet with it lit. */
import { useMemo, useState } from 'react'
import { ChevronRight } from 'lucide-react'
import type { SymFile } from '../../../types/bundle'
import { fmtH, fmtNum } from '../../../lib/format'
import { LevelChip } from '../../../ui/LevelChip'
import { useProject } from '../../context'
import { PostChip, SEL_BG, rowKeys } from './an-ui'

interface CodeRow { code: string; label: string; count: number; sp: number; color?: string; posts: string[] }

function useRows(doc: string, f: SymFile): CodeRow[] {
  const { b, st } = useProject()
  return useMemo(() => {
    const n: number[] = f.legend.map(() => 0), sp: number[] = f.legend.map(() => 0)
    for (const bx of f.boxes) { n[bx[4]]++; if (bx[5] === 1) sp[bx[4]]++ }
    return f.legend.map((l, i) => {
      const posts = b.posts.filter((p) => (p.qFrom?.doc === doc && p.qFrom.codes.includes(l.code)) || p.refs.some((r) => r.d === doc && r.sym?.codes.includes(l.code))).map((p) => p.nr)
      // the bundle's own count tables also say which posts a code feeds
      for (const t of b.tables) for (const row of t.rows) if (row.refs?.some((r) => r.d === doc && r.sym?.codes.includes(l.code))) posts.push(...(row.posts ?? []))
      return { code: l.code, label: l.label, count: n[i], sp: st.accepted[`${doc}:${l.code}`] ? 0 : sp[i], color: l.color, posts: [...new Set(posts)] }
    }).filter((r) => r.count > 0).sort((a, c) => c.count - a.count)
  }, [b, st.accepted, doc, f])
}

function Sheet({ doc, f, open, onToggle }: { doc: string; f: SymFile; open: boolean; onToggle: () => void }) {
  const { b, calc, sel, select } = useProject()
  const d = b.docs.find((x) => x.id === doc)
  const rows = useRows(doc, f)
  const total = rows.reduce((a, r) => a + r.count, 0)
  const spTotal = rows.reduce((a, r) => a + r.sp, 0)
  const grid = '96px minmax(0,1fr) 76px 128px minmax(120px, 0.8fr)'
  const title = d?.sheet ? `${d.sheet.code} · ${d.sheet.title}` : d?.name ?? doc
  const meta = [d?.sheet?.size, d?.sheet?.scale].filter(Boolean).join(' ')
  return (
    <section className="card" data-testid={`ma-sheet-${doc}`} style={{ overflow: 'hidden' }}>
      <button type="button" className="b hov" onClick={onToggle} aria-expanded={open}
        style={{ display: 'flex', alignItems: 'center', gap: 12, width: '100%', padding: '15px 20px' }}>
        <ChevronRight size={16} strokeWidth={1.6} style={{ color: 'var(--arrow)', transform: open ? 'rotate(90deg)' : 'none', transition: 'transform .15s', flex: 'none' }} />
        <span style={{ minWidth: 0, flex: 1 }}>
          <span className="ell" style={{ display: 'block', fontSize: 15.5, fontWeight: 500 }}>{title}</span>
          {!open && (
            <span className="ell num" style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)', marginTop: 2 }}>
              {rows.slice(0, 5).map((r) => `${r.code} ${fmtNum(r.count)}`).join(' · ')}{rows.length > 5 ? ' …' : ''}
            </span>
          )}
        </span>
        <span className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', flex: 'none', textAlign: 'right' }}>
          {fmtNum(total)} beteckningar{spTotal ? ` · ${fmtNum(spTotal)} förslag` : ''}
          {meta && <span style={{ display: 'block', fontSize: 12.5 }}>{meta}</span>}
        </span>
      </button>
      {open && (
        <div>
          <div style={{ display: 'grid', gridTemplateColumns: grid, gap: 10, padding: '8px 20px', fontSize: 13, color: 'var(--ink-2)', borderTop: '1px solid var(--head)', borderBottom: '1px solid var(--head)' }}>
            <span>Beteckning</span><span>Benämning</span><span style={{ textAlign: 'right' }}>Antal</span><span>Status</span><span>Poster</span>
          </div>
          {rows.map((r) => {
            const key = `sym:${doc}:${r.code}`
            const on = sel === key
            return (
              <div key={r.code} data-testid={`ma-code-${doc}-${r.code}`} {...rowKeys(() => select(key))} className="hov"
                style={{ display: 'grid', gridTemplateColumns: grid, gap: 10, alignItems: 'center', padding: '9px 20px', borderBottom: '1px solid var(--row)', fontSize: 14, cursor: 'pointer', ...(on ? SEL_BG : null) }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                  <span style={{ width: 9, height: 9, borderRadius: 2, flex: 'none', background: r.color ?? 'rgba(94,125,87,.55)' }} />
                  <span className="num ell" style={{ fontWeight: 500 }}>{r.code}</span>
                </span>
                <span className="ell" title={r.label} style={{ color: 'var(--ink)' }}>{r.label}</span>
                <span className="num" style={{ textAlign: 'right', fontSize: 15 }}>{fmtNum(r.count)}</span>
                <span>{r.sp ? <LevelChip lvl="SP" label={`Förslag · ${fmtNum(r.sp)}`} title="Beteckningen kan betyda flera saker. Granska innan du använder antalet." /> : <LevelChip lvl="R" title="Räknat ur ritningens text." />}</span>
                <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center', minWidth: 0 }}>
                  {r.posts.slice(0, 3).map((nr) => <PostChip key={nr} nr={nr} stop label={`${nr} · ${fmtH(calc.posts[nr]?.h ?? 0)} h`} />)}
                  {r.posts.length === 0 && <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>Ingen post</span>}
                </span>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}

export function MaSymbols() {
  const { b, sym } = useProject()
  // drawing order as in the bundle's docs
  const docs = b.docs.filter((d) => sym[d.id] && sym[d.id].boxes.length > 0).map((d) => d.id)
  const [open, setOpen] = useState<Record<string, boolean>>({})
  if (!docs.length) return null
  // The sheet with most symbols starts open (sym files load after the bundle, so this is derived, not initial state).
  const main = [...docs].sort((x, y) => sym[y].boxes.length - sym[x].boxes.length)[0]
  const isOpen = (d: string) => open[d] ?? d === main
  const total = docs.reduce((a, d) => a + sym[d].boxes.length, 0)
  return (
    <div style={{ marginBottom: 22 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 12, margin: '0 2px 12px', flexWrap: 'wrap' }}>
        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 300, letterSpacing: '-0.01em' }}>Antal ur <span style={{ fontWeight: 500 }}>ritningarna</span></h2>
        <span className="num" style={{ fontSize: 14, color: 'var(--ink-2)' }}>{fmtNum(total)} beteckningar på {docs.length} blad</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {docs.map((d) => <Sheet key={d} doc={d} f={sym[d]} open={isOpen(d)} onToggle={() => setOpen((o) => ({ ...o, [d]: !isOpen(d) }))} />)}
      </div>
    </div>
  )
}
