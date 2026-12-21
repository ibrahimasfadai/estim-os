import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { plural } from '../lib/format'
import { refreshProjects } from '../app/readings'
import { useMe } from '../app/me'
import { cancel, closed, Rejected, resume, submit, transfers, type Checked, type Selection, type Submission, type Transfers } from '../app/privateUpload'
import { dropped, takeDropped } from '../app/dropped'
import type { Drop } from '../app/upload'
import DropZone from './DropZone'

function fileList(paths: string[], name?: string) {
  return (
    <section className="glass" style={{ display: 'grid', gap: 10, padding: 18, overflowWrap: 'anywhere' }}>
      <strong>{name && name !== 'Nytt projekt' && `${name} · `}{plural(paths.length, 'fil', 'filer')}</strong>
      <div style={{ display: 'grid', gap: 6, maxHeight: 180, overflowY: 'auto' }}>
        {paths.map((path, i) => <bdi key={i}>{path}</bdi>)}
      </div>
    </section>
  )
}

export default function PrivateUpload() {
  const navigate = useNavigate()
  const firms = useMe(s => s.me?.firms) ?? []
  const [list, setList] = useState<Transfers>()
  const [firm, setFirm] = useState('')
  const [current, setCurrent] = useState<Checked>()
  const [selection, setSelection] = useState<Selection>()
  // a tender dropped on Start, until it is sent or set aside: it waits for a firm, follows the firm picked, and goes when
  // the page is left
  const [held, setHeld] = useState(dropped)
  const [message, setMessage] = useState('')
  const [error, setError] = useState(() => new URLSearchParams(location.search).has('avslutad') ? closed : '')
  const active = useRef<AbortController | null>(null)

  function show(result: Transfers) {
    setList(result)
    setFirm(result.firms.length === 1 ? result.firms[0] : '')
    if (result.firms.length === 1 && held) adopt(held, result.firms[0])
  }

  function adopt(drop: Drop, firm: string) {
    setSelection({ drop, firm, ticket: crypto.randomUUID() })
    setHeld(drop)
  }

  useEffect(() => {
    takeDropped()
    let disposed = false
    transfers().then(result => { if (!disposed) show(result) })
      .catch(() => { if (!disposed) setError('Det gick inte att hämta uppladdningarna. Ladda om sidan.') })
    return () => { disposed = true; active.current?.abort() }
    // runs once: show reads the drop held at the first render, and nothing can adopt it before the list arrives
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function remember(upload: Submission) {
    setCurrent(upload)
    setList(old => old && { ...old, uploads: [upload, ...old.uploads.filter(u => u.tender !== upload.tender)] })
  }

  async function follow(upload: Checked, signal: AbortSignal) {
    if (upload.state === 'open') {
      setCurrent(upload)
      if (upload.uncertain) setError('Det gick inte att bekräfta om underlaget skickades för läsning.')
      return
    }
    remember(upload)
    if (!upload.run_id) return
    setMessage('Öppnar läsningen …')
    const projects = await refreshProjects().catch(() => undefined)
    if (signal.aborted || document.body.hidden || location.pathname !== '/nytt') return
    if (projects?.some(p => p.id === upload.tender && p.run_id === upload.run_id))
      void navigate(`/p/${upload.tender}/oversikt`, { replace: true })
    else setError('Underlaget är inskickat. Det gick inte att öppna läsningen.')
  }

  function clearSelection() {
    setError('')
    setSelection(undefined)
    setHeld(null)
  }

  function back() {
    setCurrent(undefined)
    clearSelection()
  }

  function begin() {
    active.current = new AbortController()
    clearSelection()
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
      if (!signal.aborted) await follow(checked, signal)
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

  async function send() {
    if (active.current || !selection || selection.firm !== (current?.firm ?? firm)) return
    const signal = begin()
    let retry = selection
    try {
      const done = await submit(selection, signal, upload => {
        if (signal.aborted) return
        retry = { ...selection, tender: upload.tender }
        remember(upload)
      }, message => { if (!signal.aborted) setMessage(message) })
      if (!signal.aborted) await follow(done, signal)
    } catch (e) {
      if (signal.aborted) return
      if (e instanceof Rejected) setError(e.message)
      else {
        setError('Uppladdningen avbröts. Du kan fortsätta där den stannade.')
        setSelection(retry)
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
  const readingLink = (item: Submission) => item.run_id
    ? <a className="btn" href={`/p/${item.tender}/oversikt`}>Visa läsning</a>
    : <span>Filerna är kontrollerade och sparade.</span>
  return (
    <main style={{ width: 'min(560px, calc(100% - 48px))', margin: '9vh auto 80px', display: 'grid', gap: 18 }}>
      {current ? <h2 style={{ margin: 0, fontWeight: 500 }}>{title(current)}</h2>
        : list && (list.firms.length ? (
          <label style={{ display: 'grid', gap: 6 }}>Företag
            <select className="in" value={firm} disabled={!!message} onChange={e => { const drop = held; setFirm(e.target.value); clearSelection(); if (drop) adopt(drop, e.target.value) }}>
              <option value="" disabled>Välj företag</option>
              {list.firms.map(id => <option key={id} value={id}>{company(id)}</option>)}
            </select>
          </label>
        ) : <span>Du har inte behörighet att skapa projekt.</span>)}
      {error && <div role="alert" style={{ color: 'var(--danger)' }}>{error}</div>}
      {message && <div role="status">{message}</div>}
      {!current && !selection && held && !!list?.firms.length && fileList(held.files.map(f => f.path), held.name)}
      {current && current.state !== 'open' ? !message && <>
        {readingLink(current)}
        <button className="btn" onClick={back}>Tillbaka till uppladdningar</button>
      </> : <>
        {!message && (current?.uncertain ? (
          <button className="btnp" onClick={() => void check(current)}>Kontrollera status igen</button>
        ) : current?.ready ? <>
          <div role="status">Alla filer är sparade.</div>
          {fileList(current.ready.paths)}
          <button className="btnp" onClick={() => void check(current, current.ready?.versions)}>Skicka för läsning</button>
          <span style={{ color: 'var(--ink-2)' }}>När filerna har kontrollerats ställs läsningen i kö.</span>
        </> : (current || company(firm)) && <>
          {current && !selection && <span>Välj samma mapp eller filer igen. Redan sparade delar skickas inte på nytt.</span>}
          <DropZone key={current?.tender ?? firm} onStart={clearSelection}
            onAccepted={drop => setSelection({ drop, firm: current?.firm ?? firm, tender: current?.tender, ticket: crypto.randomUUID() })} />
          {selection && <>
            {fileList(selection.drop.files.map(f => f.path), selection.drop.name)}
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <button className="btn" onClick={clearSelection}>Avbryt</button>
              <button className="btnp" onClick={() => void send()}>{error ? 'Försök igen' : 'Skicka för läsning'}</button>
            </div>
          </>}
          <span style={{ color: 'var(--ink-2)' }}>Om överföringen bryts kan du fortsätta inom 24 timmar. När filerna har kontrollerats ställs läsningen i kö.</span>
        </>)}
        {current && !message && <button className="btn" onClick={back}>Tillbaka till uppladdningar</button>}
        {current && <button className="btn" disabled={message === 'Avbryter …'} onClick={() => void stop()}>Avbryt uppladdningen</button>}
        {!current && !message && list?.uploads.map(item => (
          <div className="glass" key={item.tender} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: 18 }}>
            <span style={{ overflowWrap: 'anywhere' }}>{title(item)}</span>
            {item.state === 'open' ? <button className="btn" onClick={() => void check(item)}>Fortsätt</button> : readingLink(item)}
          </div>
        ))}
      </>}
    </main>
  )
}
