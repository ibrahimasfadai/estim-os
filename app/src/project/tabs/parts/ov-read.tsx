// Owner: U2. Översikt, first card "Vad estim har läst" (map §8.1): the pages and the requirements read, then what is
// missing, what could not be read and what disagrees.
import { useMemo } from 'react'
import { useProject } from '../../context'
import { pageState, toReview } from '../../../viewers/status'
import type { Krav, Manifest, ProjectBundle } from '../../../types/bundle'
import type { FileCheck } from '../../../app/reading'
import { fmtNum, plural } from '../../../lib/format'
import { Arrow, useGoTab } from './ov-shared'
import { kravMotKalkyl } from './kr-mot'
import { pageKind } from './ul-docs'
import { LIVE, anbudLists, type KravKey, kravKey, unreadFiles } from '../../../lib/truth'

const PAGE_C = { post: '#5E8A70', krav: '#B4CBBC', el: '#D6BFA0', other: '#E4E3DF', image: '#D39484' }

/** The design's requirement rows (map §8.1): linked to a post or a question, a row no post has to take, and a row
 * of work or material without a post. Every requirement is in one of them. */
type KravRow = 'linked' | 'own' | 'utan'
const ROW_OF: Record<KravKey, KravRow> = { kalkyl: 'linked', fraga: 'linked', info: 'own', ej: 'own', utan: 'utan' }
export const KRAV_L: Record<KravRow, string> = { linked: 'kopplade till post, fråga eller risk', own: 'utförandekrav utan egen kostnad', utan: 'utan post, kan påverka priset' }
const KRAV_C: Record<KravRow, string> = { linked: '#5E8A70', own: '#E4E3DF', utan: '#D39484' }
const KRAV_ORDER: KravRow[] = ['linked', 'own', 'utan']

/** Each row with its count, in the design's order. */
export function kravRows(krav: Pick<Krav, 'status' | 'posts' | 'cat'>[], live = LIVE): [KravRow, number][] {
  return KRAV_ORDER.map((r) => [r, krav.filter((k) => ROW_OF[kravKey(k, live)] === r).length])
}

/** Every page once, as Underlag counts it (pageKind), so a page read from its picture is scanned whatever it gave. An
 * unlinked page is split by its document's discipline only: no judgement per page. A copy of an earlier page counts
 * there, in the total too, and a file the file check names a copy counts through its original (D42 b). A file of the
 * result that opens in no document, such as an Excel sheet, still counts by its pages. */
export function pageRows(b: ProjectBundle, m: Manifest, files: FileCheck[] | null) {
  const n = { post: 0, krav: 0, el: 0, other: 0, image: 0 }
  let copied = 0
  for (const d of b.docs) d.pages.forEach((_, i) => {
    const k = pageKind(b, m, d, i + 1)
    if (!k) copied++
    else if (k === 'link') n.post++
    else if (k === 'krav') n.krav++
    else if (k === 'scan') n.image++
    else if (toReview(b, d, i + 1, pageState(b, d, i + 1))) n.el++
    else n.other++
  })
  const docPages = n.post + n.krav + n.el + n.other + n.image
  const copies = new Set((files ?? []).filter((f) => f.kind === 'duplicate').map((f) => f.name))
  const filePages = b.files.filter((f) => !copies.has(f.folder ? `${f.folder}/${f.name}` : f.name)).reduce((a, f) => a + (f.pages || 0), 0)
  const total = Math.max(filePages - copied, docPages)
  n.other += total - docPages
  return { total, ...n }
}

/** "A · B · +3" */
const firstTwo = (xs: string[]) => xs.slice(0, 2).join(' · ') + (xs.length > 2 ? ` · +${xs.length - 2}` : '')

const Seg = ({ n, c }: { n: number; c: string }) => (n > 0 ? <span style={{ display: 'block', height: '100%', borderRadius: 4, background: c, flex: `${n} 1 0` }} /> : null)
const Ring = ({ c }: { c: string }) => <span aria-hidden style={{ width: 9, height: 9, borderRadius: '50%', background: c, flex: 'none' }} />

