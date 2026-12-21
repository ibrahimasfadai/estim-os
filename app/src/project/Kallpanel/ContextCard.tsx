/** The top of the Källpanel: what is selected, its key facts, its sources and what it relates to. */
import { FIELD_FILL, FLAG_KIND, INFO_LABEL, type KravKey, SET_ASIDE, byColleague, calculationHint, fieldFill, kindLabel, kravKey, machineRead, noSourceText, origin, reviewReason, sourceLabel, tSource, unknownQty } from '../../lib/truth'
import { tabOpen } from '../../app/nav'
import { useState, type CSSProperties, type ReactNode } from 'react'
import { Check, FileText, Package } from 'lucide-react'
import type { Doc, Post, ProjectBundle, Ref } from '../../types/bundle'
import type { PostCalc } from '../../types/calc'
import { anbudField, refsOf, useProject } from '../context'
import { useStore } from '../../state/store'
import { fmtDate, fmtH, fmtNum, fmtT, plural } from '../../lib/format'
import { fmtH1, fmtQ, serieOf, useGoTab } from '../tabs/parts/ov-shared'
import { chipNames, distinct, quoted, refKey, refLabel, sameRef } from '../../lib/refs'
import { LevelChip } from '../../ui/LevelChip'
import { useMe } from '../../app/me'
import { NormChip } from '../../ui/NormChip'
import { StatusGlyph } from '../../ui/StatusGlyph'
import type { GlyphKind } from '../../ui/level'
import { SafeImg } from '../../viewers/SafeImg'
import { useGuides, useLabels, useOverlaps } from '../../viewers/data'
import { COUNTS, drawingCount, noCountWhy, sheetSum } from '../../lib/marks'
import { itemsOn } from '../../viewers/pageIndex'
import { PSTATE, elWordsOn, isElDoc, pageState, toReview } from '../../viewers/status'
import { Calculation, postEvidence } from './Calculation'
import { MaterialLinks, PurchaseFacts } from './MaterialLinks'
import { TableContext } from './TableContext'

export const KRAV_ST: Record<KravKey, string> = { kalkyl: 'Kopplad till kalkylen', utan: 'Utan post', fraga: 'Fråga till beställaren', info: INFO_LABEL, ej: 'Annan entreprenad' }
const CHECK_ST: Record<string, string> = { med: 'Med i kalkylen', saknas: 'Saknas i kalkylen', ingarej: 'Ingår ej enligt underlaget', utanfor: 'Utanför timmar' }
const Q_SRC: Record<string, string> = { B: 'Står i underlaget', R: 'Räknat ur ritning eller lista', A: 'Inte i underlaget', SM: 'Saknar mängd', SP: 'Förslag', EXT: 'Utanför timmar', I: 'Satt av dig', SC: 'Mängd satt av dig' }

export interface CardProps { sel: string | null; shown: Ref | null; onPulse: (on: boolean) => void; sectionRefs: { ref: Ref; n: number }[] }

