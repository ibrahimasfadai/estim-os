/** Sortable Mängdunderlag table (bundle.tables). Rows select 'row:<table>:<row>', or open their drawing in Underlag. */
import { useMemo, useState } from 'react'
import { ArrowDown, ArrowUp } from 'lucide-react'
import type { Table } from '../../../types/bundle'
import { fmtNum } from '../../../lib/format'
import { LevelChip } from '../../../ui/LevelChip'
import { LV } from '../../../ui/level'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { refsOf, useProject } from '../../context'
import { useOpenInUnderlag } from '../../underlag'
import { keptPages, onDrawing } from '../../../viewers/pageIndex'
import { COUNTS } from '../../../lib/marks'
import { useGuides } from '../../../viewers/data'
import { CardHead, GuideMark, PostChip, SEL_BG, rowKeys } from './an-ui'

type Sort = { k: string; dir: 1 | -1 } | null

/** A row counted on a drawing opens that sheet in Underlag (reference design §13), with the first post it drives chosen;
 * any other row, or one whose sheet a private reading does not keep, opens the Källpanel. */
export function useOpenRow() {
  const { b, m, review, select } = useProject()
  const toUnderlag = useOpenInUnderlag()
  return (key: string, posts: string[] = []) => {
    const r = refsOf(b, key)[0]
    const doc = r && b.docs.find((d) => d.id === r.d)
    if (doc && onDrawing(doc, m, r.p) && (keptPages(review, r.d)?.includes(r.p) ?? true)) toUnderlag(r, posts[0] ? `p:${posts[0]}` : key)
    else select(key)
  }
}

const cellText = (v: string | number | undefined) => (v == null ? '' : typeof v === 'number' ? fmtNum(v, Number.isInteger(v) ? 0 : 1) : v)

