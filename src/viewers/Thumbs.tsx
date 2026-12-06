/** Horizontal thumbnail strip with a status line under each page. */
import { useEffect, useRef } from 'react'
import type { Doc, ProjectBundle, ProjectId } from '../types/bundle'
import { asset } from '../projects'
import { SafeImg } from './SafeImg'
import { PSTATE, pageState } from './status'

export function Thumbs({ id, b, doc, pages, p, onPage, arOf }: { id: ProjectId; b: ProjectBundle; doc: Doc; pages: number; p: number; onPage: (p: number) => void; arOf?: (p: number) => number }) {
  const strip = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const s = strip.current
    const el = s?.querySelector<HTMLElement>('[aria-current="page"]')
    if (!s || !el) return
    const l = el.offsetLeft - s.offsetLeft
    if (l < s.scrollLeft + 8 || l + el.offsetWidth > s.scrollLeft + s.clientWidth - 8) s.scrollTo({ left: Math.max(0, l - s.clientWidth / 2 + el.offsetWidth / 2), behavior: 'smooth' })
  }, [p, doc.id])
  return (
    <div ref={strip} role="list" aria-label="Sidor" style={{ display: 'flex', gap: 3, overflowX: 'auto', scrollbarWidth: 'thin', padding: '8px 10px', borderBottom: '1px solid var(--row)', flex: 'none' }}>
      {Array.from({ length: pages }, (_, i) => {
        const n = i + 1
        const on = n === p
        const st = PSTATE[pageState(b, doc, n)]
        const ar = arOf?.(n) ?? 1.414
        const h = 46, w = Math.round(Math.min(64, Math.max(30, h / ar)))
        return (
          <button key={n} role="listitem" className="b" aria-current={on ? 'page' : undefined} aria-label={`Sida ${n}, ${st.label.toLowerCase()}`} title={`Sida ${n} · ${st.label}`} onClick={() => onPage(n)}
            style={{ flex: 'none', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 3, padding: 4, borderRadius: 8, background: on ? 'var(--chip)' : 'transparent', boxShadow: on ? 'inset 0 0 0 1.5px var(--ink)' : 'none' }}>
            <span style={{ position: 'relative', display: 'block', width: w, height: h, borderRadius: 3, background: '#fff', boxShadow: '0 0 0 1px rgba(0,0,0,.07)', overflow: 'hidden' }}>
              <SafeImg src={asset.thumb(id, doc.id, n)} style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }} />
            </span>
            <span style={{ display: 'block', width: w, height: 3, borderRadius: 2, background: st.strip }} />
            <span className="num" style={{ fontSize: 11, lineHeight: 1, color: on ? 'var(--ink)' : 'var(--ink-2)' }}>{n}</span>
          </button>
        )
      })}
    </div>
  )
}
