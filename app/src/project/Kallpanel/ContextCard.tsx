/** The top of the Källpanel: what is selected, its key facts, its sources and what it relates to. */
import { FIELD_FILL, FLAG_KIND, anbudLists, type KravKey, SET_ASIDE, basisText, byColleague, fieldFill, kindLabel, kravKey, noSourceText, origin, sectionUnknown, sourceLabel, tSource, uncountedPost, unknownQty } from '../../lib/truth'
import { tabOpen } from '../../app/nav'
import { useState, type CSSProperties, type ReactNode } from 'react'
import { Check, FileText, Package } from 'lucide-react'
import type { Doc, Flag, Post, ProjectBundle, Ref } from '../../types/bundle'
import type { PostCalc } from '../../types/calc'
import { anbudField, refsOf, useProject } from '../context'
import { useStore } from '../../state/store'
import { fmtDate, fmtH, fmtNum, fmtT, plural } from '../../lib/format'
import { fmtH1, fmtQ, serieOf, useGoTab } from '../tabs/parts/ov-shared'
import { KR_ST } from '../tabs/parts/kr-status'
import { chipNames, distinctPlaces, quoted, refKey, refLabel, samePlace, sameRef } from '../../lib/refs'
import { LevelChip } from '../../ui/LevelChip'
import { useMe } from '../../app/me'
import { NormChip } from '../../ui/NormChip'
import { StatusGlyph } from '../../ui/StatusGlyph'
import { LV, type GlyphKind } from '../../ui/level'
import { SafeImg } from '../../viewers/SafeImg'
import { useGuides, useLabels, useOverlaps } from '../../viewers/data'
import { COUNTS, drawingCount, noCountWhy, sheetSum } from '../../lib/marks'
import { thingsOn } from '../../viewers/pageIndex'
import { isDrawing, isList } from '../tabs/parts/ul-docs'
import { MaterialLinks, PurchaseFacts } from './MaterialLinks'
import { takes } from '../review'
import { toast } from '../../export/download'
import { Comment, Quantity } from './Quantity'

export const KRAV_ST: Record<KravKey, string> = { kalkyl: 'Kopplad till kalkylen', utan: 'Ingen egen post', fraga: 'Fråga till beställaren', info: KR_ST.info, ej: KR_ST.ej }
const CHECK_ST: Record<string, string> = { med: 'Med i kalkylen', saknas: 'Saknas i kalkylen', ingarej: 'Ingår ej enligt underlaget', utanfor: 'Utanför timmar' }

export interface CardProps { sel: string | null; shown: Ref | null; onPulse: (on: boolean) => void; sectionRefs: { ref: Ref; n: number }[] }