export function ContextCard({ sel, shown, onPulse, sectionRefs }: CardProps) {
  const { id, b, openRef, select, doc: docOf } = useProject()
  const guides = useGuides(id)
  const short = (d: string) => docOf(d)?.short ?? d
  const pages = (d: string) => docOf(d)?.pages.length ?? 0
  const names = chipNames(refsOf(b, sel), (r) => refLabel(r, short, pages))
  const name = (r: Ref) => names.get(refKey(r)) ?? refLabel(r, short, pages)
  const chips: Chips = (refs, small = false) => distinct(refs).map((r, i) => <RefChip key={i} r={r} on={sameRef(r, shown)} label={name(r)} onClick={() => openRef(r)} onPulse={onPulse} small={small} />)

  if (!sel) {
    if (shown) return <DocCard shown={shown} />
    return (
      <div className="card" style={{ padding: 16, display: 'flex', gap: 12, alignItems: 'flex-start' }}>
        <span style={{ width: 32, height: 32, borderRadius: 9, background: 'var(--chip)', display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><FileText size={16} strokeWidth={1.6} /></span>
        <span style={{ display: 'block', fontSize: 14.5, fontWeight: 500, lineHeight: '32px' }}>Välj en post eller rad</span>
      </div>
    )
  }
  const [kind, a, c] = sel.split(':')
  const body = (() => {
    switch (kind) {
      case 'p': { const p = b.posts.find((x) => x.nr === a); return p ? <PostCard p={p} chips={chips} /> : null }
      case 's': return <SectionCard k={a} shown={shown} refs={sectionRefs} onPulse={onPulse} />
      case 'f': {
        const f = b.flags.find((x) => x.id === a); if (!f) return null
        const [label, glyph] = FLAG_KIND[f.kind] ?? ['Notering', 'ring']
        return <Card kind={label} glyph={glyph} title={f.title} text={f.desc} chips={f.kind === 'motstrid' ? [] : chips(f.refs)}>
          {f.kind === 'motstrid' && f.refs.length > 0 && <Sides refs={distinct(f.refs)} shown={shown} name={name} onPulse={onPulse} />}
          <PostLinks nrs={f.posts} />
        </Card>
      }
      case 'k': {
        const k = b.krav.find((x) => x.id === a); if (!k) return null
        const kk = kravKey(k)
        const reason = reviewReason(b.qualityReview, k)
        return <Card kind={`Leveranskrav · ${kindLabel(k)}`} glyph={reason ? 'half' : kk === 'kalkyl' ? 'check' : kk === 'utan' || kk === 'fraga' ? 'half' : 'ring'} title={k.text} text={reason ?? undefined} chips={chips(k.refs)}>
          <Facts rows={k.why ? [['Status', SET_ASIDE], ['Varför', k.why]] : [['Status', KRAV_ST[kk]]]} />
          {b.qualityReview && <TableContext rows={[k]} open={openRef} short={short} />}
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
        return <Card kind={t.title} glyph="ring" title={String(r.cells[first.k] ?? r.id)} lvl={r.lvl} text={r.quantityReason} chips={chips(r.refs ?? [])}>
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
          <Facts rows={[['Svarscell', f.cell], ['Fylls i', who ? FIELD_FILL[who] : undefined], ['Värde', f.kind === 'readonly' ? f.value : undefined]]} />
        </Card>
      }
      case 'prod': {
        const p = b.products.find((x) => x.id === a); if (!p) return null
        return <Card kind="Produkt" glyph="ring" title={p.name} lvl={p.lvl} text={p.quantityReason} chips={chips(p.refs)}>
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
          <PurchaseFacts p={p} b={b} select={select} />
          <MaterialLinks b={b} item={p} select={select} />
          <PostLinks nrs={p.posts} />
        </Card>
      }
      default: return null
    }
  })()
  return (
    <>
      {body ?? <DocCard shown={shown} />}
      {shown && <SamePage shown={shown} sel={sel} />}
    </>
  )
}

/* ---------- kinds ---------- */

type Chips = (refs: Ref[], small?: boolean) => ReactNode[]

function PostCard({ p, chips }: { p: Post; chips: Chips }) {
  const { id, calc, b, select, openRef, doc, review } = useProject()
  const colleague = byColleague(review, p.nr, useMe((s) => s.me?.email))
  const { check, refs, qtyRefs } = postEvidence(p, b)
  const guide = useGuides(id)?.posts[p.nr]
  const pc = calc.posts[p.nr]
  const lvl = pc?.lvl ?? p.lvl
  const pct = p.unit === '%'
  const unknown = !!pc && unknownQty(pc)
  const formula = postFormula(p, pc)
  const rel = [
    ...b.flags.filter((f) => f.posts.includes(p.nr)).map((f) => ({ kind: FLAG_KIND[f.kind]?.[0] ?? 'Notering', color: 'var(--ink-2)', text: f.title, go: () => select(`f:${f.id}`) })),
  ]
  const qtySrc = p.qFrom ? `Räknat ur ritningen · ${p.qFrom.codes.join(', ')}` : p.formula ? `Räknas som ${p.formula.label}` : origin(lvl, pc?.q, undefined, colleague)?.label ?? Q_SRC[lvl] ?? ''
  const basis = p.estimate ? `${p.estimate.basis} (${fmtNum(p.estimate.lo)}–${fmtNum(p.estimate.hi)} ${p.unit})` : p.basis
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
        <LevelChip lvl={lvl} q={pc?.q} title={calculationHint(lvl, b.qualityReview, p.nr)} colleague={colleague} />
      </div>
      <h2 style={h2}>{p.name}</h2>
      {p.quantityReason && p.quantityReason !== check?.reason && <p style={note}>{p.quantityReason}</p>}
      {p.note && <p style={note}>{p.note}</p>}
      {(p.norm || p.add) && <div style={{ marginTop: 10 }}><NormChip norm={p.norm} add={p.add} /></div>}
      {formula && (
        <div className="num" style={{ marginTop: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 10, padding: '10px 12px', borderRadius: 12, boxShadow: 'inset 0 0 0 1px var(--head)', fontSize: 13.5 }}>
          <span style={{ color: 'var(--ink-2)' }}>{pc?.inTotal ? 'Tid' : 'Utanför totalen'}</span>
          <span style={{ fontWeight: 500 }}>{formula}</span>
        </div>
      )}
      {!formula && (lvl === 'SM' || unknown) && <div style={{ marginTop: 12, fontSize: 13, color: 'var(--S-fg)' }}>{origin(lvl, pc?.q)?.label ?? 'Saknar mängd'}</div>}
      <Calculation check={check} current={pc} select={select} short={(d) => doc(d)?.short ?? d} />
      {!pct && !(t > 0) && (
        <div style={{ marginTop: 12, borderRadius: 12, boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.06)', overflow: 'hidden', fontSize: 13 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, padding: '10px 12px' }}><span style={{ fontWeight: 500 }}>Tid</span><span style={{ color: 'var(--ink-2)' }}>Ej beräknad</span></div>
          <button className="b hov" onClick={() => goTab('moment', 'p:' + p.nr)} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, width: '100%', padding: '10px 12px', borderTop: '1px solid rgba(0,0,0,.05)', fontSize: 13, textAlign: 'left' }}><span>Lägg till tidsuppskattning</span><span aria-hidden style={{ color: 'var(--arrow)' }}>→</span></button>
        </div>
      )}
      <div style={{ marginTop: 14, borderTop: '1px solid var(--row)', paddingTop: 12, display: 'grid', gridTemplateColumns: '62px minmax(0,1fr)', gap: '12px 12px', alignItems: 'start', fontSize: 13 }}>
        {(!check || refs.length > 0) && <>
          <span style={{ color: 'var(--ink-2)', lineHeight: '24px' }}>{sourceLabel()}</span>
          <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6, minWidth: 0 }}>
            {refs.length ? chips(refs, true) : <span style={{ lineHeight: '24px', color: 'var(--ink-2)' }}>{noSourceText(p) ?? 'Ingen sida kopplad'}</span>}
          </span>
        </>}
        <span style={{ color: 'var(--ink-2)', lineHeight: '24px' }}>Antalet</span>
        <span style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span style={{ display: 'flex', gap: 8, alignItems: 'flex-start', lineHeight: 1.45, paddingTop: 3 }}>
            <span style={{ paddingTop: 4 }}><StatusGlyph kind={lvl === 'B' ? 'check' : lvl === 'R' ? 'check-light' : lvl === 'SM' ? 'x' : lvl === 'I' || lvl === 'SC' ? 'ring-dark' : lvl === 'A' ? 'half' : 'ring'} /></span>
            <span style={{ minWidth: 0 }}>
              <span>{qtySrc}</span>
              {basis && <span style={{ display: 'block', color: 'var(--ink-2)', fontSize: 12.5, marginTop: 2 }}>{basis}</span>}
            </span>
          </span>
          {(qtyRefs.length || p.qFrom) ? (
            <span style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {p.qFrom && !p.qtyRefs?.some((r) => r.sym) && (
                <button className="b" onClick={() => openRef({ d: p.qFrom!.doc, p: 1, sym: { codes: p.qFrom!.codes } })} style={{ ...chipS(false, true) }}>Visa på ritningen</button>
              )}
              {chips(qtyRefs, true)}
            </span>
          ) : null}
        </span>
        {guide && pc?.q != null && !pc.qOverridden && !unknown && <>
          <span style={{ color: 'var(--ink-2)', lineHeight: '24px' }}>Vägledande ritning</span>
          <Why refs={guide} chips={chips} />
        </>}
        <DrawingCountRows p={p} />
        {hasT && <>
          <span style={{ color: 'var(--ink-2)', lineHeight: '22px' }}>Tiden</span>
          <span data-testid="post-tiden" style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 2, lineHeight: 1.45, paddingTop: 2 }}>
            <span className="num">{fmtT(t)} h per {unitW} · {tSource()}</span>
            <span style={{ color: 'var(--ink-2)', fontSize: 12.5 }}>{tBasis}{tabOpen('installningar', !!review) && <> <button className="b" onClick={() => goTab('installningar')} style={{ fontSize: 12.5, color: 'var(--ink)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3 }}>{serOn ? 'Ändra serieeffekt' : 'Inställningar'}</button></>}</span>
          </span>
        </>}
        {p.ingar && <><span style={{ color: 'var(--ink-2)' }}>Ingår</span><span style={{ lineHeight: 1.5 }}>{p.ingar}</span></>}
        {p.outside && <><span style={{ color: 'var(--ink-2)' }}>Totalen</span><span style={{ lineHeight: 1.5 }}>{p.option ? `Option ${p.option} · ` : ''}utanför totalen</span></>}
      </div>
      {b.qualityReview && <TableContext rows={b.krav.filter((k) => k.posts?.includes(p.nr))} open={openRef} short={(d) => doc(d)?.short ?? d} />}
      {rel.length > 0 && <Related items={rel} title="Noteringar" />}
    </div>
  )
}

