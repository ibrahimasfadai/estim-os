// Owner: U2. Översikt, first card: pages and krav read, then missing documents and conflicts (Main.dc.html tabOv 356–374).
import { useMemo } from 'react'
import { useProject } from '../../context'
import type { Flag, Krav, Ref } from '../../../types/bundle'
import { fmtNum, plural } from '../../../lib/format'
import { Arrow, useGoTab } from './ov-shared'

const PAGE_C = { post: '#5E8A70', krav: '#B4CBBC', info: '#E4E3DF', image: '#D39484' }
const KRAV_C: Record<Krav['status'], string> = { kalkyl: '#5E8A70', fraga: '#D39484', info: '#E4E3DF', ej: '#B4B4B4' }
const KRAV_L: Record<Krav['status'], string> = { kalkyl: 'kopplade till kalkylen', fraga: 'utan post, kan påverka priset', info: 'utförandekrav utan egen kostnad', ej: 'ingår inte i el' }
const KRAV_ORDER: Krav['status'][] = ['kalkyl', 'info', 'ej', 'fraga']

const Seg = ({ n, c }: { n: number; c: string }) => (n > 0 ? <span style={{ display: 'block', height: '100%', borderRadius: 4, background: c, flex: `${n} 1 0` }} /> : null)
const Ring = ({ c }: { c: string }) => <span aria-hidden style={{ width: 9, height: 9, borderRadius: '50%', background: c, flex: 'none' }} />

function Row({ n, label, c, onClick }: { n: number; label: string; c: string; onClick: () => void }) {
  return (
    <button className="b" onClick={onClick} style={{ display: 'flex', alignItems: 'center', gap: 9, width: '100%', minHeight: 28, fontSize: 13.5, color: 'var(--ink-2)' }}>
      <Ring c={c} /><span className="num" style={{ fontSize: 14.5, color: 'var(--ink)', minWidth: 30 }}>{fmtNum(n)}</span><span>{label}</span>
    </button>
  )
}

