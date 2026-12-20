import { useEffect, useRef, useState } from 'react'
import { refreshProjects } from '../app/readings'
import { useMe } from '../app/me'
import { cancel, closed, Rejected, resume, submit, transfers, type Selection, type Submission, type Transfers } from '../app/privateUpload'
import DropZone from './DropZone'

const status = {
  pending_verification: 'Filerna är mottagna och väntar på kontroll.',
  sealed: 'Filerna är kontrollerade och sparade.',
  queued: 'Läsningen står i kö.',
  reading: 'Läsningen pågår.',
  stopped: 'Arbetet har stoppats.',
  completed: 'Läsningen är klar.',
}

export default function PrivateUpload() {
  const firms = useMe(s => s.me?.firms) ?? []
  const [list, setList] = useState<Transfers>()
  const [firm, setFirm] = useState('')
  const [current, setCurrent] = useState<Submission & { versions?: string[]; uncertain?: boolean }>()
  const [retry, setRetry] = useState<Selection>()
  const [message, setMessage] = useState('')
  const [error, setError] = useState(() => new URLSearchParams(location.search).has('avslutad') ? closed : '')
  const active = useRef<AbortController | null>(null)

  function show(result: Transfers) {
    setList(result)
    setFirm(result.firms.length === 1 ? result.firms[0] : '')
  }

  useEffect(() => {
    let disposed = false
    transfers().then(result => { if (!disposed) show(result) })
      .catch(() => { if (!disposed) setError('Det gick inte att hämta uppladdningarna. Ladda om sidan.') })
    return () => { disposed = true; active.current?.abort() }
  }, [])

  function remember(upload: Submission) {
    setCurrent(upload)
    if (upload.state !== 'open') void refreshProjects().catch(() => {})
    setList(old => old && { ...old, uploads: [upload, ...old.uploads.filter(u => u.tender !== upload.tender)] })
  }

  function back() {
    setCurrent(undefined)
    setError('')
    setRetry(undefined)
  }

  function begin() {
    active.current = new AbortController()
    setError('')
    setRetry(undefined)
    return active.current.signal
  }

  function finish(signal: AbortSignal) {
    if (signal.aborted) return
    active.current = null
    setMessage('')
  }

  async function check(item: Submission, confirmed?: string[]) {
    if (active.current) return
    const signal = begin()
    setCurrent(item)
    setMessage(confirmed ? 'Skickar filerna för kontroll …' : 'Kontrollerar uppladdningen …')
    try {
      const checked = await resume(item, signal, confirmed)
      if (signal.aborted) return
      if (checked.state === 'open') setCurrent(checked)
      else remember(checked)
    } catch (e) {
      if (signal.aborted) return
      if (e instanceof Rejected) {
        back()
        setError(e.message)
      } else {
        setCurrent({ ...item, uncertain: true })
        setError('Det gick inte att bekräfta uppladdningens status.')
      }
    } finally { finish(signal) }
  }

  async function send(selection: Selection) {
    if (active.current) return
    const signal = begin()
    let retry = selection
    try {
      const done = await submit(selection, signal, upload => {
        if (signal.aborted) return
        retry = { ...selection, tender: upload.tender }
        remember(upload)
      }, message => { if (!signal.aborted) setMessage(message) })
      if (!signal.aborted) remember(done)
    } catch (e) {
      if (signal.aborted) return
      if (e instanceof Rejected) setError(e.message)
      else {
        setError('Uppladdningen avbröts. Du kan fortsätta där den stannade.')
        setRetry(retry)
      }
    } finally { finish(signal) }
  }

  async function stop() {
    if (!current || message === 'Avbryter …') return
    active.current?.abort()
    const signal = begin()
    setMessage('Avbryter …')
    try {
      await cancel(current.tender, signal)
      if (signal.aborted) return
      back()
      setList(old => old && { ...old, uploads: old.uploads.filter(u => u.tender !== current.tender) })
    } catch {
      if (signal.aborted) return
      setCurrent({ ...current, uncertain: true })
      setError('Det gick inte att bekräfta avbrottet.')
    } finally { finish(signal) }
  }

  const company = (id: string) => {
    const name = firms.find(f => f.id === id)?.name
    return firms.some(f => f.id !== id && f.name === name) ? `${name} · ${id.slice(0, 8)}` : name
  }
  const title = (s: Submission) => `${company(s.firm)} · ${s.name} · ${s.tender.slice(0, 8)}`
  return (
    <main style={{ width: 'min(560px, calc(100% - 48px))', margin: '9vh auto 80px', display: 'grid', gap: 18 }}>
      {current ? <h2 style={{ margin: 0, fontWeight: 500 }}>{title(current)}</h2>
        : list && (list.firms.length ? (
          <label style={{ display: 'grid', gap: 6 }}>Företag
            <select className="in" value={firm} disabled={!!message} onChange={e => { setFirm(e.target.value); setRetry(undefined); setError('') }}>
              <option value="" disabled>Välj företag</option>
              {list.firms.map(id => <option key={id} value={id}>{company(id)}</option>)}
            </select>
          </label>
        ) : <span>Du har inte behörighet att skapa projekt.</span>)}
      {error && <div role="alert" style={{ color: 'var(--danger)' }}>{error}</div>}
      {message && <div role="status">{message}</div>}
      {current && current.state !== 'open' ? <>
        <div role="status">{status[current.state]}</div>
        {current.run_id && <a className="btnp" href={`/p/${current.tender}/oversikt`}>Följ läsningen</a>}
        <button className="btnp" onClick={back}>Nytt underlag</button>
      </> : <>
        {!message && (current?.uncertain ? (
          <button className="btnp" onClick={() => void check(current)}>Kontrollera status igen</button>
        ) : current?.versions ? <>
          <div role="status">Alla filer är sparade. Underlaget har inte skickats för läsning.</div>
          <button className="btnp" onClick={() => void check(current, current.versions)}>Skicka för läsning</button>
          <span style={{ color: 'var(--ink-2)' }}>När filerna har kontrollerats ställs läsningen i kö.</span>
        </> : (current || firm) && <>
          {current && <span>Välj samma mapp eller filer igen. Redan sparade delar skickas inte på nytt.</span>}
          {retry && <button className="btnp" onClick={() => void send(retry)}>Försök igen</button>}
          <DropZone key={current?.tender ?? firm} onAccepted={drop => void send({ drop, firm: current?.firm ?? firm, tender: current?.tender, ticket: crypto.randomUUID() })} />
          <span style={{ color: 'var(--ink-2)' }}>Du kan fortsätta i 24 timmar. När filerna har kontrollerats ställs läsningen i kö.</span>
        </>)}
        {current && !message && <button className="btn" onClick={back}>Tillbaka till uppladdningar</button>}
        {current && <button className="btn" disabled={message === 'Avbryter …'} onClick={() => void stop()}>Avbryt uppladdningen</button>}
        {!current && !message && list?.uploads.map(item => (
          <div className="glass" key={item.tender} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: 18 }}>
            <span style={{ overflowWrap: 'anywhere' }}>{title(item)}</span>
            {item.run_id ? <a className="btn" href={`/p/${item.tender}/oversikt`}>Visa läsning</a>
              : item.state !== 'open' ? <span>{status[item.state]}</span>
              : <button className="btn" onClick={() => void check(item)}>Fortsätt</button>}
          </div>
        ))}
      </>}
    </main>
  )
}