/** Why a count reads "ca": each line of the tender that says the drawing it was taken from is only a guide, as it is
 * printed, with its source. */
function Why({ refs, chips }: { refs: Ref[]; chips: Chips }) {
  return (
    <span data-testid="guide-why" style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
      {distinct(refs).map((r, i) => (
        <span key={i} style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', lineHeight: 1.45 }}>
          <span>”{r.q}”</span>{chips([r], true)}
        </span>
      ))}
    </span>
  )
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
  const counts = { BR: 0, A: 0, S: 0 }
  for (const nr of sc.posts) { const l = calc.posts[nr]?.lvl; if (l === 'B' || l === 'R' || l === 'I' || l === 'SC') counts.BR++; else if (l === 'SM') counts.S++; else counts.A++ }
  const segs: [number, string][] = [[sc.seg.B, 'var(--seg-B)'], [sc.seg.R + sc.seg.I, 'var(--seg-R)'], [sc.seg.A, '#D6BFA0'], [sc.seg.S, 'var(--seg-S)']]
  return (
    <>
      <div className="card" style={{ padding: 16 }}>
        <Kind glyph="check" label={`Moment ${s.k}`} />
        <h2 style={h2}>{s.name}</h2>
        {s.scope && <p style={note}>{s.scope}</p>}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0,1fr))', gap: 8, marginTop: 12 }}>
          <Stat label="Poster" val={fmtNum(sc.posts.length)} />
          <Stat label="Timmar" val={`${fmtH(sc.h)} h`} />
          <Stat label="Andel av totalen" val={calc.total ? `${fmtNum(Math.round((sc.h / calc.total) * 100))} %` : '–'} />
        </div>
        <div style={{ display: 'flex', height: 6, borderRadius: 999, overflow: 'hidden', gap: 1, marginTop: 10, background: 'var(--row)' }}>
          {segs.filter(([v]) => v > 0).map(([v, col], i) => <span key={i} style={{ flex: `${v} 1 0`, background: col }} />)}
        </div>
        <div className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)', marginTop: 6 }}>{counts.BR} bekräftade eller räknade · {counts.A} antagna{counts.S ? ` · ${counts.S} saknar mängd` : ''}</div>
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
    <Facts rows={[['Antal', <span key="antal" className="num">{fmtNum(n)} st</span>], ['Status', sp === n && sp > 0 ? (acc ? 'Godkänt av dig' : 'Förslag · granska innan du använder antalet') : sp ? `Räknad · ${sp} förslag` : 'Räknad ur ritningens text']]} />
    {sp > 0 && (acc
      ? <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, fontSize: 13, color: 'var(--ink-2)' }}><Check size={14} strokeWidth={1.6} color="#5E8A70" />Godkänt av dig {fmtDate(acc.slice(0, 10), false)}<button className="b" onClick={() => patch(id, (s) => { delete s.accepted[`${doc}:${code}`] })} style={{ marginLeft: 'auto', fontWeight: 500, fontSize: 13 }}>Ångra</button></div>
      : <button className="btnp" onClick={() => patch(id, (s) => { s.accepted[`${doc}:${code}`] = new Date().toISOString() })} style={{ height: 34, fontSize: 13, marginTop: 12 }}>Godkänn antalet</button>)}
    <PostLinks nrs={posts} />
  </Card>
}

