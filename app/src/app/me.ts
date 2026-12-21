// The person logged in to the backend, and log-out.
import { create } from 'zustand'
import { API, api, bindSession, leave, privateSession } from '../projects'
import { flush, useSync } from '../state/sync'

export interface Firm { id: string; name: string; role: 'admin' | 'member' }
export interface Me { email: string; id?: string; session?: string; firms?: Firm[] }
export interface Draft { slug: string; run: string; nr: string; value: string; revision: string }
export const useMe = create<{ me: Me | null; draft?: Draft }>(() => ({ me: null }))

export const accountId = (me = useMe.getState().me) => me?.id ?? me?.email

let channel: BroadcastChannel | undefined
export function sessionChanged() {
  (channel ??= new BroadcastChannel('estim:session')).postMessage('changed')
}

function watchSession() {
  useSync.persist?.clearStorage()
  channel = new BroadcastChannel('estim:session')
  channel.onmessage = () => leave('/logga-in')
  const check = () => { if (useMe.getState().me) void api(`${API}/api/me`).catch(() => {}) }
  addEventListener('focus', check)
  setInterval(check, 15_000)
  addEventListener('beforeunload', (event) => {
    if (!document.body.hidden && useSync.getState().outbox.length) event.preventDefault()
  })
}

/** Ask the server who is logged in; the status it answered, 0 when it could not be reached. */
export async function loadMe(onExpiry: () => void): Promise<number> {
  const r = await api(`${API}/api/me`).catch(() => null)
  if (r?.ok) {
    const me = await r.json() as Me
    useMe.setState({ me })
    if (me.session) {
      bindSession(me.session, onExpiry)
      if (!channel) watchSession()
    } else await useSync.persist?.rehydrate()
  }
  return r?.status ?? 0
}

/** Send the person's changes that wait; how many are still not stored, a quantity being typed included. A private
 * session loses them at log-out. The local server's browser keeps them for the person's next log-in, so 0 there. */
export async function unsaved(): Promise<number> {
  await flush()
  return privateSession() ? useSync.getState().outbox.length + (useMe.getState().draft ? 1 : 0) : 0
}

/** End the session on the server and go to the log-in screen, which clears what this browser holds of projects. False,
 * and the person stays, when the server did not end the session. */
export async function logOut(): Promise<boolean> {
  const status = await api(`${API}/api/logout`, { method: 'POST' }).then((r) => r.status, () => 0)
  if (status !== 204 && status !== 401) return false
  if (privateSession()) {
    sessionChanged()
    leave('/logga-in')
  } else location.assign('/logga-in')
  return true
}

/** The page to go back to after log-in, from `?till=`, read as the browser reads an address; the start page for one on
 * another site or none. */
export function backTo(search: string, origin = location.origin): string {
  const till = new URLSearchParams(search).get('till') || '/'
  const to = URL.canParse(till, origin) ? new URL(till, origin) : null
  return to?.origin === origin ? to.pathname + to.search + to.hash : '/'
}
