// The log-in screen: the email and password of a person the owner added in Google's console, then back to the page the
// person came from. Without a password, or with one forgotten, the person asks here for Google's email, whose link opens
// Google's page that sets one.
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { EstimIcon } from '../ui/Brand'
import { API } from '../projects'
import { backTo, sessionChanged, type Me } from '../app/me'

const MIN = 8 // api/identity.py MIN_PASSWORD, which the server finds Google requires; tests/test_login.py fails when they differ

const send = (path: string, body: object) =>
  fetch(`${API}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).catch(() => null)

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
  429: 'För många förfrågningar om mejlet. Vänta en kvart och försök igen.',
  503: 'Googles inloggning svarar inte just nu, så inget mejl skickades. Försök igen om en stund.',
}
const quiet = { margin: 0, fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink-2)' }
const link = { ...quiet, padding: 0, border: 0, background: 'none', textAlign: 'left', textDecoration: 'underline', textUnderlineOffset: 3, cursor: 'pointer' } as const

export default function LogIn({ resume }: { resume?: (me: Me) => Promise<void> }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [invitation, setInvitation] = useState('')
  const [fromLink, setFromLink] = useState('')
  const [forgot, setForgot] = useState(false)
  const [error, setError] = useState('')
  const [sent, setSent] = useState('')
  const [busy, setBusy] = useState(false)
  // Keep the link's code out of browser history and password manager fields.
  useEffect(() => {
    const takeLink = () => {
      const code = new URLSearchParams(location.hash.slice(1)).get('invitation')
      if (code === null) return
      history.replaceState(history.state, '', location.pathname + location.search)
      setFromLink(code)
      setInvitation('')
      setError('')
    }
    takeLink()
    addEventListener('hashchange', takeLink)
    return () => removeEventListener('hashchange', takeLink)
  }, [])
  const show = (form: boolean) => { setForgot(form); setError(''); setSent('') }
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    const response = await send('/api/login', { email, password, invitation: fromLink || invitation.trim() || undefined })
    if (response?.ok) {
      const me = await response.json() as Me
      if (me.session) sessionChanged()
      if (resume) {
        try { await resume(me) } catch {
          setBusy(false)
          setError('Det gick inte att kontrollera din behörighet. Logga in igen.')
        }
        return
      }
      return location.replace(backTo(location.search))
    }
    setBusy(false)
    const status = response?.status ?? 0
    setError(status === 403 && (await response?.json())?.code === 'membership'
      ? 'Kontrollera att e-postadressen är verifierad och att inbjudan fortfarande gäller.'
      : SAID[status] ?? UNREACHED)
  }
  const ask = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    const status = (await send('/api/reset', { email }))?.status ?? 0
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
    <Frame title="Logga in" onSubmit={submit} lead={resume ? 'Logga in med samma konto för att fortsätta med osparade ändringar. De försvinner om du stänger fliken eller byter konto.' : undefined}>
      {mail}
      <Field id="password" label="Lösenord" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <Problem text={error} />
      {fromLink ? <>
        <p style={quiet}>Du har öppnat en inbjudan. Logga in med den e-postadress som du blev inbjuden med.</p>
        <button type="button" style={link} onClick={() => { setFromLink(''); setError('') }}>Fortsätt utan inbjudan</button>
      </> : <details open={!!invitation}>
        <summary style={{ ...quiet, cursor: 'pointer' }}>Jag har en inbjudan</summary>
        <Field id="invitation" label="Inbjudningskod" type="password" autoComplete="off" required={false} value={invitation} onChange={(e) => setInvitation(e.target.value)} />
      </details>}
      <button className="btnp" type="submit" disabled={busy} style={{ marginTop: 4 }}>{busy ? 'Loggar in …' : 'Logga in'}</button>
      <button type="button" data-testid="forgot" onClick={() => show(true)} style={link}>Första gången, eller glömt lösenordet?</button>
    </Frame>
  )
}