/** Nothing selected but a page is open (from Underlag or search). */
function DocCard({ shown }: { shown: Ref | null }) {
  const { b, doc } = useProject()
  const d = shown ? doc(shown.d) : undefined
  if (!shown || !d) return null
  const pg = d.pages[shown.p - 1]
  const st0 = pageState(b, d, shown.p)
  const ps = PSTATE[st0]
  const elW = toReview(b, d, shown.p, st0) && !isElDoc(d) ? elWordsOn(b, d, shown.p) : []
  return (
    <div className="card" style={{ padding: 16 }}>
      <Kind glyph="ring" label={`${d.type}${d.pages.length > 1 ? ` · sida ${shown.p} av ${d.pages.length}` : ''}`} />
      <h2 style={h2}>{d.name}</h2>
      <p style={note}>{d.file}</p>
      {pg?.summary && <p style={{ margin: '10px 0 0', fontSize: 13.5, lineHeight: 1.5 }}>{pg.summary}</p>}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10, fontSize: 12.5, color: 'var(--ink-2)' }}>
        <span style={{ width: 9, height: 9, borderRadius: 3, background: ps.bar, boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.06)' }} />{ps.label}
      </div>
      {elW.length > 0 && <div data-testid="page-el-ord" style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 6, fontSize: 12.5, color: 'var(--ink)' }}><StatusGlyph kind="half" />El-ord: {elW.join(', ')}</div>}
    </div>
  )
}