export function ContextCard({ sel, shown, onPulse, sectionRefs }: CardProps) {
  const { id, b, openRef, select, review, doc: docOf } = useProject()
  const guides = useGuides(id)
  const short = (d: string) => docOf(d)?.short ?? d
  const pages = (d: string) => docOf(d)?.pages.length ?? 0
  const places = distinctPlaces([...countFrom(b.posts.find((x) => sel === `p:${x.nr}`)), ...refsOf(b, sel)])
  const names = chipNames(places, (r) => refLabel(r, short, pages))
  const name = (r: Ref) => names.get(refKey(places.find((x) => samePlace(x, r)) ?? r)) ?? refLabel(r, short, pages)
  const summary = (r: Ref) => docOf(r.d)?.pages[r.p - 1]?.summary
  const chips: Chips = (refs, small = false) => distinctPlaces(refs).map((r, i) => <RefChip key={i} on={samePlace(r, shown)} label={name(r)} title={summary(r) ? `${name(r)} · ${summary(r)}` : name(r)} onClick={() => openRef(r)} onPulse={onPulse} small={small} />)

  if (!sel) return <Empty />
  const [kind, a, c] = sel.split(':')
  const body = (() => {
    switch (kind) {
      case 'p': { const p = b.posts.find((x) => x.nr === a); return p ? <PostCard p={p} chips={chips} /> : null }
      case 's': return <SectionCard k={a} shown={shown} refs={sectionRefs} onPulse={onPulse} />
      case 'f': {
        const f = b.flags.find((x) => x.id === a); if (!f) return null
        const { label, glyph } = flagTag(b, f)
        return <Card kind={label} glyph={glyph} title={f.title} text={f.desc} chips={chips(f.refs)} />
      }
      case 'k': {
        const k = b.krav.find((x) => x.id === a); if (!k) return null
        const kk = kravKey(k)
        return <Card kind={`Leveranskrav · ${kindLabel(k)}`} glyph={kk === 'kalkyl' ? 'check' : kk === 'utan' || kk === 'fraga' ? 'half' : 'ring'} title={k.text} chips={chips(k.refs)}>
          <Facts rows={k.why ? [['Status', SET_ASIDE], ['Varför', k.why]] : [['Status', KRAV_ST[kk]]]} />
          <MaterialLinks b={b} item={k} select={select} />
          <PostLinks nrs={k.posts ?? []} />
        </Card>
      }
      case 'c': {
        const ck = b.checklist.find((x) => x.id === a); if (!ck) return null
        return <CheckCard id={ck.id} chips={chips} />
      }
      case 'row': {
        const t = b.tables.find((x) => x.id === a); const r = t?.rows.find((x) => x.id === c); if (!t || !r) return null
        const first = t.cols[0]
        const why = t.id === COUNTS ? guides?.counts[r.id] : undefined
        return <Card kind={t.title} glyph="ring" title={String(r.cells[first.k] || (t.cols.map((cl) => r.cells[cl.k]).find((v) => v !== undefined && v !== '') ?? ''))} lvl={r.lvl} chips={chips(r.refs ?? [])}>
          <Facts rows={[...t.cols.slice(1).filter((cl) => r.cells[cl.k] !== undefined && r.cells[cl.k] !== '').map((cl): [string, ReactNode] => [cl.label, typeof r.cells[cl.k] === 'number' ? <span className="num">{why && cl.k === 'n' ? 'ca ' : ''}{fmtNum(r.cells[cl.k] as number, Number.isInteger(r.cells[cl.k]) ? 0 : 1)}</span> : String(r.cells[cl.k])]),
            ...(why ? [['Vägledande ritning', <Why key="why" refs={[why]} chips={chips} />] as [string, ReactNode]] : [])]} wide />
          <PostLinks nrs={r.posts ?? []} />
        </Card>
      }
      case 'sym': return <SymCard doc={a} code={c} />
      case 'anbf': {
        const f = anbudField(b, a); if (!f) return null
        const who = fieldFill(f)
        return <Card kind="Anbudsformulär" glyph={who === 'tender' ? 'check' : 'ring'} title={f.label} chips={chips(refsOf(b, sel))}>
          <Facts rows={[['Fylls i', who ? FIELD_FILL[who] : undefined], ['Värde', f.kind === 'readonly' ? f.value : undefined]]} />
        </Card>
      }
      case 'prod': {
        const p = b.products.find((x) => x.id === a); if (!p) return null
        return <Card kind="Produkt" glyph="ring" title={p.name} lvl={p.lvl} chips={chips(p.refs)}>
          <div style={{ display: 'flex', gap: 14, marginTop: 12 }}>
            <span style={{ position: 'relative', width: 84, height: 84, borderRadius: 10, background: 'var(--chip)', flex: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--arrow)', overflow: 'hidden' }}>
              <Package size={26} strokeWidth={1.6} />
              {p.img && <SafeImg src={p.img} style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />}
            </span>
            <span style={{ minWidth: 0 }}>
              {quoted(p.code, p.refs) && <span className="mono" style={{ fontSize: 11.5, fontWeight: 500, background: 'var(--chip)', color: 'var(--ink-2)', borderRadius: 5, padding: '2px 6px' }}>{p.code}</span>}
              {p.maker && <span style={{ display: 'block', fontSize: 13, marginTop: 6 }}>{p.maker}</span>}
              {p.data && <span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3, lineHeight: 1.45 }}>{p.data}</span>}
            </span>
          </div>
          <PurchaseFacts p={p} b={b} select={select} checks={!review} />
          <MaterialLinks b={b} item={p} select={select} />
          <PostLinks nrs={p.posts} />
        </Card>
      }
      default: return null
    }
  })()
  return (
    <>
      {body ?? <Empty />}
      {shown && <SamePage shown={shown} sel={sel} />}
    </>
  )
}

/* ---------- kinds ---------- */

/** A flag tagged as Frågor och risker lists it: a question by its number there, a note for the offer as a risk
 * (reference design §19). An internal check is in neither list (listed false) and keeps its kind. */
function flagTag(b: ProjectBundle, f: Flag): { label: string; glyph: GlyphKind; listed: boolean } {
  const lists = anbudLists(b)
  const asked = lists.fragor.find((x) => x.sel === `f:${f.id}`)
  if (asked) return { label: `Fråga ${asked.n}`, glyph: 'half', listed: true }
  const risk = lists.forbehall.find((x) => x.sel === `f:${f.id}`)
  if (risk) return { label: risk.label, glyph: risk.glyph, listed: true }
  const [label, glyph] = FLAG_KIND[f.kind]
  return { label, glyph, listed: false }
}

type Chips = (refs: Ref[], small?: boolean) => ReactNode[]

/** The drawing a post's count is taken from, a chip like any page: a click shows it with the counted symbols marked. */
const countFrom = (p: Post | undefined): Ref[] => (p?.qFrom ? [{ d: p.qFrom.doc, p: 1, sym: { codes: p.qFrom.codes } }] : [])

