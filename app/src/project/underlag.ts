/** Underlag's one-file view lives in the address, `?doc=&page=&sel=`, so a tab click opens the list of files (reference
 * design §7.4). A link from another tab opens a page there with a way back (§7.5), kept on that history entry. */
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import type { ProjectBundle, Ref } from '../types/bundle'
import { useProject } from './context'

/** Where `Tillbaka till {label}` leads: the address of the tab it was opened from and how far that was scrolled. */
export interface Back { label: string; to: string; y: number }
/** A page opened by a link: the way back, and the source it was opened at, dark on the page. */
export interface Opened { back?: Back; hit?: Ref }
/** The page Underlag shows. */
export interface FileAt { d: string; p: number }

const TAB: Record<string, string> = { oversikt: 'Översikt', krav: 'Leveranskrav', moment: 'Moment', mangder: 'Mängdunderlag', anbud: 'Anbud', installningar: 'Inställningar' }

/** The tab a link was followed from, and what was open on it when the reference design names it. Inköpslista has no
 * name there. */
export function backLabel(b: Pick<ProjectBundle, 'posts' | 'krav'>, tab: string, sel: string | null): string {
  const name = TAB[tab]
  if (!name) return 'föregående vy'
  const [kind, key] = (sel ?? '').split(':')
  const post = tab === 'moment' && kind === 'p' ? b.posts.find((x) => x.nr === key) : undefined
  if (post) return `${name} · ${post.nr} ${post.name}`
  const text = tab === 'krav' && kind === 'k' ? b.krav.find((x) => x.id === key)?.text.trim() : undefined
  if (text) return `${name} · ${text.length > 48 ? `${text.slice(0, 46).trim()}…` : text}`
  return name
}

const search = (at: FileAt | null, sel: string | null) =>
  new URLSearchParams({ ...(at ? { doc: at.d, page: String(at.p) } : {}), ...(at && sel ? { sel } : {}) })

/** The address and history state that open a source's page in Underlag from the tab at `from`, with the item of `sel`
 * dark, the source itself a hit, and a way back that names that item. */
export function underlagLink(id: string, b: Pick<ProjectBundle, 'posts' | 'krav'>, from: { pathname: string; search: string }, at: Ref, sel: string | null) {
  const tab = from.pathname.split('/')[3] ?? ''
  const back: Back = { label: backLabel(b, tab, sel), to: from.pathname + from.search, y: window.scrollY }
  return [`/p/${id}/underlag?${search(at, sel)}`, { state: { back, hit: at } satisfies Opened }] as const
}

/** Opens a source's page in Underlag from another tab (underlagLink). */
export function useOpenInUnderlag(): (at: Ref, sel: string | null) => void {
  const { id, b } = useProject()
  const loc = useLocation()
  const navigate = useNavigate()
  return (at, sel) => navigate(...underlagLink(id, b, loc, at, sel))
}

/** The page Underlag shows, null for the list of files, and moves within the tab that keep the way back. */
export function useFileAt() {
  const [params, setParams] = useSearchParams()
  const { state } = useLocation()
  const opened = (state ?? {}) as Opened
  const d = params.get('doc'), p = Number(params.get('page'))
  const at: FileAt | null = d && Number.isInteger(p) && p > 0 ? { d, p } : null
  /** Shows a page, or the list with null; `sel` is the item to show dark there, and `hit` a source on the page. A move
   * within a file takes the place of its history entry; another file or the list is an entry of its own. */
  const go = (next: FileAt | null, sel: string | null = null, hit?: Ref) =>
    setParams(search(next, sel), { replace: !!at && at.d === next?.d, state: { back: opened.back, hit } satisfies Opened })
  return { at, back: opened.back, hit: opened.hit, go }
}

/** What the way back leaves on the tab's history entry: the scroll it opens at, which the shell sets. */
interface Returned { y: number }

/** Back to where the link was followed from, scrolled as it was. The Källpanel there kept its source. */
export function useGoBack() {
  const navigate = useNavigate()
  return (back: Back) => navigate(back.to, { state: { y: back.y } satisfies Returned })
}

/** True on a tab the way back opened: only then does it show its filters and search as they were (§7.5). */
export const useReturned = () => typeof (useLocation().state as Partial<Returned> | null)?.y === 'number'
