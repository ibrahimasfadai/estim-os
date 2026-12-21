/** Spreadsheet docs (xlsx) as an Excel-like grid. Ref.rows highlights rows by Excel row number ("12",
 * "Blad!12") or by the value in the first column. Ref.p picks the sheet (1-based). */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Doc, ProjectId } from '../types/bundle'
import { useTable } from './data'

const colName = (i: number) => { let s = ''; i++; while (i > 0) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26) } return s }
const fmtCell = (v: string | number | null) => (v == null ? '' : typeof v === 'number' ? (Number.isInteger(v) ? String(v) : String(Math.round(v * 100) / 100).replace('.', ',')) : v)

export function TableView({ id, doc, header, p, rows, focusKey }: { id: ProjectId; doc: Doc; header?: ReactNode; p: number; rows?: string[]; focusKey: string }) {
  const t = useTable(id, doc.id)
  const [sheet, setSheet] = useState(Math.max(0, p - 1))
  const scroll = useRef<HTMLDivElement>(null)

  const wanted = useMemo(() => {
    const out: { sheet?: string; key: string }[] = []
    for (const r of rows ?? []) { const i = r.indexOf('!'); out.push(i > 0 ? { sheet: r.slice(0, i), key: r.slice(i + 1) } : { key: r }) }
    return out
  }, [rows])

  useEffect(() => {
    if (!t) return
    const named = wanted.find((w) => w.sheet)
    const si = named ? t.sheets.findIndex((s) => s.name === named.sheet) : -1
    setSheet(si >= 0 ? si : Math.min(Math.max(0, p - 1), t.sheets.length - 1))
  }, [t, p, wanted, focusKey])

  const sh = t?.sheets[sheet]
  const hl = (cells: (string | number | null)[], rowNo: number) => wanted.some((w) => (!w.sheet || w.sheet === sh?.name) && (w.key === String(rowNo) || (cells[0] != null && String(cells[0]) === w.key)))

  useEffect(() => {
    const tm = setTimeout(() => {
      const c = scroll.current
      const f = c?.querySelector<HTMLElement>('[data-focus="true"]')
      if (!c) return
      if (!f) { c.scrollTo({ top: 0, left: 0 }); return }
      c.scrollTo({ top: Math.max(0, f.offsetTop - 90), behavior: 'smooth' })
    }, 60)
    return () => clearTimeout(tm)
  }, [sheet, focusKey, !!t])

  const ncol = sh ? Math.max(sh.cols.length, ...sh.rows.map((r) => r.length)) : 0
  const widths = useMemo(() => {
    if (!sh) return []
    return Array.from({ length: ncol }, (_, ci) => {
      let n = String(sh.cols[ci] ?? '').length
      for (const r of sh.rows.slice(0, 300)) n = Math.max(n, fmtCell(r[ci] ?? null).length)
      return Math.round(Math.min(280, Math.max(56, n * 6.6 + 18)))
    })
  }, [sh, ncol])
  const grid = `44px ${widths.map((w) => `${w}px`).join(' ')}`
  let firstHl = true

  return (
    <div style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: '1 1 auto' }}>
      {header && <div style={bar}>{header}</div>}
      <div ref={scroll} style={{ position: 'relative', overflow: 'auto', flex: '1 1 auto', minHeight: 0, background: 'rgba(0,0,0,.035)', padding: 14, overscrollBehavior: 'contain' }}>
        {!sh ? (
          <div style={{ background: '#fff', borderRadius: 8, height: 280, boxShadow: '0 1px 3px rgba(16,24,40,.12)' }} />
        ) : (
          <div style={{ display: 'inline-block', minWidth: '100%', background: '#fff', borderRadius: 8, boxShadow: '0 1px 3px rgba(16,24,40,.12)', fontSize: 12, overflow: 'hidden' }}>
            <div style={{ display: 'grid', gridTemplateColumns: grid, position: 'sticky', top: 0, zIndex: 2, background: '#F6F5F2', color: 'var(--ink-2)', fontSize: 11 }}>
              <span style={{ ...cell, borderRight: '1px solid var(--line)' }} />
              {Array.from({ length: ncol }, (_, i) => <span key={i} style={{ ...cell, textAlign: 'center', borderRight: '1px solid var(--line)' }}>{colName(i)}</span>)}
            </div>
            {[sh.cols as (string | number | null)[], ...sh.rows].map((r, ri) => {
              const rowNo = ri + 1
              const on = ri > 0 && hl(r, rowNo)
              const focus = on && firstHl
              if (focus) firstHl = false
              return (
                <div key={ri} data-focus={focus} style={{ display: 'grid', gridTemplateColumns: grid, background: on ? 'rgba(94,125,87,.10)' : ri === 0 ? '#FBFAF8' : undefined, boxShadow: on ? 'inset 3px 0 0 #5E8A70' : undefined, fontWeight: ri === 0 ? 500 : 400 }}>
                  <span className="num" style={{ ...cell, background: on ? 'rgba(94,125,87,.16)' : '#F6F5F2', color: 'var(--ink-2)', fontSize: 11, textAlign: 'center', borderRight: '1px solid var(--line)' }}>{rowNo}</span>
                  {Array.from({ length: ncol }, (_, ci) => { const v = r[ci] ?? null; return <span key={ci} className={typeof v === 'number' ? 'num ell' : 'ell'} title={v == null ? undefined : String(v)} style={{ ...cell, textAlign: typeof v === 'number' ? 'right' : 'left', borderRight: '1px solid var(--div)', maxWidth: 260 }}>{fmtCell(v)}</span> })}
                </div>
              )
            })}
          </div>
        )}
      </div>
      {t && t.sheets.length > 1 && (
        <div role="tablist" aria-label="Blad" style={{ display: 'flex', gap: 2, padding: '6px 10px', borderTop: '1px solid var(--row)', flex: 'none', overflowX: 'auto', scrollbarWidth: 'none' }}>
          {t.sheets.map((s, i) => (
            <button key={s.name + i} role="tab" aria-selected={i === sheet} className="b" onClick={() => setSheet(i)} style={{ height: 28, padding: '0 12px', borderRadius: 8, fontSize: 12.5, whiteSpace: 'nowrap', background: i === sheet ? 'var(--chip)' : 'transparent', fontWeight: i === sheet ? 500 : 400, boxShadow: i === sheet ? 'inset 0 -2px 0 #5E8A70' : undefined }}>{s.name}</button>
          ))}
        </div>
      )}
    </div>
  )
}

const bar: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '8px 10px 8px 12px', borderBottom: '1px solid var(--row)', flex: 'none', minHeight: 50 }
const cell: React.CSSProperties = { padding: '5px 8px', borderBottom: '1px solid var(--div)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', minWidth: 0 }
