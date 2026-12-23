// The person logged in to the backend, and log-out.
import { create } from 'zustand'
import { useShallow } from 'zustand/react/shallow'
import { api, bindSession, endSession, leave } from '../projects'

/** `upload`: the person may create tenders in the firm. */
export interface Firm { id: string; name: string; role: 'admin' | 'member'; upload?: boolean }
export interface Me { email: string; id: string; session: string; firms?: Firm[] }
export const useMe = create<{ me: Me | null }>(() => ({ me: null }))

const uploadable = (me: Me | null) => me?.firms?.filter((f) => f.upload) ?? []
export const useUploadFirms = () => useMe(useShallow((s) => uploadable(s.me)))
/** Whether this person may start a new project: with a firm to upload to. */
export const useCanUpload = () => useMe((s) => uploadable(s.me).length > 0)

let channel: BroadcastChannel | undefined
export function sessionChanged() {
  (channel ??= new BroadcastChannel('estim:session')).postMessage('changed')
}

function watchSession() {
  channel = new BroadcastChannel('estim:session')
  channel.onmessage = endSession
  const check = () => { if (useMe.getState().me) void api('/api/me').catch(() => {}) }
  addEventListener('focus', check)
  setInterval(check, 15_000)
}

/** Ask the server who is logged in; the status it answered, 0 when it could not be reached. */
export async function loadMe(onExpiry: () => void): Promise<number> {
  const r = await api('/api/me').catch(() => null)
  if (r?.ok) {
    const me = await r.json() as Me
    useMe.setState({ me })
    bindSession(me.session, onExpiry)
    if (!channel) watchSession()
  }
  return r?.status ?? 0
}

/** End the session on the server and go to the log-in screen, which clears what this browser holds of projects. False,
 * and the person stays, when the server did not end the session. */
export async function logOut(): Promise<boolean> {
  const status = await api('/api/logout', { method: 'POST' }).then((r) => r.status, () => 0)
  if (status !== 204 && status !== 401) return false
  sessionChanged()
  leave('/logga-in')
  return true
}

/** The page to go back to after log-in, from `?till=`, read as the browser reads an address; the start page for one on
 * another site or none. */
export function backTo(search: string, origin = location.origin): string {
  const till = new URLSearchParams(search).get('till') || '/'
  const to = URL.canParse(till, origin) ? new URL(till, origin) : null
  return to?.origin === origin ? to.pathname + to.search + to.hash : '/'
}