function PostCard({ p, chips }: { p: Post; chips: Chips }) {
  const { id, calc, b, select, review, edits, correct, saved, doc } = useProject()
  const me = useMe((s) => s.me?.email)
  const colleague = byColleague(review, p.nr, me)
  const qtyRefs = [...countFrom(p), ...(p.qtyRefs ?? [])]
  const guide = useGuides(id)?.posts[p.nr]
  const pc = calc.posts[p.nr]
  const lvl = pc?.lvl ?? p.lvl
  // Every source shows in the chip row at the card's foot. Leveranskravet shows up to four text pages, or with none the
  // post's other pages; Antalet, for a stated count its text pages and for a counted one its lists and drawings
  // (reference design §19)
  const all = [...qtyRefs, ...p.refs]
  const counted = (r: Ref) => { const d = doc(r.d); return !!r.sym || !!r.rows || (!!d && (isList(d) || isDrawing(d))) }
  const said = distinctPlaces(p.refs.filter((r) => !counted(r)))
  const lev = (said.length ? said : distinctPlaces([...p.refs, ...qtyRefs])).slice(0, 4)
  const from = distinctPlaces(lvl === 'B' ? all.filter((r) => !counted(r)) : lvl === 'R' ? all.filter(counted) : []).slice(0, 4)
  const pct = p.unit === '%'
  const lost = uncountedPost(p)
  const unknown = !!pc && !lost && unknownQty(pc)
  const formula = postFormula(p, pc)
  const rel = b.flags.filter((f) => f.posts.includes(p.nr)).map((f) => ({ ...flagTag(b, f), color: 'var(--ink-2)', text: f.title, go: () => select(`f:${f.id}`) }))
  const asked = rel.filter((x) => x.listed), checks = rel.filter((x) => !x.listed)
  const qtySrc = p.formula ? `Räknas som ${p.formula.label}` : origin(lvl, pc?.q, undefined, colleague)?.label ?? LV[lvl].label
  // a changed quantity says what estim had (D61); an assumed one what estim counted with (reference design §19)
  const fx = p.formula?.label ?? (p.q != null ? `${fmtQ(p.q)} ${p.unit}` : null)
  const told = basisText(p, b.tables)
  const basis = pc?.qOverridden ? (pc.q != null && fx ? `${fmtQ(pc.q)} ${p.unit}. estim räknade ${fx}` : undefined)
    : p.estimate ? `estim har räknat med ${fmtQ(p.estimate.q)} ${p.unit}. ${p.estimate.basis}`
      : lvl === 'A' && fx ? `estim har räknat med ${fx}.${told ? ` ${told}` : ''}` : told
  // an assumed quantity nobody changed is taken as it stands by whoever may change it (reference design §19, Bekräfta):
  // a post with a Mängd field, and on a private reading a figure the server takes
  const rp = review?.posts.find((x) => x.nr === p.nr)
  const asIs = lvl === 'A' && !pc?.qOverridden && !pct && !p.pctOf && (edits === 'all' || (edits === 'quantity' && !!rp?.included && takes(rp, rp.q))) ? pc?.q ?? null : null
  const confirm = (q: number) => {
    const done = () => toast(`Post ${p.nr} är bekräftad av dig.`)
    correct(p.nr, q)
    // a refused save says so itself (review.ts); a colleague's confirmation that came first is not the person's
    if (review) void saved().then((r) => { if (r?.posts.find((x) => x.nr === p.nr)?.corrected && !byColleague(r, p.nr, me)) done() })
    else done()
  }
  // Tiden: time per unit and whether the series factor applies (reference design d.tSrc / d.tBasis)
  const goTab = useGoTab()
  const t = pc?.t ?? p.t
  const unitW = p.unit === 'lgh' ? 'lägenhet' : p.unit === 'st' ? 'styck' : p.unit
  const ser = serieOf(b, (nr) => calc.posts[nr]?.t ?? 0)
  const serOn = !!ser && ser.covers(p.nr, p.sec)
  const hasT = !pct && t > 0
  const tBasis = !serOn ? `Samma tid per ${unitW} oavsett antal.` : ser!.pct > 0 ? `Serieeffekt −${fmtQ(ser!.pct)} % eftersom många lika lägenheter görs samtidigt.` : `Ingen serieeffekt. Samma tid per ${unitW} som vid ett enstaka jobb.`
  return (
    <div className="card" style={{ padding: 16 }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <Kind glyph="ring-dark" label={`Post ${p.nr}`} />
        {!lost && <LevelChip lvl={lvl} q={pc?.q} colleague={colleague} />}
      </div>
      <h2 style={h2}>{p.name}</h2>
      {p.note && <p style={note}>{p.note}</p>}
      {(p.norm || p.add) && <div style={{ marginTop: 10 }}><NormChip norm={p.norm} add={p.add} /></div>}
      {!formula && (lvl === 'SM' || unknown) && <div style={{ marginTop: 12, fontSize: 13, color: 'var(--S-fg)' }}>{origin(lvl, pc?.q)?.label ?? 'Saknar mängd'}</div>}
      {(!lost || lev.length > 0 || p.outside) && <div style={{ marginTop: 14, borderTop: '1px solid var(--row)', paddingTop: 12, display: 'grid', gridTemplateColumns: '62px minmax(0,1fr)', gap: '12px 12px', alignItems: 'start', fontSize: 13 }}>
        {(!lost || lev.length > 0) && <>
          <span style={{ color: 'var(--ink-2)', lineHeight: '24px' }}>{sourceLabel()}</span>
          <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6, minWidth: 0 }}>
            {lev.length ? chips(lev, true) : <span style={{ lineHeight: '24px', color: 'var(--ink-2)' }}>{noSourceText(p)}</span>}
          </span>
        </>}
        {!lost && <><span style={{ color: 'var(--ink-2)', lineHeight: '24px' }}>Antalet</span>
        <span style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span style={{ display: 'flex', gap: 8, alignItems: 'flex-start', lineHeight: 1.45, paddingTop: 3 }}>
            <span style={{ paddingTop: 4 }}><StatusGlyph kind={lvl === 'B' ? 'check' : lvl === 'R' ? 'check-light' : lvl === 'SM' ? 'x' : lvl === 'I' || lvl === 'SC' ? 'ring-dark' : lvl === 'A' ? 'half' : 'ring'} /></span>
            <span style={{ minWidth: 0 }}>
              <span>{qtySrc}</span>
              {basis && <span style={{ display: 'block', color: 'var(--ink-2)', fontSize: 12.5, marginTop: 2 }}>{basis}</span>}
            </span>
          </span>
          {from.length > 0 && <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>{chips(from, true)}</span>}
          {asIs != null && (
            <span style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px 10px' }}>
              <button className="btnp" data-testid={`confirm-${p.nr}`} onClick={() => confirm(asIs)} style={{ height: 32, fontSize: 13 }}>{`Bekräfta ${fmtQ(asIs)} ${p.unit}`}</button>
              <span style={{ color: 'var(--ink-2)', fontSize: 12.5 }}>eller ändra mängden nedan</span>
            </span>
          )}
        </span></>}
        {guide && pc?.q != null && !pc.qOverridden && !unknown && <>
          <span style={{ color: 'var(--ink-2)', lineHeight: '24px' }}>Vägledande ritning</span>
          <Why refs={guide} chips={chips} />
        </>}
        <DrawingCountRows p={p} />
        {hasT && <>
          <span style={{ color: 'var(--ink-2)', lineHeight: '22px' }}>Tiden</span>
          <span data-testid="post-tiden" style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 2, lineHeight: 1.45, paddingTop: 2 }}>
            <span className="num">{fmtT(t)} h per {unitW} · {tSource()}</span>
            <span style={{ color: 'var(--ink-2)', fontSize: 12.5 }}>{tBasis}{!review && tabOpen('installningar', false) && <> <button className="b" onClick={() => goTab('installningar')} style={{ fontSize: 12.5, color: 'var(--ink)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3 }}>{serOn ? 'Ändra serieeffekt' : 'Inställningar'}</button></>}</span>
          </span>
        </>}
        {p.pctOf && <><span style={{ color: 'var(--ink-2)' }}>Räknas på</span><span style={{ lineHeight: 1.5 }}>{p.pctOf.label}</span></>}
        {p.outside && <><span style={{ color: 'var(--ink-2)' }}>Totalen</span><span style={{ lineHeight: 1.5 }}>{p.option ? `Option ${p.option} · ` : ''}utanför kalkylen</span></>}
      </div>}
      <Quantity p={p} />
      {!pct && p.lvl !== 'EXT' && !(t > 0) && (
        <div style={{ marginTop: 12, borderRadius: 12, boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.06)', overflow: 'hidden', fontSize: 13 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, padding: '10px 12px' }}><span style={{ fontWeight: 500 }}>Tid</span><span style={{ color: 'var(--ink-2)' }}>Ej beräknad</span></div>
          {/* the time per unit is the field above it, which only a run this browser keeps offers */}
          {edits === 'all' && <button className="b hov" onClick={() => document.querySelector<HTMLInputElement>(`[data-testid="time-${CSS.escape(p.nr)}"]`)?.focus()} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, width: '100%', padding: '10px 12px', borderTop: '1px solid rgba(0,0,0,.05)', fontSize: 13, textAlign: 'left' }}><span>Lägg till tidsuppskattning</span><span aria-hidden style={{ color: 'var(--arrow)' }}>→</span></button>}
        </div>
      )}
      {/* a key of its own: with Comment's, React adds another list at each render */}
      <PostKrav key={`krav-${p.nr}`} nr={p.nr} />
      {all.length ? <div data-testid="post-refs" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 14 }}>{chips(all)}</div> : !lost && <NoPage />}
      <Comment key={p.nr} p={p} />
      {asked.length > 0 && <Related items={asked} title="Frågor och risker som rör posten" />}
      {!review && checks.length > 0 && <Related items={checks} title="Noteringar" />}
    </div>
  )
}