function Row({ n, label, c, onClick }: { n: number; label: string; c: string; onClick: () => void }) {
  return (
    <button className="b" onClick={onClick} style={{ display: 'flex', alignItems: 'center', gap: 9, width: '100%', minHeight: 28, fontSize: 13.5, color: 'var(--ink-2)', textAlign: 'left' }}>
      <Ring c={c} /><span className="num" style={{ fontSize: 14.5, color: 'var(--ink)', minWidth: 30 }}>{fmtNum(n)}</span><span>{label}</span>
    </button>
  )
}

function Col({ n, unit, link, onLink, sub, children }: { n: number; unit: string; link?: string; onLink?: () => void; sub?: string; children?: React.ReactNode }) {
  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
        <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{fmtNum(n)}<span style={{ fontSize: 15, fontWeight: 300, letterSpacing: 0, marginLeft: 7 }}>{unit}</span></span>
        {link && <button className="b" onClick={onLink} style={{ fontSize: 13, color: 'var(--ink-2)', minHeight: 28, whiteSpace: 'nowrap' }}>{link} <Arrow /></button>}
      </div>
      {sub && <div className="lbl num" style={{ marginTop: 6 }}>{sub}</div>}
      {children}
    </div>
  )
}

/** Go to Underlag and bring one of its sections into view. */
function useGoUnderlag() {
  const go = useGoTab()
  return (anchor: string) => {
    go('underlag', null)
    const tryScroll = (n: number) => {
      const el = document.getElementById(anchor)
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
      else if (n > 0) setTimeout(() => tryScroll(n - 1), 80)
    }
    setTimeout(() => tryScroll(12), 60)
  }
}

