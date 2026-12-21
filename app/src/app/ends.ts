// The end of a reading, told to an estimator who is not looking at it. The tab's title says how an upload or a reading
// stands while it runs, and how it ended until its project is open in the tab the estimator looks at. The browser
// notifies of that end too, once the estimator allowed it at an upload. The shell asks how each reading it saw running
// stands, so the end is learnt on any screen.
import { useEffect, useRef } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { create } from 'zustand'
import type { Unfinished } from '../projects'
import { useStore } from '../state/store'
import { where } from './nav'
import { PHASE, pending, phaseOf, runState, type Phase } from './reading'
import { pollReading, refreshProjects, useReadings } from './readings'

/** The wait screen asks each second; this asks for the readings no screen shows, lightly. */
const POLL = 10_000
/** A reading no process reads and with no end, as for a moment after a deploy restarts the server, has ended once it
 * stays so this long: its process stopped before it could write how. */
const GONE = 60_000
/** The title index.html gives the tab. */
const NORMAL = 'estim'

/** `gone`: since when no process reads it and it has no end. */
interface Watched { id: string; name: string; run: string; gone?: number }
interface Told { id: string; name: string; phase: Phase }

/** The readings seen running, at `now`, once the list changed: one that runs, or has had no end for less than GONE,
 * stays; one that ended is told; a removed one is dropped; and one that runs now is added. A finished project leaves
 * the list for the store's `added`. */
export function settle(watched: Watched[], list: Unfinished[], added: string[], now: number): { watched: Watched[]; ended: Told[] } {
  const next: Watched[] = []
  const ended: Told[] = []
  for (const w of watched) {
    const entry = list.find((r) => r.id === w.id)
    const phase = entry ? phaseOf(entry.reading) : added.includes(w.id) ? 'done' : null
    const gone = phase === 'gone' ? w.gone ?? now : undefined
    if (entry && (pending(phase) || (gone !== undefined && now - gone < GONE))) next.push({ ...w, run: entry.run_id, gone })
    else if (phase) ended.push({ id: w.id, name: w.name, phase })
  }
  for (const r of list) if (pending(phaseOf(r.reading)) && !next.some((w) => w.id === r.id)) next.push({ id: r.id, name: r.name, run: r.run_id })
  return { watched: next, ended }
}

/** "Läses · Brf Lönnen": the latest end not seen, else the open project's upload or reading, else the first one. */
export function tabTitle(ended: Told[], running: Told[], open: string | null): string {
  const shown = ended.at(-1) ?? running.find((r) => r.id === open) ?? running[0]
  return shown ? `${PHASE[shown.phase].short} · ${shown.name}` : NORMAL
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

/** At an upload, which is a click: ask once whether the browser may tell of the end. Without leave the title tells it. */
export function askToNotify() {
  if (typeof Notification !== 'undefined' && Notification.permission === 'default') void Notification.requestPermission()
}

function notify(e: Told, open: (id: string) => void) {
  if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return
  try {
    // one tag per project: each open tab tells the end, and the browser shows it once
    const n = new Notification(e.name, { body: PHASE[e.phase].title, tag: `estim:${e.id}`, icon: '/brand/estim-icon.svg' })
    n.onclick = () => { window.focus(); open(e.id); n.close() }
  } catch { /* a browser that shows notifications only from a service worker: the title tells it */ }
}

/** Watch the readings until stopped: tell each end the estimator does not see, and ask every POLL how each reading
 * seen running stands. */
function watch(open: (id: string) => void): () => void {
  let watched: Watched[] = []
  let timer: ReturnType<typeof setTimeout> | undefined
  let live = true
  const check = () => {
    const now = settle(watched, useReadings.getState().list, useStore.getState().added, Date.now())
    watched = now.watched
    for (const e of now.ended.filter((x) => !seen(x.id))) {
      notify(e, open)
      useUnseen.setState((s) => ({ ended: [...s.ended.filter((x) => x.id !== e.id), e] }))
    }
    if (watched.length && !timer) timer = setTimeout(poll, POLL)
  }
  const poll = async () => {
    let refreshed = false
    for (const w of watched) {
      try {
        if (useReadings.getState().list.some(r => r.id === w.id && r.reading.job)) {
          if (!refreshed) {
            refreshed = true
            await refreshProjects()
          }
          continue
        }
        const s = await pollReading(w.id, w.run, () => live)
        if (!live) return
        if (s && phaseOf(runState(s)) === 'done') await refreshProjects()
      } catch { /* the API is away for a moment: ask again at the next poll */ }
    }
    timer = undefined
    if (live) check()
  }
  const stop = [useReadings.subscribe(check), useStore.subscribe((s, was) => { if (s.added !== was.added) check() })]
  check()
  return () => { live = false; clearTimeout(timer); stop.forEach((f) => f()) }
}

/** The shell's part: watch the readings, and keep the tab's title. */
export function useEnds() {
  const navigate = useNavigate()
  const go = useRef(navigate)
  useEffect(() => { go.current = navigate }, [navigate])
  useEffect(() => watch((id) => go.current(`/p/${id}/oversikt`)), [])

  const loc = useLocation()
  useEffect(() => look(), [loc.pathname])
  useEffect(() => {
    window.addEventListener('focus', look)
    document.addEventListener('visibilitychange', look)
    return () => { window.removeEventListener('focus', look); document.removeEventListener('visibilitychange', look) }
  }, [])

  const ended = useUnseen((s) => s.ended)
  const list = useReadings((s) => s.list)
  const sending = useReadings((s) => s.sending)
  const w = where(loc.pathname)
  const running: Told[] = [
    ...Object.entries(sending).filter(([, s]) => s.failed === null).map(([id, s]) => ({ id, name: s.name, phase: 'uploading' as const })),
    ...list.flatMap(({ id, name, reading }) => {
      const phase = phaseOf(reading)
      const openJob = reading.job && w.kind === 'project' && w.id === id
      return !sending[id] && (openJob || pending(phase)) ? [{ id, name, phase }] : []
    }),
  ]
  const title = tabTitle(ended, running, w.kind === 'project' ? w.id : null)
  useEffect(() => { document.title = title }, [title])
}