/** Other items on the shown page. */
function SamePage({ shown, sel }: { shown: Ref; sel: string }) {
  const { b, select } = useProject()
  const [more, setMore] = useState(false)
  const items = itemsOn(b, shown.d, shown.p).filter((x) => x.key !== sel)
  if (!items.length) return null
  const list = more ? items : items.slice(0, 5)
  return (
    <div className="card" style={{ marginTop: 12, overflow: 'hidden' }}>
      <div style={{ padding: '10px 14px', borderBottom: '1px solid var(--row)', fontSize: 13, fontWeight: 500 }}>Mer från samma sida</div>
      {list.map((it) => (
        <button key={it.key} className="b hov" onClick={() => select(it.key, it.ref)} style={{ display: 'flex', gap: 10, alignItems: 'center', width: '100%', padding: '9px 14px', borderBottom: '1px solid var(--row)', fontSize: 13 }}>
          <span className="mono" style={{ fontSize: 11.5, fontWeight: 500, color: 'var(--ink-2)', background: 'var(--chip)', borderRadius: 6, padding: '2px 6px', flex: 'none', minWidth: 30, textAlign: 'center' }}>{it.tag}</span>
          <span className="ell" style={{ flex: 1 }}>{it.title}</span>
        </button>
      ))}
      {items.length > 5 && <button className="b" onClick={() => setMore((x) => !x)} style={{ fontSize: 12.5, color: 'var(--ink-2)', padding: '9px 14px' }}>{more ? 'Visa färre' : `Visa ${items.length - 5} till`}</button>}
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
      {chips && chips.length > 0 && <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 14 }}>{chips}</div>}
    </div>
  )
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

