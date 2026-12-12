// Owner: U2. Översikt, first card: pages and krav read, then missing documents and conflicts (Main.dc.html tabOv 356–374).
import { useMemo } from 'react'
import { useProject } from '../../context'
import { pageState, toReview } from '../../../viewers/status'
import type { Flag } from '../../../types/bundle'
import { fmtNum, plural } from '../../../lib/format'
import { Arrow, useGoTab } from './ov-shared'
import { kravMotKalkyl } from './kr-mot'
import { INFO_LABEL, type KravKey, kravKey, readHeadline } from '../../../lib/truth'

const PAGE_C = { post: '#5E8A70', krav: '#B4CBBC', el: '#D6BFA0', other: '#E4E3DF', image: '#D39484' }
const KRAV_C: Record<KravKey, string> = { kalkyl: '#5E8A70', fraga: '#D6BFA0', info: '#E4E3DF', ej: '#B4B4B4', utan: '#D39484' }
export const KRAV_L: Record<KravKey, string> = { kalkyl: 'kopplade till kalkylen', fraga: 'med fråga till beställaren', info: INFO_LABEL.toLowerCase(), ej: 'annan entreprenad', utan: 'utan post, kan påverka priset' }
const KRAV_ORDER: KravKey[] = ['kalkyl', 'fraga', 'info', 'ej', 'utan']

const Seg = ({ n, c }: { n: number; c: string }) => (n > 0 ? <span style={{ display: 'block', height: '100%', borderRadius: 4, background: c, flex: `${n} 1 0` }} /> : null)
const Ring = ({ c }: { c: string }) => <span aria-hidden style={{ width: 9, height: 9, borderRadius: '50%', background: c, flex: 'none' }} />

function Row({ n, label, c, onClick }: { n: number; label: string; c: string; onClick: () => void }) {
  return (
    <button className="b" onClick={onClick} style={{ display: 'flex', alignItems: 'center', gap: 9, width: '100%', minHeight: 28, fontSize: 13.5, color: 'var(--ink-2)' }}>
      <Ring c={c} /><span className="num" style={{ fontSize: 14.5, color: 'var(--ink)', minWidth: 30 }}>{fmtNum(n)}</span><span>{label}</span>
    </button>
  )
}

