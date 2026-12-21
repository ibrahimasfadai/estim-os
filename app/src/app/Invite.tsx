import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Copy, UserPlus, X } from 'lucide-react'
import { API, api } from '../projects'
import { useMe, type Firm } from './me'

export default function Invite() {
  const firms = useMe((s) => s.me?.firms)?.filter((f) => f.role === 'admin')
  const [open, setOpen] = useState(false)
  if (!firms?.length) return null
  return <>
    <button className="btn" aria-haspopup="dialog" onClick={() => setOpen(true)}>
      <UserPlus size={16} strokeWidth={1.6} />Bjud in kollega
    </button>
    {open && <Invitation firms={firms} close={() => setOpen(false)} />}
  </>
}

const problem: Record<number, string> = {
  400: 'Kontrollera e-postadressen.',
  409: 'Personen är redan medlem i företaget.',
  422: 'Kontrollera e-postadressen. Kontot måste vara upplagt, aktivt och verifierat.',
}
const label = { display: 'grid', gap: 6, fontSize: 14, fontWeight: 500 }
const note = { margin: 0, fontSize: 14, lineHeight: 1.5, color: 'var(--ink-2)' }

function Invitation({ firms, close }: { firms: Firm[]; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { dialog.current?.showModal() }, [])
  const [firm, setFirm] = useState(firms.length === 1 ? firms[0].id : '')
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [link, setLink] = useState('')
  const [copy, setCopy] = useState<'ready' | 'copied' | 'manual'>('ready')
  const choices = firms.map((f) => ({
    id: f.id,
    name: firms.some((g) => g.id !== f.id && g.name === f.name) ? `${f.name} · ${f.id.slice(0, 8)}` : f.name,
  }))

  const prepare = async (e: FormEvent) => {
    e.preventDefault()
    if (busy || !firm) return
    setBusy(true)
    setError('')
    try {
      const r = await api(`${API}/api/firms/${firm}/members`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email }),
      })
      if (problem[r.status]) return setError(problem[r.status])
      if (r.status !== 201) throw new Error()
      const { invitation } = await r.json()
      setLink(`${location.origin}/logga-in#invitation=${encodeURIComponent(invitation)}`)
    } catch {
      setError('Det gick inte att skapa länken. Försök igen om en stund.')
    } finally {
      setBusy(false)
    }
  }

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(link)
      setCopy('copied')
    } catch {
      setCopy('manual')
    }
  }

  return (
    <dialog ref={dialog} onClose={close} onCancel={(e) => { if (busy) e.preventDefault() }}
      className="card" aria-labelledby="invite-title" aria-busy={busy}
      style={{ width: 'min(420px, 100% - 32px)', padding: 24, color: 'var(--ink)', boxShadow: 'var(--sh-pop)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <h2 id="invite-title" style={{ fontSize: 22, fontWeight: 500, margin: 0 }}>Bjud in kollega</h2>
        <button className="ib" aria-label="Stäng" disabled={busy} onClick={() => dialog.current?.close()}><X size={18} /></button>
      </div>
      {link ? (
        <div style={{ display: 'grid', gap: 16, overflowWrap: 'anywhere' }}>
          <p style={{ margin: 0 }}>Dela länken med <strong>{email.trim()}</strong> för att bjuda in personen till {choices.find((f) => f.id === firm)?.name}.</p>
          <p style={note}>Länken kan användas en gång inom 24 timmar. Inget mejl har skickats. Kopiera länken innan du stänger.</p>
          <button className="btnp" onClick={copyLink}><Copy size={16} />Kopiera länk</button>
          {copy === 'copied' && <span role="status" style={note}>Kopierad</span>}
          {copy === 'manual' && <label style={label}>Kopiera länken manuellt
            <input className="in" readOnly autoComplete="off" value={link} onFocus={(e) => e.target.select()} />
          </label>}
        </div>
      ) : (
        <form onSubmit={prepare} autoComplete="off" style={{ display: 'grid', gap: 16 }}>
          <label style={label}>Företag
            <select className="in" required value={firm} disabled={busy} onChange={(e) => setFirm(e.target.value)}>
              <option value="" disabled>Välj företag</option>
              {choices.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </label>
          <label style={label}>E-post
            <input className="in" required type="email" maxLength={254} disabled={busy} value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <p style={note}>En ny länk ersätter den tidigare för samma person och företag. Projektägaren ger tillgång till varje projekt separat.</p>
          {error && <span role="alert">{error}</span>}
          <button className="btnp" disabled={busy || !firm} type="submit">{busy ? 'Skapar …' : 'Skapa länk'}</button>
        </form>
      )}
    </dialog>
  )
}
