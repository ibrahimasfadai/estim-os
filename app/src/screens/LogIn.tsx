// The screens before the app starts: log in with the email and password of a person the owner added in Google's
// console, then back to the page the person came from. "Välj lösenord" asks Google to mail the link to its page that
// sets a password. While the server is asked who is logged in, the still mark; when it cannot say, one line that tries
// again.
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from 'react'
import { EstimIcon } from '../ui/Brand'
import { StatusGlyph } from '../ui/StatusGlyph'
import { API } from '../projects'
import { backTo, sessionChanged, type Me } from '../app/me'

const send = (path: string, body: object) =>
  fetch(`${API}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).catch(() => null)

/** Where Start's greeting sits. */
function Column({ children }: { children: ReactNode }) {
  return (
    <main style={{ minHeight: '100vh', padding: '12vh 24px 80px', display: 'flex', justifyContent: 'center', background: 'var(--bg)' }}>
      <div style={{ width: '100%', maxWidth: 560, display: 'flex', flexDirection: 'column', alignItems: 'center' }}>{children}</div>
    </main>
  )
}

export const StartupWait = () => <Column><EstimIcon size={30} still /></Column>

export const StartupFailed = () => (
  <Column>
    <p style={{ margin: 0, textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>
      Sidan kunde inte öppnas. <button type="button" className="b" onClick={() => location.reload()} style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Försök igen</button>
    </p>
  </Column>
)

const TOO_MANY = 'För många försök. Vänta 15 minuter.'
const REFUSALS: Record<number, string> = { 401: 'Fel e-post eller lösenord.', 403: 'Kontot saknar åtkomst.', 429: TOO_MANY }
const FAILED = 'Det gick inte att logga in. Försök igen.'
const waitingLine = (n: number) => n === 1 ? '1 ändring är inte sparad.' : `${n} ändringar är inte sparade.`

const label = { display: 'block', marginBottom: 14 } as const
const caption = { display: 'block', marginBottom: 6, fontSize: 13, color: 'var(--ink-2)' } as const
const link = { display: 'block', marginTop: 14, fontSize: 13, color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 } as const

/** resume: the changes that wait in this tab after its session ended, and what to do with them once logged in again. */
export default function LogIn({ resume }: { resume?: { waiting: number; apply: (me: Me) => Promise<void> } }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [invitation, setInvitation] = useState<{ code: string; refused: boolean } | null>(null)
  const [note, setNote] = useState('')
  const [mailed, setMailed] = useState('')
  const [busy, setBusy] = useState(false)
  const mail = useRef<HTMLInputElement>(null)
  // Keep the link's code out of browser history and password manager fields.
  useEffect(() => {
    const takeLink = () => {
      const code = new URLSearchParams(location.hash.slice(1)).get('invitation')
      if (code === null) return
      history.replaceState(history.state, '', location.pathname + location.search)
      setInvitation({ code, refused: false })
      setNote('')
    }
    takeLink()
    addEventListener('hashchange', takeLink)
    return () => removeEventListener('hashchange', takeLink)
  }, [])
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    const response = await send('/api/login', { email, password, invitation: invitation?.code || undefined })
    if (response?.ok) {
      const me = await response.json() as Me
      if (me.session) sessionChanged()
      if (resume) {
        try { await resume.apply(me) } catch {
          setBusy(false)
          setNote(FAILED)
        }
        return
      }
      return location.replace(backTo(location.search))
    }
    setBusy(false)
    const status = response?.status ?? 0
    if (status === 403 && invitation && (await response?.json())?.code === 'membership') {
      setInvitation({ ...invitation, refused: true })
      return setNote('Inbjudan gick inte att använda.')
    }
    setNote(REFUSALS[status] ?? FAILED)
  }
  const ask = async () => {
    if (!mail.current?.reportValidity()) return
    setBusy(true)
    const to = email.trim()
    const status = (await send('/api/reset', { email: to }))?.status ?? 0
    setBusy(false)
    setMailed(status === 202 ? to : '')
    setNote(status === 202 ? `Mejlet är skickat till ${to}.` : status === 429 ? TOO_MANY : 'Det gick inte att skicka mejlet. Försök igen.')
  }
  const typed = (set: (v: string) => void) => (e: ChangeEvent<HTMLInputElement>) => { set(e.target.value); setNote('') }
  const shown = note || (resume ? waitingLine(resume.waiting) : '')
  return (
    <Column>
      <Greeting />
      <form className="glass" onSubmit={submit} style={{ width: '100%', marginTop: 36, padding: '30px 32px 26px' }}>
        {shown && <p role="alert" data-testid="sign-note" style={{ display: 'flex', alignItems: 'flex-start', gap: 8, margin: '0 0 18px', fontSize: 13, lineHeight: 1.5, color: 'var(--ink)' }}>
          <span style={{ display: 'flex', marginTop: 5 }}><StatusGlyph kind="half" /></span>{shown}
        </p>}
        <label htmlFor="email" style={label}><span style={caption}>E-post</span>
          <input ref={mail} id="email" className="in" type="email" autoComplete="username" required value={email} onChange={typed(setEmail)} style={{ width: '100%', height: 40 }} />
        </label>
        <label htmlFor="password" style={label}><span style={caption}>Lösenord</span>
          <input id="password" className="in" type="password" autoComplete="current-password" required value={password} onChange={typed(setPassword)} style={{ width: '100%', height: 40 }} />
        </label>
        <button className="btnp" type="submit" disabled={busy} style={{ marginTop: 4 }}>Logga in</button>
        <button type="button" className="b" disabled={busy} onClick={() => void ask()} style={link}>{mailed && mailed === email.trim() ? 'Skicka igen' : 'Välj lösenord'}</button>
        {invitation?.refused && <button type="button" className="b" disabled={busy} onClick={() => { setInvitation(null); setNote('') }} style={link}>Fortsätt utan inbjudan</button>}
      </form>
    </Column>
  )
}

function Greeting() {
  const [hour] = useState(() => new Date().getHours())
  return (
    <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, fontSize: 28, fontWeight: 500, letterSpacing: '-0.02em', color: 'var(--ink)' }}>
      <EstimIcon size={30} /><span>{hour < 10 ? 'God morgon' : hour < 17 ? 'God eftermiddag' : 'God kväll'}</span>
    </h1>
  )
}
