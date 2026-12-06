// Owner: U2. Översikt: "Vad estim har läst" (Main.dc.html tabOv 357–386) plus the quantities the hours rest on.
import { useMemo } from 'react'
import { useProject } from '../../context'
import type { Krav, Ref } from '../../../types/bundle'
import { fmtNum, plural } from '../../../lib/format'
import { LV } from '../../../ui/level'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { Arrow, H2, fmtQ, useGoTab } from './ov-shared'

const PAGE_C = { post: '#5E8A70', krav: '#B4CBBC', info: '#E4E3DF', image: '#D39484' }
const KRAV_C: Record<Krav['status'], string> = { kalkyl: '#5E8A70', fraga: '#D6BFA0', info: '#E4E3DF', ej: '#B4B4B4' }
const KRAV_L: Record<Krav['status'], string> = { kalkyl: 'kopplade till kalkylen', fraga: 'blir frågor till beställaren', info: 'utan egen kostnad', ej: 'ingår inte i el' }

const Seg = ({ n, c }: { n: number; c: string }) => (n > 0 ? <span style={{ display: 'block', height: '100%', borderRadius: 4, background: c, flex: `${n} 1 0` }} /> : null)
const Ring = ({ c }: { c: string }) => <span aria-hidden style={{ width: 9, height: 9, borderRadius: '50%', background: c, flex: 'none' }} />

function Row({ n, label, c, onClick }: { n: number; label: string; c: string; onClick: () => void }) {
  return (
    <button className="b" onClick={onClick} style={{ display: 'flex', alignItems: 'center', gap: 9, width: '100%', minHeight: 32, fontSize: 13.5, color: 'var(--ink-2)' }}>
      <Ring c={c} /><span className="num" style={{ fontSize: 14.5, color: 'var(--ink)', minWidth: 30 }}>{fmtNum(n)}</span><span>{label}</span>
    </button>
  )
}

