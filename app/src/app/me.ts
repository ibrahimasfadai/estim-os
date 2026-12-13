// The person logged in to the backend, and log-out.
import { create } from 'zustand'
import { API, api } from '../projects'
import { flush } from '../state/sync'

export interface Me { email: string; name: string }
export const useMe = create<{ me: Me | null }>(() => ({ me: null }))

export async function loadMe(): Promise<void> {
  const r = await api(`${API}/api/me`)
  if (r.ok) useMe.setState({ me: (await r.json()) as Me })
}

/** Send the changes that wait, end the session on the server and go to the log-in screen. */
export async function logOut(): Promise<void> {
  await flush()
  await fetch(`${API}/api/logout`, { method: 'POST' }).catch(() => undefined)
  location.assign('/logga-in')
}

/** A path on this site to go back to after log-in, from `?till=`; the start page for anything else. */
export function backTo(search: string): string {
  const to = new URLSearchParams(search).get('till') ?? ''
  return to.startsWith('/') && !to.startsWith('//') && !to.startsWith('/\\') ? to : '/'
}