function Col({ n, unit, extra, link, onLink, sub, children }: { n: number; unit: string; extra?: React.ReactNode; link?: string; onLink?: () => void; sub?: string; children?: React.ReactNode }) {
  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
        <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{fmtNum(n)}<span style={{ fontSize: 15, fontWeight: 300, letterSpacing: 0, marginLeft: unit.startsWith(',') ? 0 : 7 }}>{unit}</span>{extra}</span>
        {link && <button className="b" onClick={onLink} style={{ fontSize: 13, color: 'var(--ink-2)', minHeight: 28 }}>{link} <Arrow /></button>}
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
  const { b, files, st, sym, calc } = useProject()
  const kmot = useMemo(() => kravMotKalkyl(b, calc), [b, calc])
  const go = useGoTab()
  const toUnderlag = useGoUnderlag()

  // Same page states as Underlag. Unlinked pages are split by the document's discipline only: no judgement per page.
  const pages = useMemo(() => {
    const n = { post: 0, krav: 0, el: 0, other: 0, image: 0 }
    let docPages = 0
    for (const d of b.docs) d.pages.forEach((_, i) => {
      docPages++
      const s = pageState(b, d, i + 1)
      if (s === 'link') n.post++
      else if (s === 'krav') n.krav++
      else if (s === 'image') n.image++
      else if (toReview(b, d, i + 1, s)) n.el++
      else n.other++
    })
    const filePages = b.files.reduce((a, f) => a + (f.pages || 0), 0)
    const total = Math.max(filePages, docPages)
    n.other += total - docPages
    const xl = b.files.filter((f) => /\.xlsx?$/i.test(f.name)).length
    return { total, ...n, files: b.files.length, xl }
  }, [b])
  const reviewed = Object.keys(st.pageReviewed).length
  const kravBy = KRAV_ORDER.map((s) => [s, b.krav.filter((k) => kravKey(k) === s).length] as const)
  const head = readHeadline(b, files)
  const note = { fontSize: 15, fontWeight: 300, letterSpacing: 0 } as const
  const symBoxes = Object.values(sym).reduce((a, f) => a + f.boxes.length, 0)
  const symSheets = Object.values(sym).filter((f) => f.boxes.length > 0).length

  const saknas = b.flags.filter((f) => f.kind === 'saknas')
  const motstrid = b.flags.filter((f) => f.kind === 'motstrid')
  const names = (fs: Flag[]) => fs.slice(0, 2).map((f) => f.title).join(' · ') + (fs.length > 2 ? ` · +${fs.length - 2}` : '')
  const gaps: { k: string; t: string; sub: string; go: () => void }[] = []
  if (kmot.nDev) gaps.push({ k: 'kmot', t: kmot.title, sub: kmot.rows.filter((r) => !r.ok).slice(0, 2).map((r) => `${r.post}: ${r.msg.toLowerCase()}`).join(' · '), go: () => go('krav') })
  if (b.kravNotRead?.length) gaps.push({ k: 'krav', t: `Leveranskraven är bara hämtade ${b.kravSrc ?? 'ur en handling'}`, sub: `Inte genomgångna för leveranskrav: ${b.kravNotRead.join(', ')}`, go: () => go('krav') })
  if (saknas.length) gaps.push({ k: 'saknas', t: plural(saknas.length, 'handling saknas', 'handlingar saknas') + ' i underlaget', sub: names(saknas), go: () => toUnderlag('ul-saknas') })
  if (motstrid.length) gaps.push({ k: 'motstrid', t: plural(motstrid.length, 'uppgift går', 'uppgifter går') + ' isär mellan dokumenten', sub: names(motstrid), go: () => toUnderlag('ul-motstrid') })

  return (
    <section aria-label="Underlaget" className="card" style={{ padding: '24px 28px 18px' }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(300px,1fr))', gap: '22px 44px' }}>
        <Col n={head?.n ?? pages.total} unit={head?.unit ?? ', alla sidor är inlästa'} link="Sida för sida" onLink={() => go('underlag')}
          extra={head && <>
            {head.noText && <span data-testid="ov-notext" style={note}> · {head.noText}</span>}
            {head.unread && <span style={note}> · <button className="b" data-testid="ov-unread" onClick={() => toUnderlag('ul-unread')} style={{ ...note, textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.25)', textUnderlineOffset: 3 }}>{head.unread}</button></span>}
          </>}>
          <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>
            <Seg n={pages.post} c={PAGE_C.post} /><Seg n={pages.krav} c={PAGE_C.krav} /><Seg n={pages.el} c={PAGE_C.el} /><Seg n={pages.other} c={PAGE_C.other} /><Seg n={pages.image} c={PAGE_C.image} />
          </div>
          <div style={{ marginTop: 8 }}>
            {pages.post > 0 && <Row n={pages.post} label="gav poster i kalkylen" c={PAGE_C.post} onClick={() => go('underlag')} />}
            {pages.krav > 0 && <Row n={pages.krav} label="med leveranskrav och villkor" c={PAGE_C.krav} onClick={() => go('underlag')} />}
            {pages.el > 0 && <Row n={pages.el} label="el-sidor att granska" c={PAGE_C.el} onClick={() => go('underlag')} />}
            {pages.other > 0 && <Row n={pages.other} label="VVS, bygg och övriga discipliner" c={PAGE_C.other} onClick={() => go('underlag')} />}
            {pages.image > 0 && <Row n={pages.image} label="skannade, behöver granskas" c={PAGE_C.image} onClick={() => go('underlag')} />}
            {reviewed > 0 && <Row n={reviewed} label={reviewed === 1 ? 'läst av dig' : 'lästa av dig'} c="#4A4870" onClick={() => go('underlag')} />}
          </div>
        </Col>

        {b.krav.length > 0 ? (
          <Col n={b.krav.length} unit="leveranskrav" link="Visa alla" onLink={() => go('krav')}>
            <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>{kravBy.map(([s, n]) => <Seg key={s} n={n} c={KRAV_C[s]} />)}</div>
            <div style={{ marginTop: 8 }}>{kravBy.filter(([, n]) => n > 0).map(([s, n]) => <Row key={s} n={n} label={KRAV_L[s]} c={KRAV_C[s]} onClick={() => go('krav')} />)}</div>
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
            <button key={g.k} className="b hov" data-testid={`ov-gap-${g.k}`} onClick={g.go} style={{ display: 'grid', gridTemplateColumns: '18px minmax(0,1fr) 14px', gap: 12, alignItems: 'center', width: '100%', padding: '12px 4px', borderTop: '1px solid var(--div)' }}>
              <span style={{ width: 16, height: 16, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, color: 'var(--danger)' }}>!</span>
              <span style={{ minWidth: 0 }}>
                <span className="num" style={{ display: 'block', fontSize: 14 }}>{g.t}</span>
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