/** The requirements the reading linked to the post, in the result's order, three until the estimator asks for all. A link
 * does not say that the quantity and the time cover the requirement, so nothing here marks one as covered (#139). */
function PostKrav({ nr }: { nr: string }) {
  const { b, openRef, target, doc } = useProject()
  const [all, setAll] = useState(false)
  const krav = b.krav.filter((k) => k.posts?.includes(nr))
  if (!krav.length) return null
  const shown = all ? krav : krav.slice(0, 3)
  const name = (r: Ref) => refLabel(r, (d) => doc(d)?.short ?? d, (d) => doc(d)?.pages.length ?? 0)
  return (
    <div data-testid="post-krav" style={{ marginTop: 16, borderTop: '1px solid var(--row)', paddingTop: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 13.5, fontWeight: 500 }}><span>Kopplade leveranskrav</span><span className="num" style={{ color: 'var(--ink-2)', fontWeight: 400 }}>{krav.length}</span></div>
      <div style={{ fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2, lineHeight: 1.45 }}>De hör till posten. Kontrollera att antalet och tiden täcker dem.</div>
      {shown.map((k) => {
        const on = k.refs.some((r) => sameRef(r, target))
        return (
          <div key={k.id} style={{ margin: '4px -8px 0', padding: '6px 8px', borderRadius: 8, background: on ? 'rgba(94,125,87,.08)' : undefined }}>
            <div id={`post-krav-${k.id}`} style={{ fontSize: 13, lineHeight: 1.45 }}>{k.text}</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0 10px', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>
              {distinctPlaces(k.refs).map((r, i) => <button key={i} className="b" onClick={() => openRef(r)} aria-pressed={on && samePlace(r, target)} aria-describedby={`post-krav-${k.id}`} style={{ textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3 }}>{name(r)}</button>)}
              {!k.refs.length && 'Ingen sida kopplad'}
            </div>
          </div>
        )
      })}
      {(all || shown.length < krav.length) && <button className="b num" aria-expanded={all} onClick={() => setAll(!all)} style={{ marginTop: 8, fontSize: 13, textDecoration: 'underline', textUnderlineOffset: 3 }}>{all ? 'Visa färre' : `Visa alla ${krav.length}`}</button>}
    </div>
  )
}

