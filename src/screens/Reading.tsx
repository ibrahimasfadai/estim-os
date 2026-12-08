// Owner: U1. Reading animation (pr2 in the design file), summary, "Stämmer uppgifterna?" and open.
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { Navigate, useNavigate } from 'react-router'
import { Check } from 'lucide-react'
import type { ProjectBundle, ProjectId } from '../types/bundle'
import { useStore } from '../state/store'
import { useBundle } from '../app/data'
import { KNOWN, ak, extKind, iconFor, filesWord, fmtSize, pagesWord, totals, useUpload, type Pending, type UpRow } from '../app/upload'
import { RowIcon } from './Upload'
import FillForm from './FillForm'

const TICK = 110          // ms per percent (≈ 11 s)
const TICK_SHORT = 42     // unknown folder: a short upload pass
const A = 8, B = 70       // unpack 0–8 %, files 8–70 %, steps 70–100 %

interface RRow { key: string; name: string; pages: number; icon: UpRow['icon']; posts: number; files: number; size?: number }

/** Row timing weighted by pages; each row's window inside A..B. */
export function rowWindows(rows: { pages: number; group?: boolean }[], a = A, b = B) {
  const w = rows.map((r) => Math.max(3, Math.min(r.pages || 3, r.group ? 60 : 30)))
  const W = w.reduce((s, x) => s + x, 0) || 1
  let acc = 0
  return w.map((x) => { const s = a + ((b - a) * acc) / W; acc += x; return [s, a + ((b - a) * acc) / W] as const })
}

function rowsFor(id: ProjectId, b: ProjectBundle): RRow[] {
  const byName = new Map(KNOWN[id].map((f) => [ak(f.name), f]))
  const docPosts = (docs: Set<string>) => b.posts.filter((p) => [...p.refs, ...(p.qtyRefs ?? [])].some((r) => docs.has(r.d)) || (p.qFrom && docs.has(p.qFrom.doc))).length
  return b.reading.rows.map((r, i) => {
    const f = byName.get(ak(r.label))
    const doc = f?.doc ? b.docs.find((d) => d.id === f.doc) : undefined
    let docs = new Set<string>(f?.doc ? [f.doc] : [])
    let files = 1
    if (r.group) {
      const folder = /^([A-ZÅÄÖ]+)-ritningar/.exec(r.label)?.[1] ?? 'A'
      const inFolder = KNOWN[id].filter((x) => x.folder === folder)
      docs = new Set(inFolder.filter((x) => x.doc).map((x) => x.doc!))
      files = Number(/(\d+)\s*filer/.exec(r.label)?.[1]) || inFolder.length || 1
    }
    const kind = extKind(r.label)
    const icon: UpRow['icon'] = r.group ? 'grp' : kind.icon === 'lst' || doc?.view === 'table' ? 'lst' : doc?.view === 'deepzoom' || doc?.type === 'Ritning' ? 'drw' : 'doc'
    return { key: `${i}:${r.label}`, name: r.label, pages: r.pages, icon, posts: docPosts(docs), files }
  })
}

export default function Reading() {
  const live = useUpload((s) => s.pending)
  const [snap] = useState<Pending | null>(live)
  if (!snap) return <Navigate to="/nytt" replace />
  return snap.match ? <KnownRead p={snap} id={snap.match} /> : <UnknownRead p={snap} />
}

// ---------- shared pieces ----------

function useTicker(run: boolean, ms: number) {
  const [prog, setProg] = useState(0)
  useEffect(() => {
    if (!run) return
    const t = setInterval(() => setProg((p) => { if (p >= 100) { clearInterval(t); return 100 } return p + 1 }), ms)
    return () => clearInterval(t)
  }, [run, ms])
  return prog
}

