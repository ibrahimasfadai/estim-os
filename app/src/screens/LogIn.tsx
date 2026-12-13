// The log-in screen: the email and password of a named account, then back to the page the person came from.
import { useState, type FormEvent, type ReactNode } from 'react'
import { EstimIcon } from '../ui/Brand'
import { API } from '../projects'
import { backTo } from '../app/me'

/** POST a JSON body to the backend; the status, 0 when nothing answered. */
export const send = (path: string, body: object) =>
  fetch(`${API}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.status, () => 0)

export function Frame({ title, lead, children, onSubmit }: { title: string; lead?: string; children: ReactNode; onSubmit: (e: FormEvent) => void }) {
  return (
    <main style={{ minHeight: '100vh', padding: '12vh 16px 80px', display: 'flex', justifyContent: 'center', background: 'var(--bg)' }}>
      <form onSubmit={onSubmit} style={{ width: '100%', maxWidth: 380, display: 'flex', flexDirection: 'column', gap: 16 }}>
        <h1 style={{ margin: '0 0 8px', display: 'flex', alignItems: 'center', gap: 12, fontSize: 28, fontWeight: 500, letterSpacing: '-0.02em', color: 'var(--ink)' }}>
          <EstimIcon size={30} /><span>{title}</span>
        </h1>
        {lead && <p style={{ margin: '-4px 0 4px', fontSize: 14.5, lineHeight: 1.5, color: 'var(--ink-2)' }}>{lead}</p>}
        {children}
      </form>
    </main>
  )
}

export function Field({ id, label, ...input }: { id: string; label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label htmlFor={id} style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 14, fontWeight: 500, color: 'var(--ink)' }}>
      {label}
      <input id={id} className="in" required {...input} style={{ width: '100%', fontWeight: 400 }} />
    </label>
  )
}

export const Problem = ({ text }: { text: string }) =>
  text ? <p role="alert" data-testid="sign-error" style={{ margin: 0, fontSize: 14, color: 'var(--ink)' }}>{text}</p> : null

const SAID: Record<number, string> = {
  401: 'Fel e-post eller lösenord.',
  429: 'För många fel försök. Vänta en kvart och försök igen.',
}

export default function LogIn() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    const status = await send('/api/login', { email, password })
    if (status === 200) return location.assign(backTo(location.search))
    setBusy(false)
    setError(SAID[status] ?? 'Det gick inte att logga in just nu. Försök igen om en stund.')
  }
  return (
    <Frame title="Logga in" onSubmit={submit}>
      <Field id="email" label="E-post" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
      <Field id="password" label="Lösenord" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <Problem text={error} />
      <button className="btnp" type="submit" disabled={busy} style={{ marginTop: 4 }}>{busy ? 'Loggar in …' : 'Logga in'}</button>
      <p style={{ margin: '4px 0 0', fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink-2)' }}>Glömt lösenordet? Be den som gav dig kontot om en ny länk.</p>
    </Frame>
  )
}