export function ReadCard({ onGaps }: { onGaps: (kind: 'saknas' | 'motstrid') => void }) {
  const { b, st, calc, sym } = useProject()
  const go = useGoTab()

  const pages = useMemo(() => {
    const key = (r: Ref) => `${r.d}:${r.p}`
    const known = new Set(b.docs.map((d) => d.id))
    const postP = new Set<string>()
    for (const p of b.posts) for (const r of [...p.refs, ...(p.qtyRefs ?? [])]) if (known.has(r.d)) postP.add(key(r))
    const kravP = new Set<string>()
    const other: Ref[] = [...b.krav.flatMap((k) => k.refs), ...b.terms.map((t) => t.ref), ...b.questions.flatMap((q) => q.refs), ...b.risks.flatMap((r) => r.refs), ...b.flags.flatMap((f) => f.refs)]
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

  const kravBy = (['kalkyl', 'fraga', 'info', 'ej'] as const).map((s) => [s, b.krav.filter((k) => k.status === s).length] as const)

  // what the hours rest on: counted and stated quantities, largest first
  const tiles = useMemo(() => b.posts
    .filter((p) => !p.outside && !p.pctOf && p.unit !== '%' && p.unit !== 'h' && (calc.posts[p.nr]?.lvl === 'R' || calc.posts[p.nr]?.lvl === 'B') && (calc.posts[p.nr]?.q ?? 0) > 1)
    .sort((a, b2) => (calc.posts[b2.nr].h - calc.posts[a.nr].h))
    .slice(0, 6), [b, calc])
  const srcOf = (nr: string) => {
    const p = b.posts.find((x) => x.nr === nr)!
    const short = (d: string) => b.docs.find((x) => x.id === d)?.short ?? d
    if (p.qFrom) return `Räknad ur ${short(p.qFrom.doc)}`
    const r = p.qtyRefs?.[0] ?? p.refs[0]
    if (!r) return LV[calc.posts[nr].lvl].hint
    return `${calc.posts[nr].lvl === 'B' ? 'Står i' : 'Räknad ur'} ${r.label ?? short(r.d) + (b.docs.find((x) => x.id === r.d)?.pages.length === 1 ? '' : ' s. ' + r.p)}`
  }
  const symBoxes = Object.values(sym).reduce((a, f) => a + f.boxes.length, 0)
  const symSheets = Object.values(sym).filter((f) => f.boxes.length > 0).length

  const saknas = b.flags.filter((f) => f.kind === 'saknas')
  const motstrid = b.flags.filter((f) => f.kind === 'motstrid')
  const firstTwo = (fs: typeof saknas) => fs.slice(0, 2).map((f) => f.title).join(' · ') + (fs.length > 2 ? ` · +${fs.length - 2}` : '')

  return (
    <section aria-labelledby="covH" className="card" style={{ padding: '24px 28px 18px' }}>
      <H2 id="covH" pre="Vad estim har" strong="läst" />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(280px,1fr))', gap: '22px 44px', marginTop: 16 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
            <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{fmtNum(pages.total)}<span style={{ fontSize: 15, fontWeight: 300, letterSpacing: 0, marginLeft: 7 }}>sidor</span></span>
            <button className="b" onClick={() => go('underlag')} style={{ fontSize: 13, color: 'var(--ink-2)', minHeight: 28 }}>Sida för sida <Arrow /></button>
          </div>
          <div className="lbl" style={{ marginTop: 6 }}>{plural(pages.files, 'fil', 'filer')}{pages.xl ? `, varav ${plural(pages.xl, 'Excel', 'Excel')}` : ''}. Varje sida har en status.</div>
          <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>
            <Seg n={pages.post} c={PAGE_C.post} /><Seg n={pages.krav} c={PAGE_C.krav} /><Seg n={pages.info} c={PAGE_C.info} /><Seg n={pages.image} c={PAGE_C.image} />
          </div>
          <div style={{ marginTop: 6 }}>
            {pages.post > 0 && <Row n={pages.post} label="gav poster i kalkylen" c={PAGE_C.post} onClick={() => go('underlag')} />}
            {pages.krav > 0 && <Row n={pages.krav} label="med krav, villkor och frågor" c={PAGE_C.krav} onClick={() => go('underlag')} />}
            {pages.info > 0 && <Row n={pages.info} label="lästa, påverkar inte timmarna" c={PAGE_C.info} onClick={() => go('underlag')} />}
            {pages.image > 0 && <Row n={pages.image} label="bilder utan läsbar text" c={PAGE_C.image} onClick={() => go('underlag')} />}
            {reviewed > 0 && <Row n={reviewed} label="granskade av dig" c="#4A4870" onClick={() => go('underlag')} />}
          </div>
        </div>

        {b.krav.length > 0 ? (
          <div style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
              <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{fmtNum(b.krav.length)}<span style={{ fontSize: 15, fontWeight: 300, letterSpacing: 0, marginLeft: 7 }}>krav</span></span>
              <button className="b" onClick={() => go('krav')} style={{ fontSize: 13, color: 'var(--ink-2)', minHeight: 28 }}>Krav för krav <Arrow /></button>
            </div>
            <div className="lbl" style={{ marginTop: 6 }}>i beskrivningarna. Varje krav har en status.</div>
            <div style={{ display: 'flex', gap: 3, height: 8, marginTop: 14 }}>{kravBy.map(([s, n]) => <Seg key={s} n={n} c={KRAV_C[s]} />)}</div>
            <div style={{ marginTop: 6 }}>{kravBy.filter(([, n]) => n > 0).map(([s, n]) => <Row key={s} n={n} label={KRAV_L[s]} c={KRAV_C[s]} onClick={() => go('krav')} />)}</div>
          </div>
        ) : symBoxes > 0 ? (
          <div style={{ minWidth: 0 }}>
            <span className="num" style={{ fontSize: 40, fontWeight: 200, letterSpacing: '-0.03em', lineHeight: 1 }}>{fmtNum(symBoxes)}<span style={{ fontSize: 15, fontWeight: 300, letterSpacing: 0, marginLeft: 7 }}>beteckningar</span></span>
            <div className="lbl" style={{ marginTop: 6 }}>räknade på {plural(symSheets, 'ritning', 'ritningar')}</div>
          </div>
        ) : null}
      </div>

      {tiles.length > 0 && (
        <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--border)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 14.5, fontWeight: 500 }}>Det timmarna bygger på</span>
            <span className="lbl num">{symBoxes > 0 && b.krav.length > 0 ? `${fmtNum(symBoxes)} beteckningar räknade på ${plural(symSheets, 'ritning', 'ritningar')}` : 'Räknat ur ritningar och tabeller'}</span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', columnGap: 28, marginTop: 4 }}>
            {tiles.map((p) => {
              const c = calc.posts[p.nr]
              return (
                <button key={p.nr} className="b" onClick={() => go('moment', 'p:' + p.nr)} data-testid={`ov-qty-${p.nr}`} style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0, padding: '12px 2px', borderBottom: '1px solid rgba(23,22,43,.07)' }}>
                  <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 10, minWidth: 0 }}>
                    <span className="ell" style={{ fontSize: 14, minWidth: 0 }}>{p.name}</span>
                    <span className="num" style={{ fontSize: 30, fontWeight: 200, letterSpacing: '-0.02em', lineHeight: 1, flex: 'none' }}>{fmtQ(c.q ?? 0)}<span style={{ fontSize: 12, fontWeight: 300, marginLeft: 4, letterSpacing: 0 }}>{p.unit}</span></span>
                  </span>
                  <span style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0, fontSize: 12.5, color: 'var(--ink-2)' }}><StatusGlyph kind={LV[c.lvl].glyph} /><span className="ell">{srcOf(p.nr)}</span></span>
                </button>
              )
            })}
          </div>
        </div>
      )}

      {(saknas.length > 0 || motstrid.length > 0) && (
        <div style={{ marginTop: 14, borderTop: '1px solid var(--border)' }}>
          {[['saknas', saknas, plural(saknas.length, 'handling saknas', 'handlingar saknas') + ' i underlaget'] as const, ['motstrid', motstrid, plural(motstrid.length, 'uppgift går', 'uppgifter går') + ' isär mellan dokumenten'] as const]
            .filter(([, fs]) => fs.length > 0)
            .map(([k, fs, t]) => (
              <button key={k} className="b hov" data-testid={`ov-gap-${k}`} onClick={() => onGaps(k)} style={{ display: 'grid', gridTemplateColumns: '18px minmax(0,1fr) 14px', gap: 10, alignItems: 'center', width: '100%', padding: '11px 4px', borderBottom: '1px solid var(--div)' }}>
                <span style={{ width: 16, height: 16, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.4px #D39484', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, color: 'var(--danger)' }}>!</span>
                <span style={{ minWidth: 0 }}>
                  <span className="num" style={{ display: 'block', fontSize: 14 }}>{t}</span>
                  <span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{firstTwo(fs)}</span>
                </span>
                <span style={{ color: 'var(--arrow)', fontSize: 13 }}>›</span>
              </button>
            ))}
        </div>
      )}
    </section>
  )
}