/** Why a count reads "ca": the pages whose lines say the drawing it was taken from is only a guide. The panel prints
 * no quote (D63). */
function Why({ refs, chips }: { refs: Ref[]; chips: Chips }) {
  return <span data-testid="guide-why" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, minWidth: 0 }}>{chips(refs, true)}</span>
}

/** For a line whose quantity quotes a drawing: each sheet with the labels code counts there and their sum, or why code
 * has no count (noCountWhy), and code's count beside the reading's. A sheet read from the picture is a scan or a sheet
 * whose text a CAD program drew as lines; the manifest's `ocr` does not tell them apart, so both read the same. */
function DrawingCountRows({ p }: { p: Post }) {
  const { id, b, m, openRef, doc } = useProject()
  const labels = useLabels(id)
  const overlaps = useOverlaps(id)
  const count = labels && overlaps && drawingCount(p, labels, b.docs, overlaps)
  if (!count) return null
  const short = (d: string) => doc(d)?.short ?? d
  const pages = (d: string) => doc(d)?.pages.length ?? 0
  const counted = count.sheets.filter((s) => s.labels.length)
  const code = count.code !== null ? `Koden räknar ${fmtNum(count.code)}`
    : counted.length ? `Koden räknar ${fmtNum(counted.reduce((n, s) => n + sheetSum(s), 0))} på ${counted.length} av ${count.sheets.length} blad`
      : 'Koden kunde inte räkna'
  return <>
    <span style={{ color: 'var(--ink-2)', lineHeight: '26px' }}>Ritningen</span>
    <span data-testid="drawing-count" style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
      {count.sheets.map((s) => (
        <span key={`${s.d}|${s.p}`} data-testid="drawing-sheet" style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', lineHeight: 1.45 }}>
          <button className="b" onClick={() => openRef({ d: s.d, p: s.p })} style={chipS(false, true)}>{refLabel({ d: s.d, p: s.p }, short, pages)}</button>
          {s.labels.length
            ? <>
              <span className="num">{s.labels.map((l) => `${l.label} ${fmtNum(l.at.length)}`).join(' + ')} = <span data-testid="sheet-sum">{fmtNum(sheetSum(s))}</span></span>
              {s.shared && <span data-testid="sheet-shared" style={{ color: 'var(--ink-2)' }}>{fmtNum(s.shared.n)} till står också på {refLabel({ d: s.shared.d, p: s.shared.p }, short, pages)} och räknas där</span>}
            </>
            : <span style={{ color: 'var(--ink-2)' }}>Koden kunde inte räkna, {noCountWhy(s, !!m.docs[s.d]?.ocr?.includes(s.p))}</span>}
        </span>
      ))}
      <span data-testid="drawing-total" className="num" style={{ color: count.code !== null && count.code !== p.q ? 'var(--S-fg)' : undefined }}>
        {code} · läsningen {p.q === null ? 'ingen mängd' : fmtNum(p.q)}
      </span>
    </span>
  </>
}