export function ReadCard() {
  const { b, m, files, st, sym, calc } = useProject()
  const kmot = useMemo(() => kravMotKalkyl(b, calc), [b, calc])
  const go = useGoTab()
  const toUnderlag = useGoUnderlag()

  const pages = useMemo(() => pageRows(b, m, files), [b, m, files])
  const reviewed = Object.keys(st.pageReviewed).length
  const kravBy = kravRows(b.krav)
  const symBoxes = Object.values(sym).reduce((a, f) => a + f.boxes.length, 0)
  const symSheets = Object.values(sym).filter((f) => f.boxes.length > 0).length

  // what Anbud asks the client about: not an internal check, not code's count against the reading's
  const asked = new Set(anbudLists(b).fragor.map((i) => i.sel))
  const saknas = b.flags.filter((f) => f.kind === 'saknas' && asked.has(`f:${f.id}`))
  const motstrid = b.flags.filter((f) => f.kind === 'motstrid' && asked.has(`f:${f.id}`))
  const unread = [...unreadFiles(files).map((f) => f.name.slice(f.name.lastIndexOf('/') + 1)), ...(b.unrendered ?? []).map((u) => u.label)]
  const gaps: { k: string; t: string; sub: string; go: () => void }[] = []
  if (kmot.nDev) gaps.push({ k: 'kmot', t: kmot.title, sub: kmot.rows.filter((r) => !r.ok).slice(0, 2).map((r) => `${r.post}: ${r.msg.toLowerCase()}`).join(' · '), go: () => go('krav') })
  if (b.kravNotRead?.length) gaps.push({ k: 'krav', t: `Leveranskraven är bara hämtade ${b.kravSrc ?? 'ur en handling'}`, sub: `Inte genomgångna för leveranskrav: ${b.kravNotRead.join(', ')}`, go: () => go('krav') })
  if (saknas.length) gaps.push({ k: 'saknas', t: plural(saknas.length, 'handling saknas', 'handlingar saknas') + ' i underlaget', sub: firstTwo(saknas.map((f) => f.title)), go: () => toUnderlag('ul-saknas') })
  if (unread.length) gaps.push({ k: 'unread', t: 'Kunde inte läsas', sub: firstTwo(unread), go: () => toUnderlag('ul-unread') })
  if (motstrid.length) gaps.push({ k: 'motstrid', t: plural(motstrid.length, 'uppgift går', 'uppgifter går') + ' isär mellan dokumenten', sub: firstTwo(motstrid.map((f) => f.title)), go: () => go('underlag') })

  return (
    <section aria-label="Vad estim har läst" className="card" style={{ padding: '24px 28px 18px' }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(300px,100%),1fr))', gap: '22px 44px' }}>
        <Col n={pages.total} unit={pages.total === 1 ? 'sida' : 'sidor'} link="Sida för sida" onLink={() => go('underlag')}>
          <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>
            <Seg n={pages.post} c={PAGE_C.post} /><Seg n={pages.krav} c={PAGE_C.krav} /><Seg n={pages.other} c={PAGE_C.other} /><Seg n={pages.el} c={PAGE_C.el} /><Seg n={pages.image} c={PAGE_C.image} />
          </div>
          <div style={{ marginTop: 8 }}>
            {pages.post > 0 && <Row n={pages.post} label="gav poster i kalkylen" c={PAGE_C.post} onClick={() => go('underlag')} />}
            {pages.krav > 0 && <Row n={pages.krav} label="med leveranskrav och villkor" c={PAGE_C.krav} onClick={() => go('underlag')} />}
            {pages.other > 0 && <Row n={pages.other} label="rör inte el" c={PAGE_C.other} onClick={() => go('underlag')} />}
            {pages.el > 0 && <Row n={pages.el} label="att kontrollera" c={PAGE_C.el} onClick={() => go('underlag')} />}
            {pages.image > 0 && <Row n={pages.image} label={pages.image === 1 ? 'skannad, behöver granskas' : 'skannade, behöver granskas'} c={PAGE_C.image} onClick={() => go('underlag')} />}
            {reviewed > 0 && <Row n={reviewed} label={reviewed === 1 ? 'läst av dig' : 'lästa av dig'} c="#4A4870" onClick={() => go('underlag')} />}
          </div>
        </Col>

        {b.krav.length > 0 ? (
          <Col n={b.krav.length} unit="leveranskrav" link="Visa alla" onLink={() => go('krav')}>
            <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>{kravBy.map(([r, n]) => <Seg key={r} n={n} c={KRAV_C[r]} />)}</div>
            <div style={{ marginTop: 8 }}>{kravBy.filter(([, n]) => n > 0).map(([r, n]) => <Row key={r} n={n} label={KRAV_L[r]} c={KRAV_C[r]} onClick={() => go('krav')} />)}</div>
            {kmot.rows.length > 0 && (
              <button className="b" data-testid="ov-kmot" onClick={() => go('krav')} style={{ display: 'flex', alignItems: 'center', gap: 9, width: '100%', minHeight: 32, marginTop: 6, paddingTop: 8, borderTop: '1px solid var(--div)', fontSize: 13, color: 'var(--ink)', textAlign: 'left' }}>
                <span aria-hidden style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', flex: 'none', boxShadow: `inset 0 0 0 1.5px ${kmot.nDev ? '#D39484' : '#5E8A70'}` }} />
                <span className="num">{kmot.nDev ? `${kmot.nDev} av ${kmot.rows.length} kontroller mot kalkylen avviker` : `Kontrollerat mot kalkylen: ${kmot.nOk} av ${kmot.rows.length} stämmer`}</span>
                <span style={{ color: 'var(--arrow)', marginLeft: 'auto' }}>→</span>
              </button>
            )}
          </Col>
        ) : symBoxes > 0 ? (
          <Col n={symBoxes} unit="beteckningar" link="Mängdunderlag" onLink={() => go('mangder')} sub={`på ${plural(symSheets, 'ritning', 'ritningar')}`} />
        ) : null}
      </div>

      {gaps.length > 0 && (
        <div style={{ marginTop: 18 }}>
          {gaps.map((g) => (
            <button key={g.k} className="b hov" data-testid={`ov-gap-${g.k}`} onClick={g.go} style={{ display: 'grid', gridTemplateColumns: '18px minmax(0,1fr) 14px', gap: 12, alignItems: 'center', width: '100%', padding: '12px 4px', borderTop: '1px solid var(--div)', textAlign: 'left' }}>
              <span style={{ width: 16, height: 16, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, color: 'var(--danger)' }}>!</span>
              <span style={{ minWidth: 0 }}>
                <span className="num" style={{ display: 'block', fontSize: 14, overflowWrap: 'anywhere' }}>{g.t}</span>
                <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{g.sub}</span>
              </span>
              <span style={{ color: 'var(--arrow)', fontSize: 13 }}>›</span>
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
