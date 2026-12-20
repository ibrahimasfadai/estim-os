import { useEffect, useRef, useState } from 'react'
import { useMe } from '../app/me'
import { cancel, submit, transfers, type Selection, type Submission, type Transfers } from '../app/privateUpload'
import DropZone from './DropZone'

export default function PrivateUpload() {
  const firms = useMe(s => s.me?.firms) ?? []
  const [list, setList] = useState<Transfers>()
  const [firm, setFirm] = useState('')
  const [current, setCurrent] = useState<Submission>()
  const [retry, setRetry] = useState<Selection>()
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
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

  async function send(selection: Selection) {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    setError('')
    setRetry(undefined)
    let resume = selection
    try {
      const done = await submit(selection, controller.signal, upload => {
        resume = { ...selection, tender: upload.tender }
        setCurrent(upload)
      }, setMessage)
      setCurrent(done)
      setList(old => old && { ...old, uploads: [done, ...old.uploads.filter(u => u.tender !== done.tender)] })
    } catch (e) {
      if (controller.signal.aborted) return
      if (e instanceof Error && e.message === 'different files') setError('Välj samma filer som när du började.')
      else if (e instanceof Error && e.message === 'invalid files') setError('Ta bort tomma filer och dubbletter.')
      else {
        setError('Uppladdningen avbröts. Du kan fortsätta där den stannade.')
        setRetry(resume)
      }
    } finally {
      if (active.current === controller) {
        active.current = null
        setMessage('')
      }
    }
  }

  async function stop() {
    if (!current) return
    active.current?.abort()
    active.current = null
    setRetry(undefined)
    setMessage('Avbryter …')
    try {
      await cancel(current.tender)
      setCurrent(undefined)
      setError('')
      setList(old => old && { ...old, uploads: old.uploads.filter(u => u.tender !== current.tender) })
    } catch { setError('Det gick inte att bekräfta avbrottet. Ladda om sidan.') }
    finally { setMessage('') }
  }

  const company = (id: string) => {
    const name = firms.find(f => f.id === id)?.name
    return firms.some(f => f.id !== id && f.name === name) ? `${name} · ${id.slice(0, 8)}` : name
  }
  return (
    <main style={{ width: 'min(560px, calc(100% - 48px))', margin: '9vh auto 80px', display: 'grid', gap: 18 }}>
      {current ? <h2 style={{ margin: 0, fontWeight: 500 }}>{company(current.firm)} · {current.name}</h2>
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
      {current?.state === 'sealed' ? <>
        <div role="status">Filerna är kontrollerade och sparade.</div>
        <span>Ingen läsning har startat.</span>
        <button className="btnp" onClick={() => setCurrent(undefined)}>Nytt underlag</button>
      </> : <>
        {!message && (current || firm) && <>
          {current && <span>Välj samma mapp eller filer igen. Redan sparade delar skickas inte på nytt.</span>}
          {retry && <button className="btnp" onClick={() => void send(retry)}>Försök igen</button>}
          <DropZone onAccepted={drop => void send({ drop, firm: current?.firm ?? firm, tender: current?.tender, ticket: crypto.randomUUID() })} />
          <span style={{ color: 'var(--ink-2)' }}>Du kan fortsätta i 24 timmar. Uppladdningen startar ingen läsning.</span>
        </>}
        {current && <button className="btn" disabled={message === 'Avbryter …'} onClick={() => void stop()}>Avbryt uppladdningen</button>}
        {!current && !message && list?.uploads.map(item => (
          <div className="glass" key={item.tender} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: 18 }}>
            <span style={{ overflowWrap: 'anywhere' }}>{company(item.firm)} · {item.name}</span>
            {item.state === 'sealed' ? <span>Sparat</span>
              : <button className="btn" onClick={() => { setCurrent(item); setError(''); setRetry(undefined) }}>Fortsätt</button>}
          </div>
        ))}
      </>}
    </main>
  )
}