function SectionCard({ k, shown, refs, onPulse }: { k: string; shown: Ref | null; refs: { ref: Ref; n: number }[]; onPulse: (on: boolean) => void }) {
  const { b, calc, openRef, doc } = useProject()
  const s = b.sections.find((x) => x.k === k)
  const sc = calc.sections.find((x) => x.k === k)
  if (!s || !sc) return null
  const ps = b.posts.filter((p) => p.sec === k)
  const lost = ps.every(uncountedPost)
  const counts = { BR: 0, A: 0, S: 0 }
  for (const p of ps) { const l = calc.posts[p.nr]?.lvl; if (l === 'B' || l === 'R' || l === 'I' || l === 'SC') counts.BR++; else if (l === 'SM') counts.S++; else if (!uncountedPost(p)) counts.A++ }
  const segs: [number, string][] = [[sc.seg.B, 'var(--seg-B)'], [sc.seg.R + sc.seg.I, 'var(--seg-R)'], [sc.seg.A, '#D6BFA0'], [sc.seg.S, 'var(--seg-S)']]
  return (
    <>
      <div className="card" style={{ padding: 16 }}>
        <Kind glyph={lost ? 'ring' : 'check'} label={`Avsnitt ${s.k}`} />
        <h2 style={h2}>{s.name}</h2>
        {s.scope && <p style={note}>{s.scope}</p>}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0,1fr))', gap: 8, marginTop: 12 }}>
          <Stat label="Poster" val={fmtNum(sc.posts.length)} />
          <Stat label="Timmar" val={sectionUnknown(ps, calc) ? '–' : `${fmtH(sc.h)} h`} />
        </div>
        <div style={{ display: 'flex', height: 6, borderRadius: 999, overflow: 'hidden', gap: 1, marginTop: 10, background: 'var(--row)' }}>
          {segs.filter(([v]) => v > 0).map(([v, col], i) => <span key={i} style={{ flex: `${v} 1 0`, background: col }} />)}
        </div>
        {!lost && <div className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)', marginTop: 6 }}>{counts.BR} bekräftade eller räknade, {counts.A} antagna{counts.S ? `, ${counts.S} saknas` : ''}.</div>}
      </div>
      {refs.length > 0 && (
        <div className="card" style={{ marginTop: 12, overflow: 'hidden' }}>
          <div style={{ padding: '11px 14px', borderBottom: '1px solid var(--row)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontSize: 13.5, fontWeight: 500 }}>Referenser i underlaget</span>
            <span className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{plural(refs.length, 'sida', 'sidor')}</span>
          </div>
          {refs.map(({ ref, n }, i) => {
            const d = doc(ref.d)
            const on = !!shown && shown.d === ref.d && shown.p === ref.p
            return (
              <button key={i} className="b hov" onClick={() => openRef(ref)} onMouseEnter={() => on && onPulse(true)} onMouseLeave={() => onPulse(false)} aria-current={on}
                style={{ display: 'block', width: '100%', padding: '10px 14px', borderBottom: '1px solid var(--row)', background: on ? 'rgba(94,125,87,.08)' : undefined, boxShadow: on ? 'inset 3px 0 0 #5E8A70' : undefined }}>
                <span style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                    <span className="ell" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{d?.name ?? ref.d}</span>
                    <span className="mono" style={{ fontSize: 11.5, fontWeight: 500, borderRadius: 5, padding: '1px 6px', flex: 'none', background: on ? '#5E8A70' : 'var(--chip)', color: on ? '#fff' : 'var(--ink-2)' }}>{pageTag(d, ref.p)}</span>
                  </span>
                  <span className="num" style={{ fontSize: 12, color: 'var(--ink-2)', flex: 'none' }}>{plural(n, 'post', 'poster')}</span>
                </span>
                {d?.pages[ref.p - 1]?.summary && <span style={{ display: 'block', fontSize: 13, marginTop: 4, lineHeight: 1.45 }}>{d.pages[ref.p - 1].summary}</span>}
              </button>
            )
          })}
        </div>
      )}
    </>
  )
}

function CheckCard({ id, chips }: { id: string; chips: Chips }) {
  const { b, st } = useProject()
  const ck = b.checklist.find((x) => x.id === id)!
  const state = st.checklist[id] ?? ck.state
  return <Card kind="Poster utan ritning" glyph={state === 'med' ? 'check' : state === 'saknas' ? 'x' : 'ring'} title={ck.label} text={ck.note} chips={chips(ck.refs ?? [])}>
    <Facts rows={[['Status', CHECK_ST[state]]]} />
    <PostLinks nrs={ck.posts ?? []} />
  </Card>
}

function SymCard({ doc, code }: { doc: string; code: string }) {
  const { b, sym, symCounts, st, id } = useProject()
  const patch = useStore((s) => s.patch)
  const sf = sym[doc]
  const l = sf?.legend.find((x) => x.code === code)
  const n = symCounts[doc]?.[code] ?? 0
  const li = sf ? sf.legend.findIndex((x) => x.code === code) : -1
  const sp = sf ? sf.boxes.filter((bx) => bx[4] === li && bx[5] === 1).length : 0
  const acc = st.accepted[`${doc}:${code}`]
  const posts = b.posts.filter((p) => p.qFrom?.doc === doc && p.qFrom.codes.includes(code)).map((p) => p.nr)
  const d = b.docs.find((x) => x.id === doc)
  return <Card kind="Beteckning på ritningen" glyph={sp ? 'ring' : 'check-light'} title={`${code}${l?.label ? ` · ${l.label}` : ''}`} text={d?.sheet ? `${d.sheet.code} · ${d.sheet.title}` : d?.name}>
    <Facts rows={[['Antal', <span key="antal" className="num">{fmtNum(n)} st</span>], ['Status', sp === n && sp > 0 ? (acc ? 'Godkänt av dig' : LV.SP.label) : sp ? `Räknad · ${sp} förslag` : 'Räknad ur ritningens text']]} />
    {sp > 0 && (acc
      ? <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, fontSize: 13, color: 'var(--ink-2)' }}><Check size={14} strokeWidth={1.6} color="#5E8A70" />Godkänt av dig {fmtDate(acc.slice(0, 10), false)}<button className="b" onClick={() => patch(id, (s) => { delete s.accepted[`${doc}:${code}`] })} style={{ marginLeft: 'auto', fontWeight: 500, fontSize: 13 }}>Ångra</button></div>
      : <button className="btnp" onClick={() => patch(id, (s) => { s.accepted[`${doc}:${code}`] = new Date().toISOString() })} style={{ height: 34, fontSize: 13, marginTop: 12 }}>Godkänn antalet</button>)}
    <PostLinks nrs={posts} />
  </Card>
}

