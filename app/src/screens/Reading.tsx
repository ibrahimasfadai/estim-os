// Owner: U1. The wait screen of a project being uploaded or read: the steps that are done stand as a record in the past
// tense, one line under them says what happens now or how the reading ended, with how long it has run, and the file
// check follows once the files are read in. An upload says the percent of it sent; a reading has no percent and no time
// left. Everything but an upload in progress is read again from the API after a reload.
import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { Ban, Check, ChevronDown, ChevronUp, Copy, FileText, FileX, Image, Pause, Sheet, WifiOff, X } from 'lucide-react'
import { runAction } from '../projects'
import { PHASE, actionReply, elapsed, fileRows, filesLine, phaseOf, readingNote, reconcileAction, runState, uploadPhase, view, type FileRow, type Phase, type ReadingAction, type RunStatus, type View } from '../app/reading'
import { pollReading, refreshProjects, send, starts, useReadings } from '../app/readings'
import { currentPreview, type Preview } from '../app/preview'
import { ReadingPreview } from './ReadingPreview'
import { fmtNum } from '../lib/format'

const POLL = 1000
const RETRIES = 'estim-reading-retries'
const SHOW = 8
const PAD = 'clamp(16px, 4vw, 28px)'

export default function Reading({ slug }: { slug: string }) {
  const nav = useNavigate()
  const sending = useReadings((s) => s.sending[slug])
  const entry = useReadings((s) => s.list.find((r) => r.id === slug))
  const status = entry?.status
  const [shown, setShown] = useState<{ data: Preview; start: number }>()
  const preview = shown && shown.data.slug === slug && status && (!status.attempt || status.attempt === shown.data.attempt)
    && shown.start === starts(status) ? shown.data : undefined
  // how far the server's clock is ahead of this browser's, which a step's start is on: the most any status told, as an
  // answer's time on its way only makes it seem less, so the clock never goes back
  const [skew, setSkew] = useState(-Infinity)
  const [offline, setOffline] = useState(false)
  const [action, setAction] = useState<ReadingAction>()
  const busy = !!action && !action.checked
  const run = entry?.run_id
  const running = entry?.reading.running
  const follow = !status || running

  // A retry can happen under the same run id. Restart when the list invalidates a stopped status,
  // even if the next attempt has itself ended before we return to this tab.
  useEffect(() => {
    if (!run) return
    let live = true
    let previous: Preview | undefined
    let timer: ReturnType<typeof setTimeout> | undefined
    const tick = async () => {
      let again = true
      try {
        const s = await pollReading(slug, run, () => live, busy ? undefined : previous?.version ?? 'latest')
        if (!live) return
        if (s) {
          previous = busy ? undefined : currentPreview(slug, run, s, previous)
          setShown(previous && { data: previous, start: starts(s) })
          const told = Date.parse(s.now) - Date.now()
          setSkew((was) => Math.max(was, told))
          const phase = phaseOf(runState(s))
          if (phase === 'done') { await refreshProjects(); again = false } else again = busy || phase === 'reading' || phase === 'gone'
          if (!live) return
          setOffline(false)
          if (action) setAction((current) => current === action ? reconcileAction(action, s) : current)
        }
      } catch {
        // Keep the last known step. Only a fresh reply can vouch for live progress or a preview.
        previous = undefined
        if (live) { setShown(undefined); setOffline(true) }
      }
      if (live && again) timer = setTimeout(tick, POLL)
    }
    void tick()
    return () => { live = false; clearTimeout(timer) }
  }, [slug, run, busy, follow, action])

  // Focus can arrive while a different tab is still starting its retry. Check again when the API accepts it.
  useEffect(() => {
    if (!run || running || busy) return
    const refresh = () => { void refreshProjects().catch(() => {}) }
    const channel = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel(RETRIES) : undefined
    channel?.addEventListener('message', refresh)
    window.addEventListener('focus', refresh)
    return () => { channel?.close(); window.removeEventListener('focus', refresh) }
  }, [run, running, busy])

  // An upload in progress lives only in this tab: the browser asks before the tab is closed.
  const uploading = !!sending && sending.failed === null
  useEffect(() => {
    if (!uploading) return
    const stay = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', stay)
    return () => window.removeEventListener('beforeunload', stay)
  }, [uploading])

  const read = status?.run_id === run && status ? view(status)
    : entry ? view({ run_id: entry.run_id, running: entry.reading.running, files: null, events: entry.reading.end ? [entry.reading.end] : [] })
      : null
  const v: View | null = sending ? uploadView(sending.drop.files.length, sending.failed, sending.sent)
    : read && action?.checked && action.act === 'retry' && action.answer === 503 && read.phase !== 'reading' ? { ...read, phase: 'failed', title: PHASE.failed.title, note: PHASE.failed.note }
      : read
  if (!v) return null
  const p = PHASE[v.phase]
  const act = entry?.role === 'viewer' || v.phase === 'upload-failed' && sending?.failed === 413 ? null : p.act

  const onAct = async () => {
    if (act === 'upload') return void send(slug, (s) => nav(`/p/${s}/oversikt`, { replace: true }))
    if (!run || !act || !status?.attempt || busy || offline) return
    setShown(undefined)
    const request = { act, attempt: status.attempt }
    setAction(request)
    const answer = await runAction(slug, run, act, request.attempt)
    setAction(actionReply(request, answer, Date.now()))
    if (act === 'retry' && answer === 202 && typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel(RETRIES)
      channel.postMessage(null)
      channel.close()
    }
  }

  return (
    <div data-testid="reading" style={{ padding: `24px ${PAD} 80px`, width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16 }}>
      <section className="card" style={{ width: '100%', maxWidth: 700, padding: `24px ${PAD}` }}>
        {v.record.length > 0 && (
          <ol data-testid="reading-record" aria-label="Klart" style={{ listStyle: 'none', margin: '0 0 14px', padding: 0, display: 'flex', flexDirection: 'column', gap: 2 }}>
            {v.record.map((r) => (
              <li key={r} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, fontSize: 14, lineHeight: '22px', color: 'var(--ink-2)', animation: 'fadeIn .3s ease both' }}>
                <span style={{ height: 22, display: 'flex', alignItems: 'center', flex: 'none' }}><Check size={14} strokeWidth={2.2} color="var(--B-fg)" /></span>{r}
              </li>
            ))}
          </ol>
        )}
        <div aria-live="polite">
          {offline && <div style={{ margin: '0 0 4px 34px', fontSize: 13, color: 'var(--ink-2)' }}>Senast kända läge</div>}
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
            {offline ? <WifiOff size={22} style={{ marginTop: 3, color: 'var(--A-fg)', flex: 'none' }} /> : <PhaseMark phase={v.phase} />}
            <h2 data-testid="reading-now" style={{ margin: 0, fontSize: 19, lineHeight: '28px', fontWeight: 500, letterSpacing: '-0.01em', color: 'var(--ink)' }}>{v.title}</h2>
            {!offline && v.since && Number.isFinite(skew) && <Elapsed start={Date.parse(v.since) - skew} />}
          </div>
          {!offline && v.side.length > 0 && (
            <ul data-testid="reading-side" style={{ listStyle: 'none', margin: '10px 0 0 34px', padding: 0, display: 'flex', flexDirection: 'column', gap: 4 }}>
              {v.side.map((s, i) => (
                <li key={i} data-state={s.state} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, fontSize: 14, lineHeight: '22px', color: s.state === 'done' ? 'var(--ink-2)' : 'var(--ink)' }}>
                  <span style={{ height: 22, width: 14, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}>
                    {s.state === 'done' ? <Check size={14} strokeWidth={2.2} color="var(--B-fg)" /> : s.state === 'stopped' ? <X size={13} strokeWidth={2} color="var(--ink-2)" /> : <Spinner size={12} />}
                  </span>{s.text}
                </li>
              ))}
            </ul>
          )}
          <p data-testid="reading-note" style={{ margin: '8px 0 0 34px', fontSize: 14, lineHeight: 1.5, color: 'var(--ink-2)' }}>
            {v.phase === 'upload-failed' && sending?.failed === 413 ? 'Underlaget är för stort för att laddas upp. Inget är sparat.' : readingNote(v.note, offline, action?.act === act ? action : undefined)}
          </p>
        </div>
        {act && (
          <div style={{ margin: '18px 0 0 34px' }}>
            <button data-testid={`reading-${act}`} className={act === 'cancel' ? 'btn' : 'btnp'}
              disabled={busy || offline || (act !== 'upload' && !status?.attempt)} onClick={() => void onAct()}>{p.actText}</button>
          </div>
        )}
      </section>
      {!offline && !busy && v.phase === 'reading' && entry?.reading.running && !entry.reading.end && preview && preview.run_id === run &&
        <ReadingPreview key={preview.attempt} preview={preview} />}
      {entry?.files && <FileCheck files={entry.files} />}
    </div>
  )
}

