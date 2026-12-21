// Owner: U3. Underlag (reference design tabDoc, "Allt underlag"): one card with a file picker, the document table
// (Dokument · Sidor · Medräknat · Inte medräknat), what is missing and what disagrees, and the totals on the right.
// Every document and flag opens in the Källpanel.
import { useEffect, useMemo, useState } from 'react'
import type { Doc, Flag, Krav, Ref } from '../../types/bundle'
import { useProject } from '../context'
import { fmtH, fmtNum, plural } from '../../lib/format'
import { StatusGlyph } from '../../ui/StatusGlyph'
import { keptPages, postsOnDoc } from '../../viewers/pageIndex'
import { elWordsOn, isElDoc, pageState, toReview, type PState } from '../../viewers/status'
import { hasCoverage, kravKey } from '../../lib/truth'
import { orderGroups } from './parts/ul-docs'
import { Receipt, SubHead, type At } from './parts/ul-pages'

type Kind = 'link' | 'krav' | 'info' | 'scan'
const KIND_OF: Record<PState, Kind> = { link: 'link', krav: 'krav', read: 'info', info: 'info', none: 'info', image: 'scan' }
const BAR: Record<Kind, string> = { link: 'rgba(23,22,43,.6)', krav: 'rgba(23,22,43,.38)', info: 'rgba(23,22,43,.10)', scan: '#B9705F' }
const GRID = 'minmax(0,1fr) 120px 150px minmax(150px,.8fr)'
const ROW_LIMIT = 14