/** Nothing chosen, also while a page opened from Underlag shows below: its boxes choose a post. */
function Empty() {
  return (
    <div className="card" style={{ padding: 16, display: 'flex', gap: 12, alignItems: 'flex-start' }}>
      <span style={{ width: 32, height: 32, borderRadius: 9, background: 'var(--chip)', display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><FileText size={16} strokeWidth={1.6} /></span>
      <span style={{ display: 'block', fontSize: 14, fontWeight: 500, lineHeight: '32px' }}>Välj en post, fråga eller rad</span>
    </div>
  )
}

/** The other posts, questions and risks on the shown page (reference design §19). */
function SamePage({ shown, sel }: { shown: Ref; sel: string }) {
  const { b, select } = useProject()
  const items = thingsOn(b, shown.d, shown.p).filter((x) => x.key !== sel)
  if (!items.length) return null
  return (
    <div className="card" style={{ marginTop: 12, overflow: 'hidden' }}>
      <div style={{ padding: '10px 14px', borderBottom: '1px solid var(--row)', fontSize: 13, fontWeight: 500 }}>Mer från samma sida</div>
      {items.map((it) => (
        <button key={it.key} className="b hov" onClick={() => select(it.key, it.refs[0])} style={{ display: 'flex', gap: 10, alignItems: 'center', width: '100%', padding: '9px 14px', borderBottom: '1px solid var(--row)', fontSize: 13 }}>
          <span className="mono" style={{ fontSize: 11.5, fontWeight: 500, color: 'var(--ink-2)', background: 'var(--chip)', borderRadius: 6, padding: '2px 6px', flex: 'none', minWidth: 30, textAlign: 'center' }}>{it.tag}</span>
          <span className="ell" style={{ flex: 1 }}>{it.kind === 'post' ? `${it.tag} ${it.name}` : it.name}</span>
        </button>
      ))}
    </div>
  )
}

/* ---------- pieces ---------- */

function Card({ kind, glyph, title, text, lvl, chips, children }: { kind: string; glyph: GlyphKind; title: string; text?: string; lvl?: import('../../types/bundle').Lvl; chips?: ReactNode[]; children?: ReactNode }) {
  return (
    <div className="card" style={{ padding: 16 }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <Kind glyph={glyph} label={kind} />
        {lvl && <LevelChip lvl={lvl} />}
      </div>
      <h2 style={h2}>{title}</h2>
      {text && <p style={note}>{text}</p>}
      {children}
      {chips && (chips.length > 0
        ? <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 14 }}>{chips}</div>
        : <NoPage />)}
    </div>
  )
}

/** An item with no page in the tender (reference design §19, "No refs"). */
function NoPage() {
  return <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 14, fontSize: 13 }}><StatusGlyph kind="x" />Ingen sida i underlaget är kopplad hit.</div>
}

function Kind({ glyph, label }: { glyph: GlyphKind; label: string }) {
  return <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13, color: 'var(--ink-2)' }}><StatusGlyph kind={glyph} />{label}</span>
}

function Facts({ rows, wide }: { rows: [string, ReactNode][]; wide?: boolean }) {
  const rs = rows.filter(([, v]) => v !== undefined && v !== null && v !== '')
  if (!rs.length) return null
  return (
    <div style={{ marginTop: 12, borderTop: '1px solid var(--row)', paddingTop: 10, display: 'grid', gridTemplateColumns: `${wide ? 120 : 84}px minmax(0,1fr)`, gap: '7px 12px', fontSize: 13, lineHeight: 1.45 }}>
      {rs.map(([k, v], i) => <FactRow key={i} k={k} v={v} />)}
    </div>
  )
}
const FactRow = ({ k, v }: { k: string; v: ReactNode }) => <><span style={{ color: 'var(--ink-2)' }}>{k}</span><span style={{ minWidth: 0 }}>{v}</span></>

function PostLinks({ nrs }: { nrs: string[] }) {
  const { b, calc, select } = useProject()
  const ps = nrs.map((nr) => b.posts.find((p) => p.nr === nr)).filter(Boolean) as Post[]
  if (!ps.length) return null
  return (
    <div style={{ marginTop: 12, borderTop: '1px solid var(--row)', paddingTop: 8 }}>
      <div style={{ fontSize: 12.5, color: 'var(--ink-2)', padding: '2px 0 4px' }}>{ps.length === 1 ? 'Post i kalkylen' : 'Poster i kalkylen'}</div>
      {ps.map((p) => {
        const pc = calc.posts[p.nr]
        return (
          <button key={p.nr} className="b hov" onClick={() => select(`p:${p.nr}`)} style={{ display: 'flex', alignItems: 'center', gap: 10, width: 'calc(100% + 16px)', margin: '0 -8px', padding: '7px 8px', borderRadius: 8 }}>
            <span className="mono" style={{ fontSize: 11.5, color: 'var(--ink-2)', background: 'var(--chip)', borderRadius: 6, padding: '2px 6px', flex: 'none' }}>{p.nr}</span>
            <span className="ell" style={{ flex: 1, fontSize: 13 }}>{p.name}</span>
            <span className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)', flex: 'none' }}>{pc ? (pc.inTotal ? `${fmtH1(pc.h)} h` : 'utanför') : ''}</span>
          </button>
        )
      })}
    </div>
  )
}