/** "Laddar upp 3 filer, 42 %" */
function uploadView(files: number, failed: number | null, sent: number): View {
  const phase = uploadPhase(failed)
  return { phase, title: phase === 'uploading' ? `Laddar upp ${fmtNum(files)} ${files === 1 ? 'fil' : 'filer'}, ${fmtNum(sent)}\u00a0%` : PHASE[phase].title, note: PHASE[phase].note, side: [], record: [], since: null }
}

/** How long what happens now has run, from its start on this browser's clock, moving each second so the screen never
 * stands still. */
function Elapsed({ start }: { start: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return <span data-testid="reading-elapsed" role="timer" className="num" style={{ marginLeft: 'auto', flex: 'none', fontSize: 14, lineHeight: '28px', color: 'var(--ink-2)' }}>{elapsed(now - start)}</span>
}

function Spinner({ size = 16 }: { size?: number }) {
  return <span className="spin" aria-hidden style={{ width: size, height: size, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.6px rgba(23,22,43,.12)', borderTop: '1.6px solid var(--ink)', flex: 'none' }} />
}

/** Beside the line: a spinner while something happens, a mark for how it ended. */
function PhaseMark({ phase }: { phase: Phase }) {
  const box = (bg: string, child: ReactNode) => <span style={{ width: 22, height: 28, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><span style={{ width: 22, height: 22, borderRadius: '50%', background: bg, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{child}</span></span>
  switch (phase) {
    case 'uploading': case 'reading': return <span style={{ width: 22, height: 28, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }}><Spinner /></span>
    case 'done': return box('var(--B-bg)', <Check size={13} strokeWidth={2.4} color="var(--B-fg)" />)
    case 'paused': case 'down': return box('var(--A-bg)', <Pause size={11} strokeWidth={2.4} color="var(--A-fg)" />)
    case 'refused': return box('var(--danger-bg)', <Ban size={12} strokeWidth={2.2} color="var(--danger)" />)
    default: return box('var(--chip)', <X size={12} strokeWidth={2.4} color="var(--ink-2)" />)
  }
}

const KIND_ICON = { pdf: FileText, docx: FileText, xlsx: Sheet, csv: Sheet, image: Image, duplicate: Copy, unread: FileX } as const

export function FileCheck({ files, title = 'Filerna' }: { files: RunStatus['files'] & object; title?: string }) {
  const [more, setMore] = useState(false)
  const rows = fileRows(files)
  const shown = more ? rows : rows.slice(0, SHOW)
  return (
    <section data-testid="file-check" className="card" style={{ width: '100%', maxWidth: 700, padding: `22px ${PAD} 18px`, animation: 'fadeIn .3s ease both' }}>
      <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 500 }}>{title}</h3>
      <div className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', marginTop: 3, whiteSpace: 'normal' }}>{filesLine(files)}</div>
      <div style={{ marginTop: 8 }}>
        {shown.map((r, i) => <FileLine key={`${i}:${r.name}`} r={r} />)}
        {rows.length > SHOW && (
          <button data-testid="file-check-more" className="btn" aria-expanded={more} onClick={() => setMore(!more)} style={{ marginTop: 14, height: 36, fontSize: 13.5 }}>
            {more ? 'Visa färre' : `Visa ${fmtNum(rows.length - SHOW)} ${rows.length - SHOW === 1 ? 'fil' : 'filer'} till`}
            {more ? <ChevronUp size={15} strokeWidth={1.8} /> : <ChevronDown size={15} strokeWidth={1.8} />}
          </button>
        )}
      </div>
    </section>
  )
}

/** A file of the check. A file that is not read looks like every other file, so that on a stopped screen it does not
 * read as the cause; its line says why and what to do. The name wraps rather than being cut, its folder quieter. */
function FileLine({ r }: { r: FileRow }) {
  const I = KIND_ICON[r.kind]
  return (
    <div data-testid="file-row" data-kind={r.kind} style={{ display: 'flex', alignItems: 'flex-start', gap: 12, padding: '10px 0', borderBottom: '1px solid var(--row)' }}>
      <I size={17} strokeWidth={1.6} color="var(--ink-2)" style={{ flex: 'none', marginTop: 2 }} />
      <div style={{ minWidth: 0, flex: 1 }}>
        <div style={{ fontSize: 14, color: 'var(--ink)', overflowWrap: 'anywhere' }}>{r.folder && <span style={{ color: 'var(--ink-2)' }}>{r.folder}/</span>}{r.file}</div>
        <div style={{ fontSize: 13, lineHeight: 1.45, color: 'var(--ink-2)', marginTop: 2 }}>{r.text}</div>
      </div>
    </div>
  )
}
