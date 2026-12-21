/** Symbol counts per drawing sheet (useProject().sym). Click a code -> 'sym:<doc>:<code>' opens the sheet with it lit. */
import { useMemo, useState } from 'react'
import type { SymFile } from '../../../types/bundle'
import { fmtH, fmtNum } from '../../../lib/format'
import { LevelChip } from '../../../ui/LevelChip'
import { LV } from '../../../ui/level'
import { useProject } from '../../context'
import { CardHead, PostChip, SEL_BG, rowKeys } from './an-ui'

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

function Sheet({ doc, f }: { doc: string; f: SymFile }) {
  const { b, calc, sel, select } = useProject()
  const d = b.docs.find((x) => x.id === doc)
  const rows = useRows(doc, f)
  const total = rows.reduce((a, r) => a + r.count, 0)
  const spTotal = rows.reduce((a, r) => a + r.sp, 0)
  const grid = '96px minmax(0,1fr) 76px 150px minmax(120px, 0.8fr)'
  const title = d?.sheet ? `${d.sheet.code} · ${d.sheet.title}` : d?.name ?? doc
  return (
    <section className="card" data-testid={`ma-sheet-${doc}`} style={{ overflow: 'hidden' }}>
      <CardHead title={title} count={`${fmtNum(total)} beteckningar${spTotal ? ` · ${fmtNum(spTotal)} förslag` : ''}`} />
      <div style={{ overflowX: 'auto' }}><div style={{ minWidth: 640 }}>
        <div style={{ display: 'grid', gridTemplateColumns: grid, gap: 12, padding: '8px 18px', fontSize: 12, color: 'var(--ink-2)', borderTop: '1px solid var(--head)', borderBottom: '1px solid var(--head)' }}>
          <span>Beteckning</span><span>Benämning</span><span style={{ textAlign: 'right' }}>Antal</span><span>Status</span><span>Poster</span>
        </div>
        {rows.map((r) => {
          const key = `sym:${doc}:${r.code}`
          const on = sel === key
          return (
            <div key={r.code} data-testid={`ma-code-${doc}-${r.code}`} {...rowKeys(() => select(key))} className="hov"
              style={{ display: 'grid', gridTemplateColumns: grid, gap: 12, alignItems: 'center', padding: '9px 18px', borderBottom: '1px solid var(--row)', fontSize: 13.5, cursor: 'pointer', ...(on ? SEL_BG : null) }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                <span style={{ width: 9, height: 9, borderRadius: 2, flex: 'none', background: r.color ?? 'rgba(94,125,87,.55)' }} />
                <span className="num ell" style={{ fontWeight: 500 }}>{r.code}</span>
              </span>
              <span className="ell" title={r.label} style={{ color: 'var(--ink)' }}>{r.label}</span>
              <span className="num" style={{ textAlign: 'right' }}>{fmtNum(r.count)}</span>
              <span>{r.sp ? <LevelChip lvl="SP" label={`Förslag · ${fmtNum(r.sp)}`} /> : <LevelChip lvl="R" label={LV.R.label} title="" />}</span>
              <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center', minWidth: 0 }}>
                {r.posts.slice(0, 3).map((nr) => <PostChip key={nr} nr={nr} stop label={`${nr} · ${fmtH(calc.posts[nr]?.h ?? 0)} h`} />)}
                {r.posts.length === 0 && <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>Ingen post</span>}
              </span>
            </div>
          )
        })}
      </div></div>
    </section>
  )
}

/** Reference design tabStyle / nStyle: dark pill when on, count after the label. */
export const pill = (on: boolean) => ({ display: 'inline-flex', alignItems: 'center', gap: 7, height: 32, padding: '0 12px', borderRadius: 999, fontSize: 13, fontWeight: 500, whiteSpace: 'nowrap', background: on ? 'var(--ink)' : 'var(--chip)', color: on ? '#fff' : 'var(--ink)' }) as const
export const pillN = (on: boolean) => ({ fontSize: 11.5, fontWeight: 500, color: on ? '#D4D4D8' : 'var(--ink-2)' }) as const

export function MaSymbols() {
  const { b, sym } = useProject()
  // drawing order as in the bundle's docs
  const docs = b.docs.filter((d) => sym[d.id] && sym[d.id].boxes.length > 0)
  const [cur, setCur] = useState<string | null>(null)
  if (!docs.length) return null
  // The sheet with most symbols is shown first (sym files load after the bundle, so this is derived, not initial state).
  const main = [...docs].sort((x, y) => sym[y.id].boxes.length - sym[x.id].boxes.length)[0].id
  const on = cur && sym[cur] ? cur : main
  return (
    <div style={{ marginBottom: 16 }}>
      <div role="tablist" aria-label="Ritningar" style={{ display: 'flex', gap: 6, marginBottom: 12, flexWrap: 'wrap' }}>
        {docs.map((d) => (
          <button key={d.id} type="button" role="tab" aria-selected={d.id === on} className="b" data-testid={`ma-tab-${d.id}`} onClick={() => setCur(d.id)} style={pill(d.id === on)}>
            {d.sheet?.code ?? d.short ?? d.name}<span className="num" style={pillN(d.id === on)}>{fmtNum(sym[d.id].boxes.length)}</span>
          </button>
        ))}
      </div>
      <Sheet key={on} doc={on} f={sym[on]} />
    </div>
  )
}
