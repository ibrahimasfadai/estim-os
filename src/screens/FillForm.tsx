// Owner: U1. "Stämmer uppgifterna?": the fields estim found, each with its source page.
import { useEffect, useRef, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import type { FillField, LinesFile, ProjectBundle, ProjectId, Rect } from '../types/bundle'
import { asset, loadManifest } from '../projects'
import { refLabel, resolveQuote } from '../lib/refs'
import { fmtDate } from '../lib/format'

const ROLLS = ['Underentreprenör el', 'Direkt mot beställaren', 'Totalentreprenör', 'Generalentreprenör']

export default function FillForm({ id, b, onOpen }: { id: ProjectId; b: ProjectBundle; onOpen: () => void }) {
  const shown = (f: FillField) => (/^\d{4}-\d{2}-\d{2}$/.test(f.value) ? fmtDate(f.value) : f.value)
  const [vals, setVals] = useState<Record<string, string>>(() => Object.fromEntries(b.fill.map((f) => [f.k, shown(f)])))
  const [edited, setEdited] = useState<Record<string, boolean>>({})
  const [open, setOpen] = useState<string | null>(null)
  const hasRole = b.fill.some((f) => /^rol/i.test(f.k) || /roll/i.test(f.label))
  const [role, setRole] = useState(ROLLS.includes(b.meta.role) ? b.meta.role : ROLLS[0])

  return (
    <>
      <h2 style={{ margin: '0 0 18px', fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>Stämmer uppgifterna?</h2>
      {b.fill.map((f) => (
        <div key={f.k} style={{ marginBottom: 14 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, marginBottom: 6, position: 'relative' }}>
            <label htmlFor={`fill-${f.k}`} style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>{f.label}</label>
            {edited[f.k]
              ? <span style={chip}>Ändrat av dig</span>
              : f.src && <SourceChip id={id} b={b} f={f} open={open === f.k} onToggle={() => setOpen(open === f.k ? null : f.k)} onClose={() => setOpen(null)} />}
          </div>
          <input id={`fill-${f.k}`} className="in" value={vals[f.k] ?? ''} onChange={(e) => { const v = e.target.value; setVals((s) => ({ ...s, [f.k]: v })); setEdited((s) => ({ ...s, [f.k]: v !== shown(f) })) }} style={{ width: '100%' }} />
        </div>
      ))}
      {!hasRole && (
        <div style={{ marginBottom: 14 }}>
          <div style={{ marginBottom: 6 }}><label htmlFor="fill-roll" style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>Er roll</label></div>
          <div style={{ position: 'relative' }}>
            <select id="fill-roll" className="in" value={role} onChange={(e) => setRole(e.target.value)} style={{ width: '100%', appearance: 'none', WebkitAppearance: 'none', paddingRight: 36, cursor: 'pointer' }}>
              {ROLLS.map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
            <ChevronDown size={16} strokeWidth={1.6} color="var(--ink-2)" style={{ position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }} />
          </div>
        </div>
      )}
      <button className="btnp" data-testid="confirm-open" onClick={onOpen} style={{ marginTop: 8 }}>Öppna kalkylen</button>
    </>
  )
}

const chip = { fontSize: 12.5, color: 'var(--ink-2)', border: '1px solid rgba(79,75,71,.22)', borderRadius: 999, padding: '2px 10px', background: 'var(--chip)', whiteSpace: 'nowrap', flex: 'none' } as const

function SourceChip({ id, b, f, open, onToggle, onClose }: { id: ProjectId; b: ProjectBundle; f: FillField; open: boolean; onToggle: () => void; onClose: () => void }) {
  const ref = f.src!
  const short = (d: string) => b.docs.find((x) => x.id === d)?.short ?? d
  const label = f.srcLabel ?? refLabel(ref, short)
  const wrap = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    if (!open) return
    const down = (e: MouseEvent) => { if (wrap.current && !wrap.current.contains(e.target as Node)) onClose() }
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('mousedown', down)
    document.addEventListener('keydown', key)
    window.addEventListener('scroll', onClose, { passive: true })
    window.addEventListener('resize', onClose)
    return () => { document.removeEventListener('mousedown', down); document.removeEventListener('keydown', key); window.removeEventListener('scroll', onClose); window.removeEventListener('resize', onClose) }
  }, [open, onClose])
  return (
    <span ref={wrap} style={{ position: 'relative', flex: 'none' }}>
      <button className="b" onClick={onToggle} aria-expanded={open} title={`${b.docs.find((x) => x.id === ref.d)?.name ?? short(ref.d)} · sida ${ref.p}`} style={{ ...chip, cursor: 'pointer', background: open ? 'var(--hover)' : 'var(--chip)' }}>{label}</button>
      {open && wrap.current && <PagePeek id={id} b={b} f={f} anchor={wrap.current.getBoundingClientRect()} />}
    </span>
  )
}

function PagePeek({ id, b, f, anchor }: { id: ProjectId; b: ProjectBundle; f: FillField; anchor: DOMRect }) {
  const ref = f.src!
  const doc = b.docs.find((x) => x.id === ref.d)
  const [ar, setAr] = useState<number | null>(null)
  const [boxes, setBoxes] = useState<Rect[]>(ref.r ?? [])
  const [loaded, setLoaded] = useState(false)
  useEffect(() => {
    let live = true
    loadManifest(id).then((m) => { const a = m.docs?.[ref.d]?.ar?.[ref.p - 1]; if (live && a) setAr(a) }).catch(() => {})
    if (ref.q) fetch(asset.lines(id, ref.d)).then((r) => (r.ok ? r.json() : null)).then((l: LinesFile | null) => {
      const hit = l ? resolveQuote(l, ref.p, ref.q!) : null
      if (live && hit) setBoxes(hit)
    }).catch(() => {})
    return () => { live = false }
  }, [id, ref.d, ref.p, ref.q])
  const a = ar ?? 1.414
  const vh = window.innerHeight
  const W = Math.round(Math.min(380, (vh - 32 - 64) / a))
  const H = W * a + 64
  // Below the chip when it fits, otherwise beside it (left), so the chip stays visible.
  const below = anchor.bottom + 8 + H <= vh - 16
  const top = below ? anchor.bottom + 8 : Math.max(16, Math.min(anchor.top - H / 2, vh - H - 16))
  const left = below ? Math.max(16, anchor.right - W) : Math.max(16, anchor.left - W - 12)
  return (
    <div role="dialog" aria-label={`${doc?.short ?? ref.d} sida ${ref.p}`} style={{ position: 'fixed', left, top, zIndex: 40, width: W, padding: 12, background: '#fff', borderRadius: 16, boxShadow: 'var(--sh-pop)', border: '1px solid var(--border)', animation: 'fadeIn .15s ease both' }}>
      <div className="ell" style={{ fontSize: 13, color: 'var(--ink-2)', margin: '0 2px 8px' }}>{doc?.name ?? ref.d} · sida {ref.p}</div>
      <div style={{ position: 'relative', width: '100%', aspectRatio: `1 / ${a}`, borderRadius: 4, overflow: 'hidden', background: 'var(--soft)', boxShadow: 'var(--sh-page)' }}>
        <img src={asset.page(id, ref.d, ref.p)} alt="" onLoad={() => setLoaded(true)} style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain', opacity: loaded ? 1 : 0, transition: 'opacity .2s' }} />
        {loaded && boxes.map((r, i) => (
          <span key={i} style={{ position: 'absolute', left: `${r[0] - 0.6}%`, top: `${r[1] - 0.3}%`, width: `${r[2] + 1.2}%`, height: `${r[3] + 0.6}%`, background: 'var(--box-f)', boxShadow: 'inset 0 0 0 1.5px var(--box-fbd)', borderRadius: 3 }} />
        ))}
      </div>
    </div>
  )
}
