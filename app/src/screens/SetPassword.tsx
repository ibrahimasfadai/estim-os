// The page the owner's link opens: the person chooses their own password, is logged in, and the link is spent.
import { useState, type FormEvent } from 'react'
import { Field, Frame, Problem, send } from './LogIn'

const MIN = 12 // api/accounts.py MIN_PASSWORD; tests/test_login.py fails when they differ
const SPENT = 'Länken gäller inte längre. Den fungerar en gång och i ett dygn. Be den som gav dig kontot om en ny.'

export default function SetPassword() {
  const [token] = useState(() => location.hash.slice(1))
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [error, setError] = useState(token ? '' : SPENT)
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (password.length < MIN) return setError(`Lösenordet behöver minst ${MIN} tecken.`)
    if (password !== again) return setError('Lösenorden är inte lika.')
    setBusy(true)
    const status = await send('/api/password', { token, password })
    if (status === 200) return location.assign('/')
    setBusy(false)
    setError(status === 410 ? SPENT : 'Det gick inte att spara lösenordet just nu. Försök igen om en stund.')
  }
  return (
    <Frame title="Välj lösenord" lead={`Minst ${MIN} tecken. Några ord i rad är lätta att minnas och svåra att gissa.`} onSubmit={submit}>
      <Field id="new-password" label="Nytt lösenord" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <Field id="new-password-again" label="Samma lösenord igen" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} />
      <Problem text={error} />
      <button className="btnp" type="submit" disabled={busy || !token} style={{ marginTop: 4 }}>{busy ? 'Sparar …' : 'Spara och logga in'}</button>
    </Frame>
  )
}