export function MaTable({ t, maxRows }: { t: Table; maxRows?: number }) {
  const { id, sel } = useProject()
  const openRow = useOpenRow()
  const guides = useGuides(id)
  const guided = t.id === COUNTS ? guides?.counts ?? {} : {}
  const [sort, setSort] = useState<Sort>(null)
  const [all, setAll] = useState(false)
  // Wide registers (many columns) go dense: one line per row, glyph-only status, no post chips.
  const dense = t.cols.length >= 7
  const hasLvl = t.rows.some((r) => r.lvl) && !t.cols.some((c) => /status|säkerhet/i.test(c.label))
  const hasPosts = !dense && t.rows.some((r) => r.posts?.length) && !t.cols.some((c) => /används|post/i.test(c.label))
  const rows = useMemo(() => {
    if (!sort) return t.rows
    const col = t.cols.find((c) => c.k === sort.k)
    return [...t.rows].sort((a, b) => {
      const x = a.cells[sort.k], y = b.cells[sort.k]
      if (col?.num || (typeof x === 'number' && typeof y === 'number')) return ((Number(x) || 0) - (Number(y) || 0)) * sort.dir
      return String(x ?? '').localeCompare(String(y ?? ''), 'sv', { numeric: true }) * sort.dir
    })
  }, [t, sort])
  const shown = maxRows && !all ? rows.slice(0, maxRows) : rows
  const cycle = (k: string) => setSort((s) => (!s || s.k !== k ? { k, dir: 1 } : s.dir === 1 ? { k, dir: -1 } : null))

  const DW = (c: Table['cols'][number]) => Math.round((c.w ?? 90) * 0.58)
  const grid = dense ? [...t.cols.map((c) => `minmax(${DW(c)}px, ${(c.w ?? 90) / 100}fr)`), ...(hasLvl ? ['16px'] : [])].join(' ') : [
    ...t.cols.map((c) => (c.num ? `${Math.min(c.w ?? 72, 84)}px` : c.w ? `minmax(${Math.round(c.w * 0.6)}px, ${c.w / 100}fr)` : 'minmax(110px, 2.2fr)')),
    ...(hasPosts ? ['minmax(110px, 1fr)'] : []),
    ...(hasLvl ? ['118px'] : []),
  ].join(' ')
  const gap = dense ? 8 : 12
  const minW = dense ? t.cols.reduce((a, c) => a + DW(c) + gap, 0) + (hasLvl ? 24 : 0) + 32 : t.cols.reduce((a, c) => a + (c.num ? Math.min(c.w ?? 72, 84) : c.w ? Math.round(c.w * 0.6) : 110) + 10, 0) + (hasPosts ? 110 : 0) + (hasLvl ? 118 : 0) + 40

  return (
    <section className="card" data-testid={`ma-table-${t.id}`} style={{ overflow: 'hidden' }}>
      <CardHead title={t.title} count={`${fmtNum(t.rows.length)} rader`} />
      <div style={{ overflowX: 'auto' }}>
        <div style={{ minWidth: minW }}>
          <div style={{ display: 'grid', gridTemplateColumns: grid, gap, padding: dense ? '10px 16px' : '8px 18px', fontSize: 12, color: 'var(--ink-2)', borderTop: '1px solid var(--head)', borderBottom: '1px solid var(--head)' }}>
            {t.cols.map((c) => {
              const on = sort?.k === c.k
              return (
                <button key={c.k} type="button" className="b" onClick={() => cycle(c.k)} title="Sortera"
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 4, justifyContent: c.num ? 'flex-end' : 'flex-start', color: on ? 'var(--ink)' : 'var(--ink-2)', fontWeight: on ? 500 : 400, whiteSpace: 'nowrap', minWidth: 0 }}>
                  <span className="ell" title={c.label}>{c.label}</span>
                  {on && (sort!.dir === 1 ? <ArrowUp size={13} strokeWidth={1.6} /> : <ArrowDown size={13} strokeWidth={1.6} />)}
                </button>
              )
            })}
            {hasPosts && <span>Poster</span>}
            {hasLvl && <span>{dense ? '' : 'Status'}</span>}
          </div>
          {shown.map((r) => {
            const key = `row:${t.id}:${r.id}`
            const on = sel === key
            return (
              <div key={r.id} data-testid={`ma-row-${t.id}-${r.id}`} {...rowKeys(() => openRow(key, r.posts))} className="hov"
                style={{ display: 'grid', gridTemplateColumns: grid, gap, alignItems: 'center', padding: dense ? '9px 16px' : '11px 18px', borderBottom: '1px solid var(--row)', fontSize: dense ? 12.5 : 13.5, cursor: 'pointer', ...(on ? SEL_BG : null) }}>
                {t.cols.map((c) => (
                  <span key={c.k} className={c.num ? 'num' : undefined} title={dense && !c.num ? String(r.cells[c.k] ?? '') : undefined} style={{ textAlign: c.num ? 'right' : 'left', color: 'var(--ink)', minWidth: 0, lineHeight: 1.4, overflowWrap: 'break-word', hyphens: 'auto', ...(dense && !c.num ? { display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' } : null) }}>
                    {c.k === 'n' && guided[r.id] && r.cells.n != null && <><GuideMark sel={key} why={guided[r.id]} /> </>}{cellText(r.cells[c.k])}
                  </span>
                ))}
                {hasPosts && (
                  <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap', minWidth: 0 }}>
                    {(r.posts ?? []).slice(0, 3).map((nr) => <PostChip key={nr} nr={nr} stop />)}
                    {(r.posts?.length ?? 0) > 3 && <span className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>+{r.posts!.length - 3}</span>}
                  </span>
                )}
                {hasLvl && <span>{r.lvl && (dense ? <span role="img" aria-label={LV[r.lvl].label} title={LV[r.lvl].label} style={{ display: 'inline-flex' }}><StatusGlyph kind={LV[r.lvl].glyph} /></span> : <LevelChip bare lvl={r.lvl} label={LV[r.lvl].label} title="" />)}</span>}
              </div>
            )
          })}
        </div>
      </div>
      {maxRows && rows.length > maxRows && (
        <button type="button" className="b" onClick={() => setAll(!all)} style={{ display: 'block', width: '100%', padding: '0 18px', minHeight: 46, fontSize: 13.5, color: 'var(--ink-2)' }}>
          {all ? 'Visa färre' : `Visa ${fmtNum(rows.length - maxRows)} till`}
        </button>
      )}
    </section>
  )
}
