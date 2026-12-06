// Owner: U3. Underlag (reference design tabDoc 670–770; design-spec §4 Underlag): what was read, what gave posts,
// what is missing and what disagrees. Every document and page opens in the Källpanel.
import { useEffect, useMemo, useState } from 'react'
import type { Doc, Flag, Ref } from '../../types/bundle'
import { useProject } from '../context'
import { useStore } from '../../state/store'
import { fmtH, fmtNum, plural } from '../../lib/format'
import { refLabel, sameRef } from '../../lib/refs'
import { StatusGlyph } from '../../ui/StatusGlyph'
import { postsOnDoc } from '../../viewers/pageIndex'
import { PSTATE, pageState, type PState } from '../../viewers/status'
import { DocRow, groupLabel, orderGroups } from './parts/ul-docs'

export default function Underlag() {
  const { b, calc, select, target, sel } = useProject()
  const setUi = useStore((s) => s.setUi)
  const ensurePanel = () => { if (useStore.getState().ui.panel === 'closed') setUi({ panel: 'open' }) }
  const openDoc = (ref: Ref) => { select(null, ref); ensurePanel() }
  const openFlag = (f: Flag, ref?: Ref) => { select(`f:${f.id}`, ref); ensurePanel() }

  const stats = useMemo(() => {
    const c: Record<PState, number> = { link: 0, krav: 0, read: 0, image: 0, info: 0, none: 0 }
    let pages = 0
    for (const d of b.docs) for (let p = 1; p <= d.pages.length; p++) { c[pageState(b, d, p)]++; pages++ }
    const linked = b.posts.filter((p) => p.refs.length || p.qtyRefs?.length || p.qFrom).length
    const lists = b.docs.filter((d) => d.view === 'table').length
    return { c, pages, linked, lists }
  }, [b])

  const groups = useMemo(() => orderGroups(b.docs), [b])
  const motstrid = b.flags.filter((f) => f.kind === 'motstrid')
  const saknas = b.flags.filter((f) => f.kind === 'saknas')
  const short = (d: string) => b.docs.find((x) => x.id === d)?.short ?? d
  const pagesOf = (d: string) => b.docs.find((x) => x.id === d)?.pages.length ?? 0
  const affects = (nrs: string[]) => {
    const ps = nrs.filter((nr) => calc.posts[nr])
    const h = ps.reduce((a, nr) => a + (calc.posts[nr].inTotal ? calc.posts[nr].h : 0), 0)
    return ps.length ? `Påverkar ${plural(ps.length, 'post', 'poster')} · ${fmtH(h)} h` : 'Ingen post kopplad'
  }

  // long flag lists show the first few; the selected flag is always shown and scrolled into view
  const LIMIT = 5
  const [open, setOpen] = useState<Record<string, boolean>>(() => {
    const f = sel?.startsWith('f:') ? b.flags.find((x) => `f:${x.id}` === sel) : undefined
    return f ? { [f.kind]: true } : {}
  })
  useEffect(() => {
    if (!sel?.startsWith('f:')) return
    const t = setTimeout(() => document.querySelector(`[data-testid="flag-${sel.slice(2)}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 120)
    return () => clearTimeout(t)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const limit = (list: Flag[], k: string) => (open[k] ? list : list.slice(0, LIMIT))
  const More = ({ list, k }: { list: Flag[]; k: string }) => list.length > LIMIT
    ? <button className="b hov" onClick={() => setOpen((o) => ({ ...o, [k]: !o[k] }))} style={{ display: 'block', width: '100%', padding: '12px 20px', fontSize: 13, color: 'var(--ink-2)' }}>{open[k] ? 'Visa färre' : `Visa alla ${fmtNum(list.length)}`}</button>
    : null

  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1100 }}>
        {/* summary */}
        <section className="card" style={{ padding: '22px 26px', display: 'flex', flexWrap: 'wrap', gap: '18px 36px', alignItems: 'center' }}>
          <div style={{ flex: '1 1 220px', minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
              <span className="num" style={{ fontSize: 44, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{fmtNum(stats.pages)}</span>
              <span style={{ fontSize: 15, color: 'var(--ink-2)' }}>sidor lästa</span>
            </div>
            <div style={{ fontSize: 13.5, color: 'var(--ink-2)', marginTop: 8, lineHeight: 1.55 }}>
              {plural(b.files.length, 'fil', 'filer')}{stats.lists ? ` · ${plural(stats.lists, 'Excel-lista', 'Excel-listor')}` : ''}
              <span style={{ display: 'block' }}>{fmtNum(stats.linked)} av {fmtNum(b.posts.length)} poster har sida i underlaget</span>
            </div>
          </div>
          <div style={{ flex: '1 1 300px', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 24px' }}>
            {(['link', 'krav', 'read', 'info', 'image'] as PState[]).filter((k) => k !== 'image' || stats.c.image).map((k) => (
              <div key={k} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, padding: '7px 0', borderTop: '1px solid var(--row)', fontSize: 13.5 }}>
                <span style={{ display: 'flex', gap: 8, alignItems: 'center', minWidth: 0 }}><span style={{ width: 10, height: 10, borderRadius: 3, background: PSTATE[k].bar, flex: 'none', boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.05)' }} /><span className="ell">{PSTATE[k].label}</span></span>
                <span className="num">{fmtNum(stats.c[k])}</span>
              </div>
            ))}
          </div>
        </section>

        {/* contradictions */}
        {motstrid.length > 0 && (
          <section className="card" style={{ overflow: 'hidden' }}>
            <Head title="Uppgifter som går isär" count={motstrid.length} sub="Två handlingar säger olika. Båda sidorna visas, och varje punkt blir en fråga eller ett förbehåll." />
            {limit(motstrid, 'motstrid').map((f) => (
              <FlagRow key={f.id} f={f} glyph="half" on={sel === `f:${f.id}`} target={target} short={short} pagesOf={pagesOf} aff={affects(f.posts)} onOpen={(r) => openFlag(f, r)} />
            ))}
            <More list={motstrid} k="motstrid" />
          </section>
        )}

        {/* missing */}
        {saknas.length > 0 && (
          <section className="card" style={{ overflow: 'hidden' }}>
            <Head title="Saknas i underlaget" count={saknas.length} sub="Handlingar som underlaget hänvisar till men som inte finns med." />
            {limit(saknas, 'saknas').map((f) => (
              <FlagRow key={f.id} f={f} glyph="x" on={sel === `f:${f.id}`} target={target} short={short} pagesOf={pagesOf} aff={affects(f.posts)} onOpen={(r) => openFlag(f, r)} />
            ))}
            <More list={saknas} k="saknas" />
          </section>
        )}

        {/* documents */}
        <section className="card" style={{ overflow: 'hidden' }}>
          <Head title="Handlingar" count={b.docs.length} sub="Klicka på en handling eller en sida för att öppna den i källpanelen." />
          {groups.map(([g, docs]) => <Group key={g} g={g} docs={docs} target={target} onOpen={openDoc} postCount={(d) => postCountOf(b, calc, d)} />)}
          {(b.unrendered ?? []).map((u, i) => (
            <div key={i} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: 16, padding: '12px 20px', borderTop: '1px solid var(--row)', fontSize: 13.5, color: 'var(--ink-2)' }}>
              <span style={{ minWidth: 0 }}><span style={{ color: 'var(--ink)' }}>{u.label}</span><span style={{ display: 'block', fontSize: 12.5, marginTop: 2 }}>{u.note}</span></span>
              <span className="num" style={{ whiteSpace: 'nowrap' }}>{plural(u.files, 'fil', 'filer')}</span>
            </div>
          ))}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 18px', padding: '12px 20px', borderTop: '1px solid var(--row)', fontSize: 12.5, color: 'var(--ink-2)' }}>
            {(['link', 'krav', 'read', 'info', 'image'] as PState[]).filter((k) => k !== 'image' || stats.c.image).map((k) => (
              <span key={k} style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}><span style={{ width: 14, height: 5, borderRadius: 2, background: PSTATE[k].bar }} />{PSTATE[k].label}</span>
            ))}
          </div>
        </section>
      </div>
    </main>
  )
}

function postCountOf(b: ReturnType<typeof useProject>['b'], calc: ReturnType<typeof useProject>['calc'], d: Doc) {
  const nrs = postsOnDoc(b, d.id)
  const h = nrs.reduce((a, nr) => a + (calc.posts[nr]?.inTotal ? calc.posts[nr].h : 0), 0)
  return { n: nrs.length, h }
}

function Head({ title, count, sub }: { title: string; count: number; sub?: string }) {
  return (
    <div style={{ padding: '18px 20px 12px', borderBottom: '1px solid var(--row)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
        <h2 style={{ margin: 0, fontSize: 17, fontWeight: 500, letterSpacing: '-0.01em' }}>{title}</h2>
        <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{fmtNum(count)}</span>
      </div>
      {sub && <div style={{ fontSize: 13, color: 'var(--ink-2)', marginTop: 4 }}>{sub}</div>}
    </div>
  )
}

function FlagRow({ f, glyph, on, target, short, pagesOf, aff, onOpen }: { f: Flag; glyph: 'half' | 'x'; on: boolean; target: Ref | null; short: (d: string) => string; pagesOf: (d: string) => number; aff: string; onOpen: (r?: Ref) => void }) {
  const { b } = useProject()
  const q = f.q ? b.questions.find((x) => x.id === f.q) : undefined
  return (
    <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--row)', background: on ? 'rgba(94,125,87,.06)' : undefined, boxShadow: on ? 'inset 3px 0 0 #5E8A70' : undefined }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: '4px 20px', alignItems: 'start' }}>
        <button className="b" data-testid={`flag-${f.id}`} onClick={() => onOpen()} style={{ display: 'grid', gridTemplateColumns: '12px minmax(0,1fr)', gap: 10, alignItems: 'start', minWidth: 0 }}>
          <span style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: 21 }}><StatusGlyph kind={glyph} /></span>
          <span style={{ minWidth: 0 }}>
            <span style={{ display: 'block', fontSize: 14.5, lineHeight: '21px', fontWeight: 500 }}>{f.title}</span>
            <span style={{ display: 'block', fontSize: 13, color: 'var(--ink-2)', marginTop: 2, lineHeight: 1.5 }}>{f.desc}</span>
          </span>
        </button>
        <span className="num" style={{ textAlign: 'right', fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap', lineHeight: '21px' }}>
          {aff}
          {q && <span style={{ display: 'block', fontSize: 12.5 }}>Fråga {q.n}</span>}
        </span>
      </div>
      {f.refs.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 10, paddingLeft: 22 }}>
          {f.refs.map((r, i) => {
            const active = on && sameRef(r, target)
            return (
              <button key={i} className="b" onClick={() => onOpen(r)} aria-pressed={active} title={r.q ? `”${r.q}”` : undefined}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6, maxWidth: '100%', minHeight: 28, padding: '3px 11px', borderRadius: 999, fontSize: 12.5, background: active ? 'var(--ink)' : 'var(--chip)', color: active ? '#fff' : 'var(--ink)' }}>
                <span className="mono" style={{ fontWeight: 500, flex: 'none' }}>{refLabel(r, short, pagesOf)}</span>
                {r.q && <span className="ell" style={{ maxWidth: 300, color: active ? '#D4D4D8' : 'var(--ink-2)' }}>”{r.q}”</span>}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}

function Group({ g, docs, target, onOpen, postCount }: { g: string; docs: Doc[]; target: Ref | null; onOpen: (r: Ref) => void; postCount: (d: Doc) => { n: number; h: number } }) {
  const allIrrelevant = docs.every((d) => !d.relevant)
  const many = docs.length > (allIrrelevant ? 6 : 20)
  const [open, setOpen] = useState(!many)
  const pages = docs.reduce((a, d) => a + d.pages.length, 0)
  const shown = open ? docs : docs.slice(0, allIrrelevant ? 3 : 6)
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, padding: '14px 20px 8px', background: 'var(--sechead)', borderBottom: '1px solid var(--row)' }}>
        <span style={{ fontSize: 14, fontWeight: 500 }}>{groupLabel(g)}</span>
        <span className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{plural(docs.length, 'handling', 'handlingar')} · {plural(pages, 'sida', 'sidor')}{allIrrelevant ? ' · inget för el' : ''}</span>
      </div>
      {shown.map((d) => <DocRow key={d.id} d={d} on={target?.d === d.id} onOpen={onOpen} posts={postCount(d)} activePage={target?.d === d.id ? target.p : null} />)}
      {many && (
        <button className="b hov" onClick={() => setOpen((x) => !x)} style={{ display: 'block', width: '100%', padding: '11px 20px', fontSize: 13, color: 'var(--ink-2)', borderBottom: '1px solid var(--row)' }}>
          {open ? 'Visa färre' : `Visa alla ${fmtNum(docs.length)}`}
        </button>
      )}
    </div>
  )
}