const spinner = (s = 14) => <span className="spin" aria-hidden style={{ width: s, height: s, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.6px rgba(23,22,43,.12)', borderTop: '1.6px solid var(--ink)', flex: 'none' }} />
const okMark = (s = 13) => <Check size={s} strokeWidth={2.2} color="var(--B-fg)" style={{ flex: 'none' }} />
const waitDot = <span style={{ width: 13, display: 'flex', justifyContent: 'center', flex: 'none' }}><span style={{ width: 5, height: 5, borderRadius: '50%', background: 'rgba(23,22,43,.18)' }} /></span>

function Bar({ pct, h = 3 }: { pct: number; h?: number }) {
  return <span style={{ display: 'block', height: h, borderRadius: h, background: `linear-gradient(90deg,var(--ink) ${pct}%,rgba(23,22,43,.08) ${pct}%)`, transition: 'background .2s' }} />
}

function FileRows({ rows, prog, collapsed = false, sub, wins: given, maxH = 432 }: { rows: RRow[]; prog: number; collapsed?: boolean; sub: (r: RRow, state: 'wait' | 'act' | 'done', t: number) => string; wins?: (readonly [number, number])[]; maxH?: number }) {
  const own = useMemo(() => rowWindows(rows), [rows])
  const wins = given ?? own
  const box = useRef<HTMLDivElement>(null)
  const refs = useRef<(HTMLDivElement | null)[]>([])
  const [atEnd, setAtEnd] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const goal = useRef(0)
  const active = wins.findIndex(([a, b]) => prog >= a && prog < b)
  const allDone = wins.length > 0 && prog >= wins[wins.length - 1][1]
  // Keep the active row near the top; once everything is read, rest on the last rows.
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const max = Math.max(0, el.scrollHeight - el.clientHeight)
    const row = active >= 0 ? refs.current[active] : null
    const target = allDone ? max : row ? Math.min(max, Math.max(0, row.offsetTop - 62)) : null
    if (target == null) return
    goal.current = target
    setAtEnd(target >= max - 2)
    setScrolled(target > 2)
  }, [active, allDone])
  // Ease toward the goal every frame; rows can change faster than a native smooth scroll finishes.
  useEffect(() => {
    let raf = 0
    const step = () => {
      const el = box.current
      if (el) { const d = goal.current - el.scrollTop; if (Math.abs(d) > 0.5) el.scrollTop += d * 0.16 }
      raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [])
  const over = el(box)
  const fb = over && !atEnd, ft = over && scrolled
  const mask = fb || ft ? `linear-gradient(to bottom, ${ft ? 'transparent, #000 12%' : '#000'}, ${fb ? '#000 82%, transparent' : '#000'})` : undefined
  return (
    <div ref={box} style={{ marginTop: collapsed ? 0 : 8, maxHeight: collapsed ? 0 : maxH, opacity: collapsed ? 0 : 1, overflow: 'hidden', transition: 'max-height .5s ease, opacity .35s ease, margin .5s ease', position: 'relative', maskImage: mask, WebkitMaskImage: mask }}>
      {rows.map((r, i) => {
        const [a, b] = wins[i]
        const done = prog >= b, act = !done && prog >= a
        const t = act ? (prog - a) / (b - a) : done ? 1 : 0
        const state = done ? 'done' : act ? 'act' : 'wait'
        return (
          <div key={r.key} ref={(e) => { refs.current[i] = e }} style={{ display: 'grid', gridTemplateColumns: '20px minmax(0,1fr) 22px', gap: 14, alignItems: 'center', padding: '11px 0', borderBottom: '1px solid var(--row)', transition: 'opacity .3s', opacity: done || act ? 1 : 0.55 }}>
            <RowIcon icon={r.icon} size={18} />
            <div style={{ minWidth: 0 }}>
              <div className="ell" style={{ fontSize: 14.5, color: 'var(--ink)', fontWeight: act ? 500 : 400 }}>{r.name}</div>
              <div className="ell num" style={{ fontSize: 13, color: 'var(--ink-2)', marginTop: 2 }}>{sub(r, state, t)}</div>
              {act && <span style={{ display: 'block', marginTop: 7 }}><Bar pct={Math.round(t * 100)} h={2} /></span>}
            </div>
            <span style={{ display: 'flex', justifyContent: 'center' }}>
              {done && <span style={{ width: 20, height: 20, borderRadius: '50%', background: 'var(--B-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{okMark()}</span>}
              {act && spinner()}
              {state === 'wait' && <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'rgba(23,22,43,.18)' }} />}
            </span>
          </div>
        )
      })}
    </div>
  )
}
/** True when the list is taller than its box (only then does it need the fade). */
function el(ref: RefObject<HTMLDivElement | null>) { const e = ref.current; return !!e && e.scrollHeight > e.clientHeight + 2 }

function Steps({ steps, prog, from = B }: { steps: string[]; prog: number; from?: number }) {
  return (
    <div style={{ marginTop: 14 }}>
      {steps.map((s, i) => {
        const a = from + ((100 - from) * i) / steps.length, b = from + ((100 - from) * (i + 1)) / steps.length
        const done = prog >= b, act = !done && prog >= a
        const [label, ...rest] = s.split(' · ')
        const detail = done ? rest.join(' · ') : act ? 'Pågår…' : ''
        return (
          <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 30, fontSize: 13.5 }}>
            {done ? okMark() : act ? spinner(13) : waitDot}
            <span style={{ fontSize: 14, color: done || act ? 'var(--ink)' : 'var(--ink-2)', fontWeight: act ? 500 : 400, whiteSpace: 'nowrap' }}>{label}</span>
            {detail && <span className="ell num" style={{ color: 'var(--ink-2)' }}>{detail}</span>}
          </div>
        )
      })}
    </div>
  )
}

/** Unpacking and per-file reading are shown above; the tail lists only what comes after. */
const tailSteps = (b: ProjectBundle | null) => (b?.reading.steps ?? []).filter((s) => !/^(packar upp|läser varje dokument)/i.test(s))

const cardStyle = { width: '100%', maxWidth: 700 } as const

// ---------- a known project ----------

function KnownRead({ p, id }: { p: Pending; id: ProjectId }) {
  const nav = useNavigate()
  const b = useBundle(id)
  const addProject = useStore((s) => s.addProject)
  const prog = useTicker(!!b, TICK)
  const rows = useMemo(() => (b ? rowsFor(id, b) : []), [b, id])
  const wins = useMemo(() => rowWindows(rows), [rows])
  const formRef = useRef<HTMLElement>(null)
  const done = prog >= 100
  const t = totals(id, p.files)
  const pages = t.pages || rows.reduce((a, r) => a + r.pages, 0)

  useEffect(() => {
    if (!done) return
    const tm = setTimeout(() => formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 520)
    return () => clearTimeout(tm)
  }, [done])

  // The dropped file count is the authority: plain rows are one file each, group rows share the rest.
  const plain = rows.filter((r) => r.icon !== 'grp').length
  const declared = rows.filter((r) => r.icon === 'grp').reduce((a, r) => a + r.files, 0)
  const nFiles = Math.max(p.files.length, plain) || rows.length
  const eff = rows.map((r) => (r.icon === 'grp' ? Math.max(1, Math.round(((nFiles - plain) * r.files) / (declared || 1))) : 1))
  let fileNow = 0, reading = false
  rows.forEach((r, i) => {
    const [a, e] = wins[i]
    if (prog >= e) fileNow += eff[i]
    else if (prog >= a) { reading = true; fileNow += Math.max(1, Math.ceil(((prog - a) / (e - a)) * eff[i])) }
  })
  const fileShown = Math.max(1, Math.min(nFiles, fileNow))
  const steps = tailSteps(b)
  const stepNow = steps[Math.min(steps.length - 1, Math.floor(((prog - B) / (100 - B)) * steps.length))]?.split(' · ')[0]
  const head = done ? 'Underlaget är inläst' : prog < A ? 'Packar upp' : reading ? `Läser fil ${fileShown} av ${nFiles}` : stepNow ?? 'Bygger kalkylen'
  const unpacked = p.zip ? `Packade upp zip-filen · ${filesWord(p.files.length)}` : `${filesWord(p.files.length)} i uppladdningen`

  const sub = (r: RRow, s: 'wait' | 'act' | 'done', tt: number) => {
    const post = r.posts ? ` · ${r.posts} ${r.posts === 1 ? 'post' : 'poster'}` : ''
    if (s === 'done') return (r.icon === 'lst' ? 'Excel · alla rader lästa' : r.icon === 'drw' && r.pages <= 1 ? 'Ritning läst' : r.pages ? `${pagesWord(r.pages)} lästa` : 'Läst') + post
    if (s === 'act') return r.icon === 'lst' ? 'Läser raderna' : r.pages > 1 ? `Sida ${Math.max(1, Math.ceil(tt * r.pages))} av ${r.pages}` : r.icon === 'drw' ? 'Läser ritningen' : 'Läser'
    return r.icon === 'lst' ? 'Excel' : r.icon === 'drw' && r.pages <= 1 ? 'Ritning' : r.pages ? `PDF · ${pagesWord(r.pages)}` : extKind(r.name).kind
  }

  const sumText = [`${p.files.length} av ${p.files.length} filer lästa`, pages ? pagesWord(pages) : '', t.lists ? `${t.lists} ${t.lists === 1 ? 'lista' : 'listor'}` : ''].filter(Boolean).join(' · ')

  return (
    <div data-testid="reading" style={{ padding: '28px 24px 80px', width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16 }}>
      {p.prompt && <Bubble text={p.prompt} />}
      <section className="card" aria-live="polite" style={{ ...cardStyle, padding: '28px 32px 22px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>{b ? head : 'Packar upp'}</h2>
          <span className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>{prog} %</span>
        </div>
        <span style={{ display: 'block', marginTop: 14 }}><Bar pct={prog} /></span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 18, fontSize: 13.5, color: 'var(--ink-2)' }}>
          {prog >= A ? okMark() : spinner(13)}<span>{unpacked}</span>
        </div>
        <FileRows rows={rows} prog={prog} collapsed={done} sub={sub} />
        {b && <Steps steps={steps} prog={prog} />}
        {done && b && (
          <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start', marginTop: 18, padding: '16px 18px', borderRadius: 14, background: 'var(--soft)', animation: 'fadeIn .3s ease both' }}>
            <span style={{ width: 30, height: 30, borderRadius: '50%', flex: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--B-bg)' }}>{okMark(15)}</span>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 15.5, fontWeight: 500, color: 'var(--ink)' }}>Allt i uppladdningen kom med</div>
              <div className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', marginTop: 3, lineHeight: 1.5 }}>{sumText}</div>
              {b.reading.summary.filter((s) => !/^\d[\d\s\u00a0\u202f]*fil(er)?\b/.test(s)).map((s, i) => <div key={i} className="num" style={{ fontSize: 13.5, color: 'var(--ink)', marginTop: i ? 2 : 6, lineHeight: 1.5 }}>{s}</div>)}
            </div>
          </div>
        )}
      </section>
      {done && b && (
        <section ref={formRef} className="card" style={{ ...cardStyle, padding: '30px 32px 26px', animation: 'fadeIn .35s ease both', scrollMarginBottom: 24 }}>
          <FillForm id={id} b={b} onOpen={() => { addProject(id); useUpload.getState().setPending(null); nav(`/p/${id}/oversikt`) }} />
        </section>
      )}
    </div>
  )
}

/** What the estimator wrote on the start page, as a chat bubble above the reading. */
function Bubble({ text }: { text: string }) {
  return (
    <div style={{ width: '100%', maxWidth: 680, display: 'flex', justifyContent: 'flex-end' }}>
      <div data-testid="prompt-bubble" style={{ maxWidth: 520, background: '#F3F2EF', borderRadius: '20px 20px 6px 20px', padding: '12px 16px', fontSize: 14, lineHeight: 1.5, color: 'var(--ink)' }}>{text}</div>
    </div>
  )
}

// ---------- an unknown folder ----------

function UnknownRead({ p }: { p: Pending }) {
  const nav = useNavigate()
  const queue = useStore((s) => s.queue)
  const prog = useTicker(true, TICK_SHORT)
  const done = prog >= 100
  const qid = useMemo(() => 'q-' + Date.parse(p.at).toString(36), [p.at])
  const name = p.folder || p.zip?.replace(/\.zip$/i, '') || p.files[0]?.name.replace(/\.[^.]+$/, '') || 'Nytt projekt'
  const rows: RRow[] = useMemo(() => [...p.files].sort((a, b) => a.path.localeCompare(b.path, 'sv', { numeric: true }))
    .map((f) => ({ key: f.path, name: f.name, pages: 3, icon: iconFor(f.name), posts: 0, files: 1, size: f.size })), [p.files])
  const queued = useRef(false)

  useEffect(() => {
    if (!done || queued.current) return
    queued.current = true
    if (!useStore.getState().queued.some((q) => q.id === qid)) queue({ id: qid, name, files: p.files.length, pages: 0, at: p.at })
    useUpload.getState().setPending(null)
  }, [done, qid, name, p, queue])

  const wins = rowWindows(rows, A, 100)
  const nDone = wins.filter(([, e]) => prog >= e).length
  const head = done ? 'Underlaget är uppladdat' : prog < A ? 'Packar upp' : `Läser fil ${Math.min(rows.length, nDone + 1)} av ${rows.length}`
  const sub = (r: RRow, s: 'wait' | 'act' | 'done') => s === 'done' ? `Uppladdad · ${fmtSize(r.size ?? 0)}` : s === 'act' ? 'Läser' : `${extKind(r.name).kind} · ${fmtSize(r.size ?? 0)}`

  return (
    <div data-testid="reading" style={{ padding: '28px 24px 80px', width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16 }}>
      {p.prompt && <Bubble text={p.prompt} />}
      <section className="card" aria-live="polite" style={{ ...cardStyle, padding: '28px 32px 22px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 19, fontWeight: 500, letterSpacing: '-0.01em' }}>{head}</h2>
          <span className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)' }}>{prog} %</span>
        </div>
        <span style={{ display: 'block', marginTop: 14 }}><Bar pct={prog} /></span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 18, fontSize: 13.5, color: 'var(--ink-2)' }}>
          {prog >= A ? okMark() : spinner(13)}<span>{p.zip ? `Packade upp zip-filen · ${filesWord(p.files.length)}` : `${filesWord(p.files.length)} i uppladdningen`}</span>
        </div>
        <FileRows rows={rows} prog={prog} wins={wins} sub={sub} maxH={372} />
        {done && (
          <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start', marginTop: 18, padding: '18px 18px', borderRadius: 14, background: 'var(--soft)', animation: 'fadeIn .3s ease both' }}>
            <span style={{ width: 30, height: 30, borderRadius: '50%', flex: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#fff' }}>{spinner(14)}</span>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 15.5, fontWeight: 500, color: 'var(--ink)', lineHeight: 1.4 }}>Läses in</div>
              <div className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', marginTop: 4 }}>{name} · {filesWord(p.files.length)} · I kö</div>
              <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
                <button className="btnp" onClick={() => nav('/projekt')}>Till aktiva projekt</button>
                <button className="btn" onClick={() => nav('/')} style={{ background: '#fff' }}>Till startsidan</button>
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
