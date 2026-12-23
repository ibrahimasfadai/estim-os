// The end of a reading, told to an estimator who is not looking at it. The tab's title says that a reading runs, and
// how it ended until its project is open in the tab the estimator looks at. The shell asks how each reading it saw
// running stands, so the end is learnt on any screen.
import { useEffect } from 'react'
import { useLocation } from 'react-router'
import { create } from 'zustand'
import type { Unfinished } from '../projects'
import { useStore } from '../state/store'
import { where } from './nav'
import { pending, phaseOf, type Phase } from './reading'
import { refreshProjects, useReadings } from './readings'

/** The wait screen asks each second; this asks for the readings no screen shows, lightly. */
const POLL = 10_000
/** The title index.html gives the tab. */
const NORMAL = 'estim'

interface Watched { id: string; name: string }
interface Told { id: string; name: string; phase: Phase }

/** The readings seen running, once the list changed: one that runs or is held for its bill stays; one that ended is
 * told; a removed one is dropped; and one that runs now is added. A finished project leaves the list for the store's
 * `added`. */
export function settle(watched: Watched[], list: Unfinished[], added: string[]): { watched: Watched[]; ended: Told[] } {
  const next: Watched[] = []
  const ended: Told[] = []
  for (const w of watched) {
    const entry = list.find((r) => r.id === w.id)
    const phase = entry ? phaseOf(entry.reading) : added.includes(w.id) ? 'done' : null
    // a job held for its bill has not ended: it goes on by itself once the bill is settled (D37 b)
    if (pending(phase) || phase === 'paused') next.push(w)
    else if (phase) ended.push({ id: w.id, name: w.name, phase })
  }
  for (const r of list) if (pending(phaseOf(r.reading)) && !next.some((w) => w.id === r.id)) next.push({ id: r.id, name: r.name })
  return { watched: next, ended }
}

/** "Inläst · Brf Lönnen" or "Stannade · Brf Lönnen" for the latest end not seen, else "Läser · {name}" for the open
 * project's reading, else for the first one. */
export function tabTitle(ended: Told[], running: Told[], open: string | null): string {
  const end = ended.at(-1)
  if (end) return `${end.phase === 'done' ? 'Inläst' : 'Stannade'} · ${end.name}`
  const shown = running.find((r) => r.id === open) ?? running[0]
  return shown ? `Läser · ${shown.name}` : NORMAL
}

/** The ends not seen yet, oldest first. */
const useUnseen = create<{ ended: Told[] }>(() => ({ ended: [] }))

const openId = () => {
  const w = where(location.pathname)
  return w.kind === 'project' ? w.id : null
}
/** The estimator sees an end when its project is open in this tab and they look at the tab. */
const seen = (id: string) => document.visibilityState === 'visible' && document.hasFocus() && openId() === id
const look = () => {
  const { ended } = useUnseen.getState()
  if (ended.some((e) => seen(e.id))) useUnseen.setState({ ended: ended.filter((e) => !seen(e.id)) })
}

/** Watch the readings until stopped: keep each end the estimator does not see for the title, and ask every POLL how
 * each reading seen running stands. */
function watch(): () => void {
  let watched: Watched[] = []
  let timer: ReturnType<typeof setTimeout> | undefined
  let live = true
  const check = () => {
    const now = settle(watched, useReadings.getState().list, useStore.getState().added)
    watched = now.watched
    for (const e of now.ended.filter((x) => !seen(x.id))) {
      useUnseen.setState((s) => ({ ended: [...s.ended.filter((x) => x.id !== e.id), e] }))
    }
    if (watched.length && !timer) timer = setTimeout(poll, POLL)
  }
  const poll = async () => {
    if (watched.length) await refreshProjects().catch(() => {}) // the API is away for a moment: ask again at the next poll
    timer = undefined
    if (live) check()
  }
  const stop = [useReadings.subscribe(check), useStore.subscribe((s, was) => { if (s.added !== was.added) check() })]
  check()
  return () => { live = false; clearTimeout(timer); stop.forEach((f) => f()) }
}

/** The shell's part: watch the readings, and keep the tab's title. */
export function useEnds() {
  useEffect(() => watch(), [])

  const loc = useLocation()
  useEffect(() => look(), [loc.pathname])
  useEffect(() => {
    window.addEventListener('focus', look)
    document.addEventListener('visibilitychange', look)
    return () => { window.removeEventListener('focus', look); document.removeEventListener('visibilitychange', look) }
  }, [])

  const ended = useUnseen((s) => s.ended)
  const list = useReadings((s) => s.list)
  const w = where(loc.pathname)
  const running = list.flatMap(({ id, name, reading }) => { const phase = phaseOf(reading); return pending(phase) ? [{ id, name, phase }] : [] })
  const title = tabTitle(ended, running, w.kind === 'project' ? w.id : null)
  useEffect(() => { document.title = title }, [title])
}
