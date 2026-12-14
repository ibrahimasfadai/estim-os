// The log-in screen: the email and password of a person the owner added in Google's console, then back to the page the
// person came from. Without a password, or with one forgotten, the person asks here for Google's email, whose link opens
// Google's page that sets one.
import { useState, type FormEvent, type ReactNode } from 'react'
import { EstimIcon } from '../ui/Brand'
import { API } from '../projects'
import { backTo } from '../app/me'

const MIN = 8 // api/identity.py MIN_PASSWORD, which the server finds Google requires; tests/test_login.py fails when they differ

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

const UNREACHED = 'Det gick inte att nå servern just nu. Försök igen om en stund.'
const SAID: Record<number, string> = {
  401: 'Fel e-post eller lösenord.',
  403: 'Kontot är spärrat. Fråga den som gav dig kontot.',
  429: 'För många fel försök. Vänta en kvart och försök igen.',
  502: 'Google tog inte emot inloggningen. Välj ett nytt lösenord nedan; hjälper det inte, säg till den som gav dig kontot.',
  503: 'Googles inloggning svarar inte just nu, så lösenordet kunde inte prövas. Försök igen om en stund.',
}
const ASKED: Record<number, string> = {
  400: 'Skriv hela e-postadressen.',
  429: 'Google har fått för många förfrågningar. Vänta en stund och försök igen.',
  502: 'Google tog inte emot förfrågan. Säg till den som gav dig kontot.',
  503: 'Googles inloggning svarar inte just nu, så inget mejl skickades. Försök igen om en stund.',
}
const quiet = { margin: 0, fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink-2)' }
const link = { ...quiet, padding: 0, border: 0, background: 'none', textAlign: 'left', textDecoration: 'underline', textUnderlineOffset: 3, cursor: 'pointer' } as const

export default function LogIn() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [forgot, setForgot] = useState(false)
  const [error, setError] = useState('')
  const [sent, setSent] = useState('')
  const [busy, setBusy] = useState(false)
  const show = (form: boolean) => { setForgot(form); setError(''); setSent('') }
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    const status = await send('/api/login', { email, password })
    if (status === 200) return location.assign(backTo(location.search))
    setBusy(false)
    setError(SAID[status] ?? UNREACHED)
  }
  const ask = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    const status = await send('/api/reset', { email })
    setBusy(false)
    setError(status === 202 ? '' : ASKED[status] ?? UNREACHED)
    setSent(status === 202 ? email.trim() : '')
  }
  const mail = <Field id="email" label="E-post" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
  if (forgot) return (
    <Frame title="Välj lösenord" lead={`Första gången, eller glömt lösenordet? Google mejlar dig en länk till en sida där du väljer ett lösenord med minst ${MIN} tecken. Logga sedan in här.`} onSubmit={ask}>
      {mail}
      <Problem text={error} />
      {sent && <p role="status" data-testid="reset-sent" style={{ margin: 0, fontSize: 14, lineHeight: 1.5, color: 'var(--ink)' }}>Om {sent} har ett konto har Google skickat mejlet dit. Hittar du det inte, titta bland skräpposten.</p>}
      <button className="btnp" type="submit" disabled={busy} style={{ marginTop: 4 }}>{busy ? 'Skickar …' : 'Skicka mejlet'}</button>
      <button type="button" data-testid="to-log-in" onClick={() => show(false)} style={link}>Tillbaka till inloggningen</button>
    </Frame>
  )
  return (
    <Frame title="Logga in" onSubmit={submit}>
      {mail}
      <Field id="password" label="Lösenord" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <Problem text={error} />
      <button className="btnp" type="submit" disabled={busy} style={{ marginTop: 4 }}>{busy ? 'Loggar in …' : 'Logga in'}</button>
      <button type="button" data-testid="forgot" onClick={() => show(true)} style={link}>Första gången, eller glömt lösenordet?</button>
    </Frame>
  )
}
