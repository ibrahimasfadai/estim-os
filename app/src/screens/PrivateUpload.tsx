// Nytt projekt with the backend. "Läs underlaget" hashes and sends the dropped tender and starts its reading. A tender
// dropped on Start arrives chosen. An upload whose files are not all sent is a row of the list and continues here at
// /nytt/<tender>.
import { useEffect, useEffectEvent, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { plural } from '../lib/format'
import { refreshProjects } from '../app/readings'
import { useUploadFirms } from '../app/me'
import { baseName, kindOf, type Drop } from '../app/upload'
import { check, GONE, lacks, open, percent, progressOf, Refused, seal, send, waiting, type Sending, type Upload } from '../app/privateUpload'
import { dropped, takeDropped } from '../app/dropped'
import DropZone from './DropZone'

type View =
  | { at: 'pick'; drop?: Drop; note?: string }
  | { at: 'send'; sending: Sending; stop?: 'broken' | 'unconfirmed' }
  | { at: 'resume'; upload: Upload; drop?: Drop; note?: string }
  | { at: 'lost' }
  | { at: 'wait' }
/** What "Läs underlaget" sends: the drop, the firm it goes to, the ticket that opens it once, the tender once open. */
interface Work { drop: Drop; firm: string; ticket: string; tender?: string }

const byPath = (d: Drop): Drop => ({ ...d, files: d.files.toSorted((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0)) })
const COLUMN = { padding: '12vh 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' } as const
const ICON = {
  doc: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5',
  drw: 'M4 4h16v16H4zM4 13h8V4M12 9h3M12 13v7',
  lst: 'M5 4h14v16H5zM5 9h14M5 14h14M10 4v16',
}
const iconOf = (kind: string) => (kind === 'Excel' ? ICON.lst : kind === 'Ritning' ? ICON.drw : ICON.doc)
const ring = { width: 14, height: 14, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.6px rgba(23,22,43,.12)', borderTop: '1.6px solid var(--ink)' }

export default function PrivateUpload({ tender }: { tender?: string }) {
  const navigate = useNavigate()
  const firms = useUploadFirms()
  const [firm, setFirm] = useState(firms.length === 1 ? firms[0].id : '')
  const [more, setMore] = useState(false)
  const [view, setView] = useState<View>(() => {
    if (tender) return { at: 'wait' }
    const held = dropped()
    return { at: 'pick', drop: held ? byPath(held) : undefined, note: new URLSearchParams(location.search).has('avslutad') ? GONE : undefined }
  })
  const work = useRef<Work>(undefined)
  const active = useRef<AbortController>(undefined)

  function run(task: (signal: AbortSignal) => Promise<void>) {
    if (active.current && !active.current.signal.aborted) return
    const controller = new AbortController()
    active.current = controller
    void task(controller.signal).finally(() => { if (active.current === controller) active.current = undefined })
  }

  async function opened(id: string, signal: AbortSignal) {
    await refreshProjects().catch(() => undefined)
    if (!signal.aborted) void navigate(`/p/${id}/oversikt`, { replace: true })
  }

  async function load(id: string, signal: AbortSignal, note?: string) {
    try {
      const upload = await check(id, signal)
      if (upload.state !== 'open' && upload.run_id) return opened(id, signal)
      if (signal.aborted) return
      // a check after a break keeps the files this page still holds
      const drop = !note && work.current?.tender === id && work.current.drop.files.length ? work.current.drop : undefined
      setView(upload.state !== 'open' ? { at: 'send', sending: { files: progressOf(upload), at: 0 }, stop: 'unconfirmed' }
        : { at: 'resume', upload, drop, note: note ?? (drop && lacks(upload, drop)) ?? undefined })
    } catch (e) {
      if (!signal.aborted) setView(e instanceof Refused ? { at: 'pick', note: e.message } : { at: 'lost' })
    }
  }

  async function go(signal: AbortSignal) {
    const w = work.current!
    let last: Sending | undefined
    const track = (s: Sending) => { last = s; if (!signal.aborted) setView({ at: 'send', sending: s }) }
    try {
      let upload: Upload
      if (w.tender) upload = await check(w.tender, signal)
      else {
        track({ files: waiting(w.drop), at: 0 })
        upload = await open(w.firm, w.ticket, w.drop, signal)
        w.tender = upload.tender
        void refreshProjects().catch(() => {})
      }
      if (upload.state === 'open') {
        await send(upload, w.drop, signal, track)
        if (await seal(upload, signal)) return opened(upload.tender, signal)
      } else if (upload.run_id) return opened(upload.tender, signal)
      if (!signal.aborted) setView({ at: 'send', sending: last ?? { files: progressOf(upload), at: 0 }, stop: 'unconfirmed' })
    } catch (e) {
      if (signal.aborted) return
      if (!(e instanceof Refused)) return setView(last ? { at: 'send', sending: last, stop: 'broken' } : { at: 'lost' })
      if (w.tender && e.message !== GONE) return load(w.tender, signal, e.message)
      work.current = undefined
      setView({ at: 'pick', note: e.message })
    }
  }

  const arrive = useEffectEvent(() => { if (tender) run((signal) => load(tender, signal)) })
  useEffect(() => arrive(), [])
  useEffect(() => { takeDropped() }, [])
  useEffect(() => () => active.current?.abort(), [])
  // the progress card opens at its heading, wherever the files card was scrolled to
  useEffect(() => { if (view.at === 'send') window.scrollTo(0, 0) }, [view.at])

  const recheck = () => {
    const id = work.current?.tender ?? tender
    if (id) run((signal) => load(id, signal))
  }
  // a new drop clears the last one first, so one that finds nothing leaves no earlier tender ready to send
  const clear = () => {
    setMore(false)
    setView((v) => v.at === 'resume' ? { at: 'resume', upload: v.upload } : { at: 'pick' })
  }
  const pick = (d: Drop) => {
    setMore(false)
    setView((v) => v.at === 'resume' ? { ...v, drop: byPath(d), note: lacks(v.upload, d) ?? undefined } : { at: 'pick', drop: byPath(d) })
  }

  if (view.at === 'wait') return null
  if (view.at === 'send') return <Progress sending={view.sending} stop={view.stop} onBroken={() => run(go)} onUnconfirmed={recheck} />
  if (view.at === 'lost') return (
    <div style={COLUMN}>
      <div style={{ width: '100%', maxWidth: 560, display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 16 }}>
        <Note>Kontakten bröts.</Note>
        <button className="btnp" onClick={recheck} style={{ height: 40, padding: '0 20px' }}>Kontrollera igen</button>
      </div>
    </div>
  )

  const read = <button className="btnp" disabled={view.at === 'pick' && !firm} style={{ marginTop: 22, height: 40, padding: '0 20px' }} onClick={() => {
    work.current = view.at === 'pick'
      ? { drop: view.drop!, firm, ticket: crypto.randomUUID() }
      : { drop: view.drop ?? { files: [], name: view.upload.name }, firm: view.upload.firm, ticket: '', tender: view.upload.tender }
    run(go)
  }}>Läs underlaget</button>

  const rest = view.at === 'resume' ? progressOf(view.upload).some((f) => f.stored < f.parts) : true
  return (
    <div style={COLUMN}>
      <div style={{ width: '100%', maxWidth: 560, display: 'flex', flexDirection: 'column', gap: 16 }}>
        {rest && <DropZone onStart={clear} onAccepted={pick} />}
        {view.note && <Note>{view.note}</Note>}
        {view.at === 'pick' && view.drop && (
          <section className="glass" style={{ padding: '22px 26px 24px' }}>
            <div style={{ fontSize: 13, color: 'var(--ink-2)' }}>{plural(view.drop.files.length, 'fil', 'filer')}</div>
            <div style={{ marginTop: 6 }}>
              <Folded more={more} onMore={() => setMore(!more)} rows={view.drop.files.map(({ path }) => (
                <div key={path} style={{ display: 'flex', alignItems: 'center', gap: 12, minHeight: 44, borderBottom: '1px solid var(--row)' }}>
                  <span className="ell" style={{ flex: 1, minWidth: 0, fontSize: 13.5 }}>{baseName(path)}</span>
                  <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{kindOf(path)}</span>
                  <button className="b" aria-label={`Ta bort ${baseName(path)}`} style={{ width: 28, height: 28, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--ink-2)', flex: 'none' }}
                    onClick={() => setView((v) => {
                      if (v.at !== 'pick' || !v.drop) return v
                      const files = v.drop.files.filter((f) => f.path !== path)
                      return { at: 'pick', drop: files.length ? { ...v.drop, files } : undefined }
                    })}>
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
                  </button>
                </div>
              ))} />
            </div>
            {firms.length > 1 && (
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 22, fontSize: 13, color: 'var(--ink-2)' }}>Bolag
                <select className="in" value={firm} onChange={(e) => setFirm(e.target.value)} style={{ height: 36, borderRadius: 999, padding: '0 12px', fontSize: 14 }}>
                  <option value="" disabled>Välj bolag</option>
                  {firms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                </select>
              </label>
            )}
            {read}
          </section>
        )}
        {view.at === 'resume' && (
          <Saved upload={view.upload} more={more} onMore={() => setMore(!more)}>{(!rest || (view.drop && !view.note)) && read}</Saved>
        )}
      </div>
    </div>
  )
}

/** The first five rows, then a toggle to the rest (map §5, U1b and U1c). */
function Folded({ rows, more, onMore }: { rows: ReactNode[]; more: boolean; onMore: () => void }) {
  return (
    <>
      {more ? rows : rows.slice(0, 5)}
      {rows.length > 5 && (
        <button className="b" onClick={onMore} style={{ fontSize: 13, color: 'var(--ink-2)', minHeight: 40 }}>
          {more ? 'Visa färre' : `${plural(rows.length - 5, 'fil', 'filer')} till`}
        </button>
      )}
    </>
  )
}

/** An upload whose files are not all sent, reopened: each saved file checked and each missing one dimmed (D28 a),
 * folded as a new pick is. */
export function Saved({ upload, more, onMore, children }: { upload: Upload; more: boolean; onMore: () => void; children?: ReactNode }) {
  return (
    <section className="glass" style={{ padding: '22px 26px 24px' }}>
      <div style={{ fontSize: 13, color: 'var(--ink-2)' }}>{plural(upload.files.length, 'fil', 'filer')}</div>
      <div style={{ marginTop: 6 }}>
        <Folded more={more} onMore={onMore} rows={progressOf(upload).map((f) => <Row key={f.path} path={f.path} state={f.stored === f.parts ? 'done' : 'waiting'} />)} />
      </div>
      {children}
    </section>
  )
}

/** The send, file by file: the heading and percent, a 3 px bar, and a row per file, as the reading's progress card. */
function Progress({ sending, stop, onBroken, onUnconfirmed }: { sending: Sending; stop?: 'broken' | 'unconfirmed'; onBroken: () => void; onUnconfirmed: () => void }) {
  const p = percent(sending)
  const done = sending.files.filter((f) => f.stored === f.parts).length
  return (
    <div style={{ padding: '40px 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' }}>
      <section className="glass" aria-live="polite" style={{ width: '100%', maxWidth: 680, padding: '28px 32px 22px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 500, letterSpacing: '-0.01em' }}>Laddar upp fil {Math.min(sending.files.length, done + 1)} av {sending.files.length}</h2>
          <span className="num" style={{ fontSize: 13, color: 'var(--ink-2)' }}>{p} %</span>
        </div>
        <span style={{ display: 'block', height: 3, borderRadius: 3, marginTop: 14, background: `linear-gradient(90deg,var(--ink) ${p}%,rgba(23,22,43,.08) ${p}%)`, transition: 'background .2s' }} />
        {stop && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 16, marginTop: 18 }}>
            <Note>{stop === 'broken' ? 'Uppladdningen avbröts.' : 'Läsningen kunde inte bekräftas.'}</Note>
            <button className="btnp" onClick={stop === 'broken' ? onBroken : onUnconfirmed} style={{ height: 40, padding: '0 20px' }}>{stop === 'broken' ? 'Fortsätt' : 'Kontrollera igen'}</button>
          </div>
        )}
        <div style={{ marginTop: 8 }}>
          {sending.files.map((f, i) => (
            <Row key={f.path} path={f.path} state={f.stored === f.parts ? 'done' : i === sending.at && !stop ? 'active' : 'waiting'} fill={f.stored / f.parts} />
          ))}
        </div>
      </section>
    </div>
  )
}

/** A file waiting (dimmed, grey dot), being sent (bold, its own bar, spinner) or stored (check). */
function Row({ path, state, fill = 0 }: { path: string; state: 'waiting' | 'active' | 'done'; fill?: number }) {
  const kind = kindOf(path)
  const t = Math.round(fill * 100)
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '20px minmax(0,1fr) 22px', gap: 14, alignItems: 'center', padding: '11px 0', borderBottom: '1px solid var(--row)', transition: 'opacity .3s', opacity: state === 'waiting' ? 0.55 : 1 }}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--ink-2)" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={iconOf(kind)} /></svg>
      <div style={{ minWidth: 0 }}>
        <div className="ell" style={{ fontSize: 14, fontWeight: state === 'active' ? 500 : undefined }}>{baseName(path)}</div>
        <div className="ell num" style={{ fontSize: 12.5, color: 'var(--ink-2)', marginTop: 2 }}>{kind}</div>
        {state === 'active' && <span style={{ display: 'block', height: 2, borderRadius: 2, marginTop: 7, background: `linear-gradient(90deg,var(--ink) ${t}%,rgba(23,22,43,.08) ${t}%)` }} />}
      </div>
      <span style={{ display: 'flex', justifyContent: 'center' }}>
        {state === 'done' ? (
          <span style={{ width: 20, height: 20, borderRadius: '50%', background: 'var(--B-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="var(--B-fg)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg>
          </span>
        ) : state === 'active' ? <span className="spin" style={ring} /> : <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'rgba(23,22,43,.18)' }} />}
      </span>
    </div>
  )
}

/** One line on what stopped the upload, after an amber half dot. */
function Note({ children }: { children: ReactNode }) {
  return (
    <div role="alert" style={{ display: 'flex', alignItems: 'flex-start', gap: 8, fontSize: 13, lineHeight: 1.5, overflowWrap: 'anywhere' }}>
      <span aria-hidden style={{ width: 9, height: 9, marginTop: 5, flex: 'none', borderRadius: '50%', boxShadow: 'inset 0 0 0 1.5px var(--box-spbd)', background: 'linear-gradient(90deg,var(--box-spbd) 50%,transparent 50%)' }} />
      {children}
    </div>
  )
}