function Related({ items, title }: { items: { kind: string; color: string; text: string; go: () => void }[]; title?: string }) {
  return (
    <div style={{ marginTop: 12, borderTop: '1px solid var(--row)', paddingTop: 8 }}>
      {title && <div style={{ fontSize: 12.5, color: 'var(--ink-2)', padding: '2px 0 4px' }}>{title}</div>}
      {items.map((x, i) => (
        <button key={i} className="b hov" onClick={x.go} style={{ display: 'block', width: 'calc(100% + 16px)', margin: '0 -8px', padding: '7px 8px', borderRadius: 8 }}>
          <span style={{ fontSize: 11.5, fontWeight: 500, letterSpacing: '.02em', color: x.color }}>{x.kind}</span>
          <span style={{ display: 'block', fontSize: 13, marginTop: 2, lineHeight: 1.45 }}>{x.text}</span>
        </button>
      ))}
    </div>
  )
}

/** Both sides of a contradiction, each opens its page. */
function Sides({ refs, shown, name, onPulse }: { refs: Ref[]; shown: Ref | null; name: (r: Ref) => string; onPulse: (on: boolean) => void }) {
  const { m, openRef } = useProject()
  return (
    <div style={{ display: 'grid', gridTemplateColumns: refs.length > 1 ? '1fr 1fr' : '1fr', gap: 8, marginTop: 12 }}>
      {refs.map((r, i) => {
        const on = sameRef(r, shown)
        return (
          <button key={i} className="b" onClick={() => openRef(r)} onMouseEnter={() => on && onPulse(true)} onMouseLeave={() => onPulse(false)} aria-pressed={on}
            style={{ display: 'block', padding: '10px 12px', borderRadius: 12, background: on ? 'rgba(94,125,87,.08)' : 'var(--soft)', boxShadow: on ? 'inset 0 0 0 1.5px #5E8A70' : 'none', minWidth: 0 }}>
            <span className="mono" style={{ fontSize: 11.5, fontWeight: 500, color: on ? '#3F5A38' : 'var(--ink-2)' }}>{name(r)}</span>
            {r.q && <span style={{ display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden', fontSize: 13, marginTop: 4, lineHeight: 1.45 }}>”{r.q}”</span>}
            {r.q && machineRead(m, r.d, r.p) && <span style={{ display: 'block', fontSize: 12, marginTop: 4, lineHeight: 1.4, color: 'var(--ink-2)' }}>{machineRead(m, r.d, r.p)}</span>}
          </button>
        )
      })}
    </div>
  )
}

function RefChip({ r, on, label, onClick, onPulse, small }: { r: Ref; on: boolean; label: string; onClick: () => void; onPulse: (on: boolean) => void; small?: boolean }) {
  return (
    <button className="b" onClick={onClick} aria-pressed={on} title={r.q ? `”${r.q}”` : label} onMouseEnter={() => on && onPulse(true)} onMouseLeave={() => onPulse(false)} style={chipS(on, small)}>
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
