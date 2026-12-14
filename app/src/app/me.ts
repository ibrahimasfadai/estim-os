// The person logged in to the backend, and log-out.
import { create } from 'zustand'
import { API, api } from '../projects'
import { flush } from '../state/sync'

/** The person is their email: Google's console takes no name when the owner adds someone. */
export interface Me { email: string }
export const useMe = create<{ me: Me | null }>(() => ({ me: null }))

/** Ask the server who is logged in; the status it answered, 0 when it could not be reached. */
export async function loadMe(): Promise<number> {
  const r = await api(`${API}/api/me`).catch(() => null)
  if (r?.ok) useMe.setState({ me: (await r.json()) as Me })
  return r?.status ?? 0
}

/** Send the person's changes that wait, end the session on the server and go to the log-in screen, which clears what
 * this browser holds of projects. False, and the person stays, when the server did not end the session. */
export async function logOut(): Promise<boolean> {
  await flush()
  const status = await fetch(`${API}/api/logout`, { method: 'POST' }).then((r) => r.status, () => 0)
  if (status !== 204 && status !== 401) return false
  location.assign('/logga-in')
  return true
}

/** The page to go back to after log-in, from `?till=`, read as the browser reads an address; the start page for one on
 * another site or none. */
export function backTo(search: string, origin = location.origin): string {
  const till = new URLSearchParams(search).get('till') || '/'
  const to = URL.canParse(till, origin) ? new URL(till, origin) : null
  return to?.origin === origin ? to.pathname + to.search + to.hash : '/'
}