function Related({ items, title }: { items: { label: string; color: string; text: string; go: () => void }[]; title?: string }) {
  return (
    <div style={{ marginTop: 12, borderTop: '1px solid var(--row)', paddingTop: 8 }}>
      {title && <div style={{ fontSize: 12.5, color: 'var(--ink-2)', padding: '2px 0 4px' }}>{title}</div>}
      {items.map((x, i) => (
        <button key={i} className="b hov" onClick={x.go} style={{ display: 'block', width: 'calc(100% + 16px)', margin: '0 -8px', padding: '7px 8px', borderRadius: 8 }}>
          <span style={{ fontSize: 11.5, fontWeight: 500, letterSpacing: '.02em', textTransform: 'uppercase', color: x.color }}>{x.label}</span>
          <span style={{ display: 'block', fontSize: 13, marginTop: 2, lineHeight: 1.45 }}>{x.text}</span>
        </button>
      ))}
    </div>
  )
}

/** A source by its page, "E-BSK s. 4", with the page's summary in the tooltip. */
function RefChip({ on, label, title, onClick, onPulse, small }: { on: boolean; label: string; title: string; onClick: () => void; onPulse: (on: boolean) => void; small?: boolean }) {
  return (
    <button className="b" onClick={onClick} aria-pressed={on} title={title} onMouseEnter={() => on && onPulse(true)} onMouseLeave={() => onPulse(false)} style={chipS(on, small)}>
      {!small && <FileText size={12} strokeWidth={1.6} />}{label}
    </button>
  )
}
const chipS = (on: boolean, small?: boolean): CSSProperties => small
  ? { display: 'inline-flex', alignItems: 'center', height: 26, padding: '0 10px', borderRadius: 999, fontSize: 12.5, background: on ? 'var(--ink)' : 'var(--chip)', color: on ? '#fff' : 'var(--ink)', whiteSpace: 'nowrap' }
  : { display: 'inline-flex', alignItems: 'center', gap: 6, borderRadius: 8, padding: '0 10px', height: 30, fontSize: 12.5, fontWeight: 500, background: on ? 'var(--ink)' : 'var(--chip)', color: on ? '#fff' : 'var(--ink)', whiteSpace: 'nowrap' }

const Stat = ({ label, val }: { label: string; val: string }) => (
  <div style={{ background: 'var(--soft)', borderRadius: 10, padding: '8px 11px' }}><div style={{ fontSize: 12, color: 'var(--ink-2)' }}>{label}</div><div className="num" style={{ fontSize: 14.5, fontWeight: 500, marginTop: 2 }}>{val}</div></div>
)

/** "6 st × 1,5 h = 9 h", or for a % post "10 % × 90 h = 9 h"; null when the quantity is unknown. */
export function postFormula(p: Post, pc: PostCalc | undefined): string | null {
  if (!pc || pc.q == null || unknownQty(pc)) return null
  return p.unit === '%' ? `${fmtT(pc.t * 100)} % × ${fmtH1(pc.q)} h = ${fmtH1(pc.hRaw)} h` : `${fmtNum(pc.q, Number.isInteger(pc.q) ? 0 : 1)} ${p.unit} × ${fmtT(pc.t)} h = ${fmtH1(pc.hRaw)} h`
}

export function pageTag(d: Doc | undefined, p: number) {
  if (!d) return `s. ${p}`
  if (d.view === 'table') return 'Lista'
  if (d.pages.length > 1) return `s. ${p}`
  return d.view === 'deepzoom' || d.type.toLowerCase().includes('ritning') ? 'Ritning' : 's. 1'
}

/** Pages referenced by a section's posts, with how many posts point at each. */
export function sectionRefs(b: ProjectBundle, k: string): { ref: Ref; n: number }[] {
  const m = new Map<string, { ref: Ref; posts: Set<string> }>()
  for (const p of b.posts) {
    if (p.sec !== k) continue
    for (const r of [...(p.qtyRefs ?? []), ...p.refs]) {
      const key = `${r.d}|${r.p}`
      const e = m.get(key) ?? { ref: r, posts: new Set<string>() }
      e.posts.add(p.nr); m.set(key, e)
    }
  }
  return [...m.values()].map((e) => ({ ref: e.ref, n: e.posts.size }))
}

const h2: CSSProperties = { margin: '10px 0 0', fontSize: 16, fontWeight: 500, lineHeight: 1.4, letterSpacing: '-0.01em' }
const note: CSSProperties = { margin: '6px 0 0', fontSize: 13, color: 'var(--ink-2)', lineHeight: 1.55 }