export default function Underlag() {
  const { b, calc, select, target, sel, edits, review } = useProject()
  const openDoc = (ref: Ref) => select(null, ref)
  const openFlag = (f: Flag) => select(`f:${f.id}`, f.refs[0])
  const openKrav = (k: Krav) => select(`k:${k.id}`, k.refs[0])

  const docs = useMemo(() => orderGroups(b.docs).flatMap(([, ds]) => ds), [b])
  const rows = useMemo(() => docs.map((d) => {
    const c: Record<Kind, number> = { link: 0, krav: 0, info: 0, scan: 0 }
    const states = d.pages.map((_, i) => pageState(b, d, i + 1))
    for (const s of states) c[KIND_OF[s]]++
    const rev = states.filter((s, i) => toReview(b, d, i + 1, s)).length
    const words = [...new Set(states.flatMap((s, i) => (toReview(b, d, i + 1, s) ? elWordsOn(b, d, i + 1) : [])))]
    const nrs = postsOnDoc(b, d.id).filter((nr) => calc.posts[nr])
    const h = nrs.reduce((a, nr) => a + (calc.posts[nr].inTotal ? calc.posts[nr].h : 0), 0)
    // a private reading keeps only its cited pages, and a document none of whose pages it cites opens nowhere
    const kept = keptPages(review, d.id), want = Math.max(1, states.indexOf('link') + 1 || states.indexOf('krav') + 1 || 1)
    const first = !kept || kept.includes(want) ? want : kept[0] ?? null
    return { d, c, n: nrs.length, h, first, rev, words }
  }), [b, calc, docs, review])

  const tot = rows.reduce((a, r) => ({ link: a.link + r.c.link, krav: a.krav + r.c.krav, info: a.info + r.c.info, scan: a.scan + r.c.scan }), { link: 0, krav: 0, info: 0, scan: 0 })
  const elFree = rows.reduce((a, r) => a + r.rev, 0)
  const lists = b.docs.filter((d) => d.view === 'table').length
  const pages = b.docs.filter((d) => d.view !== 'table').reduce((a, d) => a + d.pages.length, 0)
  const linked = b.posts.filter((p) => p.refs.length || p.qtyRefs?.length || p.qFrom).length
  const saknas = b.flags.filter((f) => f.kind === 'saknas')
  const motstrid = b.flags.filter((f) => f.kind === 'motstrid')

  const [all, setAll] = useState(rows.length <= ROW_LIMIT + 4)
  const shown = all ? rows : rows.slice(0, ROW_LIMIT)
  const receipt = hasCoverage(b)
  const [at, setAt] = useState<At | null>(null)
  const open = b.krav.filter((k) => kravKey(k) === 'utan').length

  useEffect(() => {
    if (!sel?.startsWith('f:')) return
    const t = setTimeout(() => document.querySelector(`[data-testid="flag-${sel.slice(2)}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 120)
    return () => clearTimeout(t)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const totals: [string, number, 'check' | 'half' | 'ring' | 'x'][] = [
    ['Gav poster', tot.link, 'check'], ['Gav leveranskrav', tot.krav, 'half'], ['El-sidor att granska', elFree, 'half'], ['VVS, bygg och övriga discipliner', tot.info - elFree, 'ring'],
    ['Skannad, svårläst', tot.scan, 'x'], ['Handlingar som saknas', saknas.length, 'x'],
    ['Leveranskrav utan post', open, 'half'],
  ]

  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <section className="card" style={{ overflow: 'hidden', display: 'flex', flexWrap: 'wrap' }}>
        <div style={{ flex: '999 1 520px', minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '14px 18px', borderBottom: '1px solid var(--row)' }}>
            <label style={{ position: 'relative', display: 'flex', alignItems: 'center', flex: '0 1 440px', minWidth: 0 }}>
              <span style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>Fil</span>
              <select className="in" data-testid="ul-file" value={target?.d ?? '__all'} onChange={(e) => {
                const r = rows.find((x) => x.d.id === e.target.value)
                if (r?.first) openDoc({ d: r.d.id, p: r.first }); else select(null)
              }} style={{ width: '100%', height: 38, paddingRight: 34, fontSize: 14, fontWeight: 500, appearance: 'none', WebkitAppearance: 'none', cursor: 'pointer' }}>
                <option value="__all">Allt underlag · {plural(b.files.length, 'fil', 'filer')}</option>
                {rows.map((r) => <option key={r.d.id} value={r.d.id} disabled={!r.first}>{r.d.name}</option>)}
              </select>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#5F5E6B" strokeWidth="1.8" aria-hidden="true" style={{ position: 'absolute', right: 12, pointerEvents: 'none' }}><path d="M6 9l6 6 6-6" /></svg>
            </label>
            {receipt && edits === 'all' && <button className="btn" data-testid="missing-open" onClick={() => setAt({})} style={{ height: 38, fontSize: 14 }}>Något saknas</button>}
          </div>
          <div style={{ overflowX: 'auto' }}><div style={{ minWidth: 620 }}>
            {receipt ? <Receipt b={b} docs={rows} at={at} setAt={setAt} onOpen={openDoc} onKrav={openKrav} /> : <>
            <div style={{ display: 'grid', gridTemplateColumns: GRID, gap: 14, padding: '10px 18px', fontSize: 12.5, color: 'var(--ink-2)', borderBottom: '1px solid var(--row)' }}>
              <span>Dokument</span><span>Sidor</span><span>Medräknat</span><span>Inte medräknat</span>
            </div>
            {shown.map((r) => <DocRow key={r.d.id} {...r} on={target?.d === r.d.id} onOpen={openDoc} />)}
            {rows.length > ROW_LIMIT && !(rows.length <= ROW_LIMIT + 4) && (
              <button className="b hov" onClick={() => setAll((x) => !x)} style={{ display: 'block', width: '100%', padding: '12px 18px', fontSize: 13, color: 'var(--ink-2)', borderBottom: '1px solid var(--row)', textAlign: 'left' }}>
                {all ? 'Visa färre' : `Visa alla ${fmtNum(rows.length)}`}
              </button>
            )}
            {(b.unrendered ?? []).map((u, i) => (
              <div key={i} id={i ? undefined : 'ul-unread'} style={{ display: 'grid', gridTemplateColumns: GRID, gap: 14, alignItems: 'center', padding: '12px 18px', borderBottom: '1px solid var(--row)', scrollMarginTop: 16 }}>
                <span style={{ fontSize: 14, lineHeight: 1.4 }}>{u.label}</span>
                <span className="num" style={{ fontSize: 13 }}>{plural(u.files, 'fil', 'filer')}</span>
                <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>–</span>
                <Note glyph="ring" t={u.note} />
              </div>
            ))}
            </>}

            {saknas.length > 0 && <>
              <SubHead id="ul-saknas" title="Saknas i underlaget" count={plural(saknas.length, 'handling', 'handlingar')} />
              {saknas.map((f) => <FlagRow key={f.id} f={f} on={sel === `f:${f.id}`} onOpen={() => openFlag(f)} />)}
            </>}
            {motstrid.length > 0 && <>
              <SubHead id="ul-motstrid" title="Uppgifter som går isär" count={plural(motstrid.length, 'uppgift', 'uppgifter')} />
              {motstrid.map((f) => <FlagRow key={f.id} f={f} on={sel === `f:${f.id}`} onOpen={() => openFlag(f)} />)}
            </>}
          </div></div>
        </div>

        <aside aria-label="Underlaget" style={{ flex: '1 1 260px', maxWidth: '100%', borderLeft: '1px solid var(--row)', minWidth: 0 }}>
          <div style={{ padding: 18 }}>
            <div className="num" style={{ fontSize: 14, fontWeight: 500 }}>{plural(b.files.length, 'fil', 'filer')} · {plural(pages, 'sida', 'sidor')}{lists ? ` + ${plural(lists, 'lista', 'listor')}` : ''}</div>
            <div style={{ fontSize: 13, color: 'var(--ink-2)', marginTop: 4, lineHeight: 1.45 }}>{fmtNum(linked)} av {fmtNum(b.posts.length)} poster är kopplade till underlaget</div>
          </div>
          <div style={{ padding: '0 18px 16px' }}>
            {totals.filter(([, n]) => n > 0).map(([l, n, g]) => (
              <div key={l} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'center', padding: '9px 0', borderTop: '1px solid var(--row)', fontSize: 13.5 }}>
                <span style={{ display: 'flex', gap: 8, alignItems: 'center' }}><span style={{ width: 12, display: 'flex', justifyContent: 'center' }}><StatusGlyph kind={g} /></span>{l}</span>
                <span className="num">{fmtNum(n)}</span>
              </div>
            ))}
          </div>
        </aside>
      </section>
    </main>
  )
}

function Note({ glyph, t }: { glyph: 'check' | 'half' | 'ring' | 'x'; t: string }) {
  return (
    <span style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr)', gap: 8, alignItems: 'center', fontSize: 13, lineHeight: 1.4 }}>
      <span style={{ display: 'flex', justifyContent: 'center' }}><StatusGlyph kind={glyph} /></span><span>{t}</span>
    </span>
  )
}

function DocRow({ d, c, n, h, first, rev, words, on, onOpen }: { d: Doc; c: Record<Kind, number>; n: number; h: number; first: number | null; rev: number; words: string[]; on: boolean; onOpen: (r: Ref) => void }) {
  const pagesTxt = d.view === 'table' ? 'Lista' : d.view === 'deepzoom' ? 'Ritning' : plural(d.pages.length, 'sida', 'sidor')
  const notes: [('check' | 'half' | 'ring' | 'x'), string][] = []
  if (c.scan) notes.push(['x', c.scan === 1 ? '1 sida skannad, svårläst' : `${c.scan} sidor skannade, svårlästa`])
  if (c.krav && !n) notes.push(['half', c.krav === 1 ? '1 sida gav leveranskrav utan post' : `${c.krav} sidor gav leveranskrav utan post`])
  const el = isElDoc(d)
  if (rev && !el) notes.push(['half', `${rev === 1 ? '1 sida' : `${rev} sidor`} med el-ord: ${words.join(', ')}`])
  const rest = el ? c.info : c.info - rev
  if (rest && d.pages.length > 1 && (n || c.krav || rev)) notes.push([el ? 'half' : 'ring', rest === 1 ? '1 sida inte kopplad' : `${rest} sidor inte kopplade`])
  if (!notes.length) notes.push(n ? ['check', 'Allt medräknat'] : [el ? 'half' : 'ring', 'Inte kopplad'])
  return (
    <button className={first ? 'b hov' : 'b'} data-testid={`ul-doc-${d.id}`} disabled={!first} onClick={() => first && onOpen({ d: d.id, p: first })}
      style={{ display: 'grid', gridTemplateColumns: GRID, gap: 14, alignItems: 'center', width: '100%', padding: '12px 18px', borderBottom: '1px solid var(--row)', textAlign: 'left', background: on ? 'rgba(23,22,43,.045)' : undefined, boxShadow: on ? 'inset 2px 0 0 var(--ink)' : undefined }}>
      <span style={{ minWidth: 0 }}>
        <span className="ell" style={{ display: 'block', fontSize: 14, lineHeight: 1.4 }} title={d.name}>{d.name}</span>
        <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{d.type}</span>
      </span>
      <span>
        <span className="num" style={{ display: 'block', fontSize: 13 }}>{pagesTxt}</span>
        <span style={{ display: 'flex', gap: 2, marginTop: 6, height: 4, width: 96 }}>
          {(['link', 'krav', 'info', 'scan'] as Kind[]).filter((k) => c[k]).map((k) => <span key={k} style={{ flex: c[k], borderRadius: 2, background: BAR[k] }} />)}
        </span>
      </span>
      <span className="num" style={{ fontSize: 13, lineHeight: 1.45 }}>
        <span style={{ display: 'block' }}>{plural(n, 'post', 'poster')}</span>
        <span style={{ display: 'block', color: 'var(--ink-2)' }}>{n ? `${fmtH(h)} h` : '–'}</span>
      </span>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>{notes.map(([g, t]) => <Note key={t} glyph={g} t={t} />)}</span>
    </button>
  )
}

function FlagRow({ f, on, onOpen }: { f: Flag; on: boolean; onOpen: () => void }) {
  const { calc } = useProject()
  const ps = f.posts.filter((nr) => calc.posts[nr])
  const h = ps.reduce((a, nr) => a + (calc.posts[nr].inTotal ? calc.posts[nr].h : 0), 0)
  const nrs = ps.length > 8 ? ps.slice(0, 8).join(', ') + ' …' : ps.join(', ')
  const red = f.kind === 'saknas'
  return (
    <button className="b hov" data-testid={`flag-${f.id}`} onClick={onOpen}
      style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: '6px 24px', alignItems: 'start', width: '100%', padding: '12px 18px', borderBottom: '1px solid var(--row)', textAlign: 'left', background: on ? 'rgba(23,22,43,.045)' : undefined, boxShadow: on ? 'inset 2px 0 0 var(--ink)' : undefined }}>
      <span style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr)', gap: 10, alignItems: 'start', minWidth: 0 }}>
        <span style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: 20 }}>
          <StatusGlyph kind={red ? 'x' : 'half'} />
        </span>
        <span style={{ minWidth: 0 }}>
          <span style={{ display: 'block', fontSize: 14, lineHeight: '20px' }}>{f.title}</span>
          <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2, lineHeight: 1.45 }}>{f.desc}</span>
        </span>
      </span>
      {ps.length > 0
        ? <span className="num" style={{ textAlign: 'right', fontSize: 13.5, whiteSpace: 'nowrap' }}>
            <span style={{ display: 'block', lineHeight: '20px' }}>Påverkar {plural(ps.length, 'post', 'poster')} · {fmtH(h)} h <span style={{ color: 'var(--arrow)' }}>→</span></span>
            <span style={{ display: 'block', fontSize: 12, color: 'var(--ink-2)', marginTop: 2 }}>{nrs}</span>
          </span>
        : <span style={{ fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>Ingen post kopplad</span>}
    </button>
  )
}
