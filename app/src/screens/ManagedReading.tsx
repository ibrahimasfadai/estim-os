// The private reading screen: one progress card while the tender is read and once it is, and one stop card with only
// what the estimator can fix once the reading stops. What each card says is app/progress.ts.
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { card, isPaused, stopped, summary, type Card, type FileLine, type Icon, type StepLine } from '../app/progress'
import { phaseOf } from '../app/reading'
import { pollJob, type Observed } from '../app/readings'
import { runAction, type Progress } from '../projects'

const ICON: Record<Icon, string> = {
  doc: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5',
  drw: 'M4 4h16v16H4zM4 13h8V4M12 9h3M12 13v7',
  lst: 'M5 4h14v16H5zM5 9h14M5 14h14M10 4v16',
}
const GREY = 'var(--ink-2)'
const bar = (part: number) => `linear-gradient(90deg,var(--ink) ${part}%,rgba(23,22,43,.08) ${part}%)`

const Spin = ({ size }: { size: number }) => <span className="spin" aria-hidden style={{ display: 'inline-block', width: size, height: size, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.6px rgba(23,22,43,.12)', borderTop: '1.6px solid var(--ink)', boxSizing: 'border-box' }} />
const Tick = () => <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="var(--B-fg)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M5 12l5 5 9-10" /></svg>
const Dot = ({ size }: { size: number }) => <span aria-hidden style={{ width: size, height: size, borderRadius: '50%', background: 'rgba(23,22,43,.18)' }} />

function Mark({ r }: { r: FileLine }) {
  if (r.mark === 'done') return <span style={{ width: 20, height: 20, borderRadius: '50%', background: 'var(--B-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Tick /></span>
  if (r.mark === 'warn') return <span aria-hidden style={{ width: 9, height: 9, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px #B89A70', background: 'linear-gradient(90deg,#B89A70 50%,transparent 50%)' }} />
  return r.mark === 'active' ? <Spin size={14} /> : <Dot size={6} />
}

function Row({ r }: { r: FileLine }) {
  return (
    <div data-testid="reading-file" style={{ display: 'grid', gridTemplateColumns: '20px minmax(0,1fr) 22px', gap: 14, alignItems: 'center', padding: '11px 0', borderBottom: '1px solid rgba(0,0,0,.05)', opacity: r.mark === 'wait' ? 0.55 : 1 }}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={GREY} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={ICON[r.icon]} /></svg>
      <div style={{ minWidth: 0 }}>
        <div className="ell" title={r.path} style={{ fontSize: 14, fontWeight: r.mark === 'active' ? 500 : 400 }}><bdi>{r.name}</bdi></div>
        <div className="ell num" style={{ fontSize: 12.5, color: GREY, marginTop: 2 }}>{r.sub}</div>
        {r.mark === 'active' && <span style={{ display: 'block', height: 2, borderRadius: 2, marginTop: 7, background: bar(Math.round(r.part * 100)) }} />}
      </div>
      <span style={{ display: 'flex', justifyContent: 'center' }}><Mark r={r} /></span>
    </div>
  )
}

function Step({ s }: { s: StepLine }) {
  return (
    <div data-testid="reading-step" style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 30, fontSize: 13 }}>
      {s.mark === 'done' ? <Tick /> : s.mark === 'active' ? <Spin size={13} /> : <span style={{ width: 13, display: 'flex', justifyContent: 'center' }}><Dot size={5} /></span>}
      <span style={{ fontSize: 13.5, color: s.mark === 'wait' ? GREY : 'var(--ink)', fontWeight: s.mark === 'active' ? 500 : 400 }}>{s.label}</span>
      {s.mark === 'active' && <span className="ell" style={{ color: GREY }}>Pågår…</span>}
      {s.detail && <span className="ell" style={{ color: GREY }}>{s.detail}</span>}
    </div>
  )
}

/** What the reading read: everything in the upload, or the files it could not read (D52). */
function Read({ s }: { s: Progress }) {
  const r = summary(s)
  return (
    <div data-testid="reading-summary" style={{ display: 'flex', gap: 14, alignItems: 'flex-start', marginTop: 18, padding: '18px 20px', borderRadius: 14, boxShadow: 'inset 0 0 0 1px rgba(0,0,0,.06)' }}>
      {r.unread.length
        ? <span aria-hidden style={{ width: 28, height: 28, flex: 'none', borderRadius: '50%', background: '#F6EEE4', color: '#B89A70', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, fontWeight: 600 }}>!</span>
        : <span aria-hidden style={{ width: 28, height: 28, flex: 'none', borderRadius: '50%', background: 'var(--B-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Tick /></span>}
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: 14.5, fontWeight: 500 }}>{r.unread.length ? 'Kunde inte läsas' : 'Allt i uppladdningen kom med'}</div>
        <div className="num" style={{ fontSize: 13, color: GREY, marginTop: 4 }}>{r.line}</div>
        {r.unread.length > 0 && <div style={{ fontSize: 13, marginTop: 6 }}>{r.unread.join(', ')}</div>}
      </div>
    </div>
  )
}

const shell = { width: '100%', maxWidth: 680, padding: '28px 32px 22px', lineHeight: 'normal' }
const plain = { textDecoration: 'none' }

function Heading({ text, percent }: { text?: string; percent?: number }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
      <h2 data-testid="reading-heading" style={{ margin: 0, fontSize: 18, fontWeight: 500, letterSpacing: '-0.01em' }}>{text}</h2>
      {percent !== undefined && <span className="num" style={{ fontSize: 13, color: GREY }}>{percent} %</span>}
    </div>
  )
}

function ProgressCard({ c, children }: { c: Card; children?: ReactNode }) {
  return (
    <section className="glass" aria-live="polite" data-testid="reading-card" style={shell}>
      <Heading text={c.heading} percent={c.percent} />
      <span style={{ display: 'block', height: 3, borderRadius: 3, marginTop: 14, background: bar(c.percent) }} />
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 18, fontSize: 13, color: GREY }}>
        {c.unpack.done ? <Tick /> : c.paused ? <span style={{ width: 13, display: 'flex', justifyContent: 'center' }}><Dot size={5} /></span> : <Spin size={13} />}
        <span>{c.unpack.text}</span>
      </div>
      <div style={{ marginTop: 8 }}>{c.rows.map(r => <Row key={r.path} r={r} />)}</div>
      <div style={{ marginTop: 14 }}>{c.steps.map(s => <Step key={s.label} s={s} />)}</div>
      {children}
    </section>
  )
}

function StopDialog({ cancel, stop }: { cancel: () => void; stop: () => void }) {
  return (
    <div onClick={cancel} style={{ position: 'fixed', inset: 0, zIndex: 70, background: 'rgba(23,22,43,.28)', backdropFilter: 'blur(4px)', WebkitBackdropFilter: 'blur(4px)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}>
      <div role="alertdialog" aria-modal="true" aria-labelledby="stop-title" aria-describedby="stop-what" data-testid="stop-dialog"
        onClick={e => e.stopPropagation()} onKeyDown={e => { if (e.key === 'Escape') cancel() }}
        style={{ width: '100%', maxWidth: 420, background: '#fff', borderRadius: 18, padding: '26px 26px 22px', lineHeight: 'normal', boxShadow: '0 24px 64px rgba(16,24,40,.22)' }}>
        <div style={{ width: 36, height: 36, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--danger-bg)', color: 'var(--danger)', marginBottom: 16 }}>
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden><rect x="6" y="6" width="12" height="12" rx="2" /></svg>
        </div>
        <h2 id="stop-title" style={{ margin: 0, fontSize: 17, fontWeight: 500 }}>Stoppa läsningen?</h2>
        <p id="stop-what" style={{ margin: '8px 0 0', fontSize: 14, lineHeight: 1.55, color: GREY }}>Ingen kalkyl byggs. Det går inte att ångra.</p>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 22 }}>
          <button className="btn" style={{ height: 38 }} autoFocus onClick={cancel}>Avbryt</button>
          <button style={{ height: 38, padding: '0 18px', border: 0, borderRadius: 999, background: 'var(--danger)', color: '#fff', fontSize: 14, fontWeight: 500, cursor: 'pointer' }} onClick={stop}>Stoppa läsningen</button>
        </div>
      </div>
    </div>
  )
}

/** A reading in the list, or one that is done and listed as a project. */
export type Entry = Pick<Observed, 'id' | 'run_id' | 'reading' | 'listChange'>

export default function ManagedReading({ entry, onOpen }: { entry: Entry; onOpen?: () => void }) {
  const { id, run_id: run, reading, listChange } = entry
  const [shown, show] = useState<Progress>()
  const [offline, setOffline] = useState(false)
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<'cancel' | 'retry'>()
  const [check, setCheck] = useState(0)

  useEffect(() => {
    let live = true
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      let delay = 1000
      try {
        const s = await pollJob(id, run, () => live)
        if (!live) return
        if (s) {
          show(s)
          setOffline(false)
          if (s.state === 'completed' || s.state === 'stopped') delay = 10_000
        }
      } catch {
        if (!live) return
        setOffline(true)
      }
      timer = setTimeout(poll, delay)
    }
    void poll()
    return () => { live = false; clearTimeout(timer) }
  }, [id, run, check, listChange])

  const act = async (action: 'cancel' | 'retry') => {
    setAsking(false)
    setBusy(true)
    const answer = await runAction(id, run, action, '')
    // A lost response is ambiguous. Read the job again before offering another action.
    show(undefined)
    setCheck(n => n + 1)
    setFailed(answer === 202 ? undefined : action)
    setBusy(false)
  }

  const matches = shown?.state === reading.job && shown?.running === reading.running && shown?.reason === reading.reason
  const s = !offline && matches ? shown : undefined
  const phase = phaseOf(reading)
  const waiting = phase === 'verification-queue' || phase === 'verifying' || phase === 'queued'
  const last = shown && (shown.state === 'stopped' && !isPaused(shown) ? stopped(shown).heading : card(shown).heading)
  const end = s?.state === 'stopped' && !isPaused(s) ? stopped(s) : undefined
  const c = s && !end ? card(s) : undefined
  const running = s?.state === 'pending_verification' || s?.state === 'queued' || s?.state === 'reading'
  // until the first reply only a waiting reading has words for its card (D45 b, D49 b); any other draws no card
  const heading = (offline ? last : undefined) ?? (waiting ? 'Packar upp' : undefined)
  return (
    <main data-testid="managed-reading" style={{ width: '100%', padding: end ? '22px 28px 64px' : '40px 24px 80px', display: 'flex', flexDirection: 'column', alignItems: end ? 'flex-start' : 'center', gap: 16, overflowWrap: 'anywhere' }}>
      {end ? (
        <section className="card" aria-live="polite" data-testid="reading-stopped" style={{ width: '100%', maxWidth: 720, padding: 28, lineHeight: 'normal' }}>
          <h2 data-testid="reading-heading" style={{ margin: 0, fontSize: 16, fontWeight: 500 }}>{end.heading}</h2>
          {end.line && <p style={{ margin: '8px 0 0', fontSize: 13.5, lineHeight: 1.6, color: GREY }}>{end.line}</p>}
          {end.rows.length > 0 && <div style={{ marginTop: 8 }}>{end.rows.map(r => <Row key={r.path} r={r} />)}</div>}
          {end.resume && failed === 'retry' && !busy && <p role="alert" style={{ margin: '18px 0 -8px', fontSize: 13.5, color: GREY }}>Läsningen fortsatte inte.</p>}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 18 }}>
            {end.resume && <button className="btnp" disabled={busy} onClick={() => void act('retry')}>Fortsätt läsa</button>}
            {end.upload && <Link className="btnp" style={plain} to="/nytt">Ladda upp igen</Link>}
            <Link className="btn" style={plain} to="/projekt">Till aktiva projekt</Link>
          </div>
        </section>
      ) : c ? (
        <ProgressCard c={c}>
          {c.done && s && <Read s={s} />}
          {c.done && <Link className="btnp" style={{ ...plain, marginTop: 18 }} to={`/p/${id}/oversikt`} onClick={onOpen}>Öppna kalkylen</Link>}
          {s?.own && running && <div style={{ marginTop: 18 }}>
            {failed === 'cancel' && !busy && <p role="alert" style={{ margin: '0 0 10px', fontSize: 13.5, color: GREY }}>Läsningen stoppades inte.</p>}
            <button className="btn" disabled={busy} onClick={() => setAsking(true)}>Stoppa läsningen</button>
          </div>}
        </ProgressCard>
      ) : heading || offline ? (
        <section className="glass" role="status" data-testid="reading-card" style={shell}>
          {heading && <Heading text={heading} />}
          {offline && <p style={{ margin: '8px 0 0', fontSize: 13.5, color: GREY }}>Kontakten bröts.</p>}
        </section>
      ) : null}
      {asking && <StopDialog cancel={() => setAsking(false)} stop={() => void act('cancel')} />}
    </main>
  )
}
