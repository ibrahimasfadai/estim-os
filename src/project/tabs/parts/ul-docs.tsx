// Owner: U3. Document rows for the Underlag tab: name, page-status bar (each page opens), result, posts.
import type { Doc, Ref } from '../../../types/bundle'
import { useProject } from '../../context'
import { fmtH, plural } from '../../../lib/format'
import { PSTATE, pageState } from '../../../viewers/status'

const ORDER = ['EL', 'Beskrivning', 'AF', 'Produktblad', 'Övriga', 'Bygg', 'K', 'A', 'Original']
const LABEL: Record<string, string> = { EL: 'El-handlingar', AF: 'Administrativa föreskrifter', 'Övriga': 'Övriga handlingar', A: 'Arkitektritningar', Bygg: 'Bygghandlingar', K: 'Konstruktion', Original: 'Originalritningar', Beskrivning: 'Beskrivning och offert', Produktblad: 'Produktblad' }
export const groupLabel = (g: string) => LABEL[g] ?? g

export function orderGroups(docs: Doc[]): [string, Doc[]][] {
  const m = new Map<string, Doc[]>()
  for (const d of docs) m.set(d.group, [...(m.get(d.group) ?? []), d])
  const rank = (g: string) => { const i = ORDER.indexOf(g); return i < 0 ? ORDER.indexOf('A') - 0.5 : i }
  return [...m.entries()].sort((a, z) => rank(a[0]) - rank(z[0]))
}

export function DocRow({ d, on, onOpen, posts, activePage }: { d: Doc; on: boolean; onOpen: (r: Ref) => void; posts: { n: number; h: number }; activePage: number | null }) {
  const { b } = useProject()
  const n = d.pages.length
  const states = d.pages.map((_, i) => pageState(b, d, i + 1))
  const gave = states.filter((s) => s === 'link').length
  const krav = states.filter((s) => s === 'krav').length
  const first = Math.max(1, states.indexOf('link') + 1 || states.indexOf('krav') + 1 || 1)
  const result = !d.relevant ? 'Inget för el'
    : d.view === 'table' ? (gave || krav ? 'Gav poster' : 'Läst')
    : gave ? (n === 1 ? 'Gav poster' : `${plural(gave, 'sida', 'sidor')} gav poster`)
    : krav ? (n === 1 ? 'Gav krav eller frågor' : `${plural(krav, 'sida', 'sidor')} gav krav`)
    : states.every((s) => s === 'info') ? 'Inget för el' : 'Läst'
  const pagesTxt = d.view === 'table' ? 'Excel-lista' : d.view === 'deepzoom' ? `Ritning${d.sheet?.size ? ` ${d.sheet.size}` : ''}` : plural(n, 'sida', 'sidor')
  const segW = n > 40 ? 0 : n > 1 ? Math.max(3, Math.min(14, Math.floor(130 / n) - 2)) : 28

  return (
    <div className={on ? undefined : 'hov'} onClick={() => onOpen({ d: d.id, p: first })}
      style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 150px 170px', gap: 16, alignItems: 'center', padding: '11px 20px', borderBottom: '1px solid var(--row)', cursor: 'pointer', background: on ? 'rgba(94,125,87,.07)' : undefined, boxShadow: on ? 'inset 3px 0 0 #5E8A70' : undefined }}>
      <button className="b" onClick={(e) => { e.stopPropagation(); onOpen({ d: d.id, p: first }) }} style={{ minWidth: 0 }}>
        <span className="ell" style={{ display: 'block', fontSize: 14, lineHeight: 1.4, color: d.relevant ? 'var(--ink)' : 'var(--ink-2)' }} title={d.name}>{d.name}</span>
        <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 1 }}>{d.type}{d.sheet?.scale ? ` · ${d.sheet.scale}` : ''}</span>
      </button>
      <span style={{ minWidth: 0 }}>
        <span className="num" style={{ display: 'block', fontSize: 13 }}>{pagesTxt}</span>
        {segW > 0 ? (
          <span style={{ display: 'flex', gap: 2, marginTop: 6, flexWrap: 'nowrap' }}>
            {states.map((s, i) => (
              <button key={i} className="b" onClick={(e) => { e.stopPropagation(); onOpen({ d: d.id, p: i + 1 }) }} title={`Sida ${i + 1} · ${PSTATE[s].label}`} aria-label={`Öppna sida ${i + 1}, ${PSTATE[s].label.toLowerCase()}`}
                style={{ width: segW, height: activePage === i + 1 ? 10 : 6, marginTop: activePage === i + 1 ? -2 : 0, borderRadius: 2, background: PSTATE[s].bar, flex: 'none', boxShadow: activePage === i + 1 ? '0 0 0 1.5px var(--ink)' : undefined, transition: 'height .12s' }} />
            ))}
          </span>
        ) : (
          <span style={{ display: 'flex', height: 6, marginTop: 6, width: 130, borderRadius: 2, overflow: 'hidden' }}>
            {states.map((s, i) => <span key={i} style={{ flex: '1 1 0', background: PSTATE[s].bar }} />)}
          </span>
        )}
      </span>
      <span className="num" style={{ fontSize: 13, lineHeight: 1.45, minWidth: 0 }}>
        <span className="ell" style={{ display: 'block', color: d.relevant ? 'var(--ink)' : 'var(--ink-2)' }}>{result}</span>
        <span className="ell" style={{ display: 'block', color: 'var(--ink-2)' }}>{posts.n ? `${plural(posts.n, 'post', 'poster')} · ${fmtH(posts.h)} h` : d.relevant ? 'Ingen post kopplad' : ''}</span>
      </span>
    </div>
  )
}