function Col({ n, unit, link, onLink, sub, children }: { n: number; unit: string; link?: string; onLink?: () => void; sub?: string; children?: React.ReactNode }) {
  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
        <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{fmtNum(n)}<span style={{ fontSize: 15, fontWeight: 300, letterSpacing: 0, marginLeft: 7 }}>{unit}</span></span>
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
  const { b, st, sym } = useProject()
  const go = useGoTab()
  const toUnderlag = useGoUnderlag()

  const pages = useMemo(() => {
    const key = (r: Ref) => `${r.d}:${r.p}`
    const known = new Set(b.docs.map((d) => d.id))
    const postP = new Set<string>()
    for (const p of b.posts) for (const r of [...p.refs, ...(p.qtyRefs ?? [])]) if (known.has(r.d)) postP.add(key(r))
    const kravP = new Set<string>()
    const other: Ref[] = [...b.krav.flatMap((k) => k.refs), ...b.flags.flatMap((f) => f.refs)]
    for (const r of other) if (known.has(r.d) && !postP.has(key(r))) kravP.add(key(r))
    let image = 0, docPages = 0
    for (const d of b.docs) d.pages.forEach((pg, i) => { docPages++; const k = `${d.id}:${i + 1}`; if (!postP.has(k) && !kravP.has(k) && pg.status === 'image') image++ })
    const filePages = b.files.reduce((a, f) => a + (f.pages || 0), 0)
    const total = Math.max(filePages, docPages)
    const info = Math.max(0, total - postP.size - kravP.size - image)
    const xl = b.files.filter((f) => /\.xlsx?$/i.test(f.name)).length
    return { total, post: postP.size, krav: kravP.size, image, info, files: b.files.length, xl }
  }, [b])
  const reviewed = Object.keys(st.pageReviewed).length
  const kravBy = KRAV_ORDER.map((s) => [s, b.krav.filter((k) => k.status === s).length] as const)
  const symBoxes = Object.values(sym).reduce((a, f) => a + f.boxes.length, 0)
  const symSheets = Object.values(sym).filter((f) => f.boxes.length > 0).length

  const saknas = b.flags.filter((f) => f.kind === 'saknas')
  const motstrid = b.flags.filter((f) => f.kind === 'motstrid')
  const names = (fs: Flag[]) => fs.slice(0, 2).map((f) => f.title).join(' · ') + (fs.length > 2 ? ` · +${fs.length - 2}` : '')
  const fileLine = `${plural(pages.files, 'fil', 'filer')}${pages.xl ? `, varav ${plural(pages.xl, 'Excel-fil', 'Excel-filer')}` : ''}`

  return (
    <section aria-label="Underlaget" className="card" style={{ padding: '24px 28px 18px' }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(300px,1fr))', gap: '22px 44px' }}>
        <Col n={pages.total} unit="sidor" link="Sida för sida" onLink={() => go('underlag')} sub={fileLine}>
          <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>
            <Seg n={pages.post} c={PAGE_C.post} /><Seg n={pages.krav} c={PAGE_C.krav} /><Seg n={pages.info} c={PAGE_C.info} /><Seg n={pages.image} c={PAGE_C.image} />
          </div>
          <div style={{ marginTop: 8 }}>
            {pages.post > 0 && <Row n={pages.post} label="gav poster i kalkylen" c={PAGE_C.post} onClick={() => go('underlag')} />}
            {pages.krav > 0 && <Row n={pages.krav} label="med krav och villkor" c={PAGE_C.krav} onClick={() => go('underlag')} />}
            {pages.info > 0 && <Row n={pages.info} label="lästa, inget för el" c={PAGE_C.info} onClick={() => go('underlag')} />}
            {pages.image > 0 && <Row n={pages.image} label="skannade, behöver granskas" c={PAGE_C.image} onClick={() => go('underlag')} />}
            {reviewed > 0 && <Row n={reviewed} label="granskade av dig" c="#4A4870" onClick={() => go('underlag')} />}
          </div>
        </Col>

        {b.krav.length > 0 ? (
          <Col n={b.krav.length} unit="krav" link="Krav för krav" onLink={() => go('krav')} sub="i beskrivningarna">
            <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>{kravBy.map(([s, n]) => <Seg key={s} n={n} c={KRAV_C[s]} />)}</div>
            <div style={{ marginTop: 8 }}>{kravBy.filter(([, n]) => n > 0).map(([s, n]) => <Row key={s} n={n} label={KRAV_L[s]} c={KRAV_C[s]} onClick={() => go('krav')} />)}</div>
          </Col>
        ) : symBoxes > 0 ? (
          <Col n={symBoxes} unit="beteckningar" link="Mängdunderlag" onLink={() => go('mangder')} sub={`på ${plural(symSheets, 'ritning', 'ritningar')}`} />
        ) : null}
      </div>

      {(saknas.length > 0 || motstrid.length > 0) && (
        <div style={{ marginTop: 18 }}>
          {([['saknas', saknas, plural(saknas.length, 'handling saknas', 'handlingar saknas') + ' i underlaget'], ['motstrid', motstrid, plural(motstrid.length, 'uppgift går', 'uppgifter går') + ' isär mellan dokumenten']] as const)
            .filter(([, fs]) => fs.length > 0)
            .map(([k, fs, t]) => (
              <button key={k} className="b hov" data-testid={`ov-gap-${k}`} onClick={() => toUnderlag(`ul-${k}`)} style={{ display: 'grid', gridTemplateColumns: '18px minmax(0,1fr) 14px', gap: 12, alignItems: 'center', width: '100%', padding: '12px 4px', borderTop: '1px solid var(--div)' }}>
                <span style={{ width: 16, height: 16, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, color: 'var(--danger)' }}>!</span>
                <span style={{ minWidth: 0 }}>
                  <span className="num" style={{ display: 'block', fontSize: 14 }}>{t}</span>
                  <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{names([...fs])}</span>
                </span>
                <span style={{ color: 'var(--arrow)', fontSize: 13 }}>›</span>
              </button>
            ))}
        </div>
      )}
    </section>
  )
}
