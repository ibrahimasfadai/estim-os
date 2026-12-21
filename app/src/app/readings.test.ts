// bun test src/app/readings.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, setSystemTime, test } from 'bun:test'
import type { Listed } from '../projects'
import { PHASE, uploadPhase } from './reading'
import { loadProjects, pollJob, refreshProjects, send, useReadings } from './readings'
import type { Drop } from './upload'

const real = globalThis.fetch
const realXhr = globalThis.XMLHttpRequest
const wait = globalThis.setTimeout
afterEach(() => { globalThis.fetch = real; globalThis.XMLHttpRequest = realXhr; globalThis.setTimeout = wait; setSystemTime(); useReadings.setState({ list: [], sending: {} }) })

const drop: Drop = { name: 'Brf Lönnen', files: [{ path: 'Beskrivning.pdf', file: new File(['%PDF'], 'Beskrivning.pdf') }] }
const own = { name: drop.name, drop, failed: null, sent: 0 }
/** The API answers each upload with the next status, 0 being no answer at all, once the browser has told that half its
 * bytes and then all are sent; and each read of the project list with the next list, null being no answer. The slugs
 * the uploads were sent under. */
function api(answers: number[], lists: (Listed[] | null)[] = []): string[] {
  const sent: string[] = []
  globalThis.fetch = (async () => {
    const list = lists.shift()
    if (!list) throw new TypeError('no answer')
    return Response.json(list)
  }) as unknown as typeof fetch
  globalThis.XMLHttpRequest = class {
    upload: { onprogress?: (e: Partial<ProgressEvent>) => void } = {}
    onloadend?: () => void
    status = 0
    responseText = ''
    url = ''
    open(_method: string, url: string) { this.url = url }
    send() {
      sent.push(new URL(this.url, 'http://x').pathname.split('/').pop()!)
      const status = answers.shift() ?? 500
      queueMicrotask(() => {
        for (const loaded of [2, 4]) this.upload.onprogress?.({ lengthComputable: true, loaded, total: 4 })
        this.status = status
        this.responseText = status ? JSON.stringify(status === 202 ? { run_id: '20261212-180000' } : { error: 'refused' }) : ''
        this.onloadend?.()
      })
    }
  } as unknown as typeof XMLHttpRequest
  return sent
}

test('a failed first list does not become an empty project list, and recovers on its own', async () => {
  const reading: Listed = { id: 'prov', name: 'Prov', run_id: 'r1', addedAt: '2026-12-12T18:00:00Z', removable: true, reading: { running: true, end: null } }
  api([], [null, null, [reading]])
  useReadings.setState({ loaded: false, reconnecting: false })
  const delays: number[] = []
  globalThis.setTimeout = ((go: () => void, ms = 0) => {
    expect(useReadings.getState()).toMatchObject({ loaded: false, reconnecting: true })
    delays.push(ms)
    return wait(go, 0)
  }) as typeof setTimeout
  await loadProjects()
  expect(delays).toEqual([1000, 2000])
  expect(useReadings.getState()).toMatchObject({ loaded: true, reconnecting: false, list: [{ id: 'prov', run_id: 'r1' }] })
})

test('a late empty first list cannot erase an upload accepted while reconnecting', async () => {
  const slug = 'brf-lonnen'
  const sent = api([202])
  let releaseFirst!: (r: Response) => void
  let releaseFresh!: (r: Response) => void
  const first = new Promise<Response>((resolve) => { releaseFirst = resolve })
  const fresh = new Promise<Response>((resolve) => { releaseFresh = resolve })
  let requests = 0
  globalThis.fetch = (() => ++requests === 1 ? first : fresh) as typeof fetch
  useReadings.setState({ loaded: false, reconnecting: true, sending: { [slug]: own } })
  const loading = loadProjects()
  await send(slug, () => {})
  const [accepted] = useReadings.getState().list
  expect(accepted.run_id).toBe('20261212-180000')
  releaseFirst(Response.json([]))
  await new Promise((resolve) => wait(resolve, 0))
  expect(useReadings.getState()).toMatchObject({ loaded: false, list: [accepted] })
  releaseFresh(Response.json([accepted]))
  await loading
  expect(requests).toBe(2)
  expect(sent).toEqual([slug])
  expect(useReadings.getState()).toMatchObject({ loaded: true, reconnecting: false, list: [accepted], names: { [slug]: own.name } })
})

test('a late list updates access without reopening a cancelled job', async () => {
  const project: Listed = { id: 'a', name: 'A', run_id: 'r1', addedAt: '', removable: false, role: 'owner',
    reading: { job: 'pending_verification', running: false, end: null } }
  useReadings.setState({ list: [project] })
  const cancelled = { tender: 'a', run_id: 'r1', state: 'stopped', reason: 'cancelled', running: false, requirements: 0, tallies: 0 }
  globalThis.fetch = (async () => Response.json(cancelled)) as typeof fetch
  const detail = pollJob('a', 'r1', undefined, false, () => true)
  api([], [[{ ...project, role: 'viewer' }], [{ ...project, run_id: 'r2' }]])
  await Promise.all([detail, refreshProjects()])
  expect(useReadings.getState().list).toMatchObject([{ role: 'viewer', reading: { job: 'stopped', reason: 'cancelled' } }])
  await refreshProjects()
  expect(useReadings.getState().list).toMatchObject([{ run_id: 'r2', reading: project.reading }])
})

test('an upload says the whole percent of it sent, from none, as the browser tells it', async () => {
  api([202])
  useReadings.setState({ sending: { 'brf-lonnen': { ...own, sent: 100 } } })
  const told: number[] = []
  const stop = useReadings.subscribe((s) => { const v = s.sending['brf-lonnen']?.sent; if (v !== undefined && v !== told.at(-1)) told.push(v) })
  await send('brf-lonnen', () => {})
  stop()
  expect({ told, sending: useReadings.getState().sending }).toEqual({ told: [0, 50, 100], sending: {} })
})

test('an upload refused for anything but a taken name is sent once and stays as files that did not arrive', async () => {
  for (const refused of [413, 400, 500, 0, 502]) {
    const sent = api([refused], [[]])
    useReadings.setState({ sending: { 'brf-lonnen': own } })
    const opened: string[] = []
    await send('brf-lonnen', (s) => opened.push(s))
    expect({ refused, sent, opened, failed: useReadings.getState().sending['brf-lonnen']?.failed }).toEqual({ refused, sent: ['brf-lonnen'], opened: [], failed: refused })
  }
  // a taken name is the one refusal passed by: the next slug is opened and read
  const sent = api([409, 202])
  useReadings.setState({ sending: { 'brf-lonnen': own } })
  const opened: string[] = []
  await send('brf-lonnen', (s) => opened.push(s))
  expect({ sent, opened, reading: useReadings.getState().list.map((r) => r.id) }).toEqual({ sent: ['brf-lonnen', 'brf-lonnen-2'], opened: ['brf-lonnen-2'], reading: ['brf-lonnen-2'] })
})

test('an upload the server did not answer, whose reading it had started, is read under its name and not sent again', async () => {
  const reading: Listed = { id: 'brf-lonnen', name: drop.name, run_id: '20261212-180000', addedAt: '2026-12-12T18:00:00+00:00', removable: true, reading: { running: true, end: null } }
  // nothing answered, or the proxy in front of the server did: the server stopped once the reading had started, and the
  // list is asked until it is back
  for (const away of [0, 502]) {
    const sent = api([away], [null, [reading]])
    useReadings.setState({ list: [], sending: { 'brf-lonnen': own } })
    const opened: string[] = []
    await send('brf-lonnen', (s) => opened.push(s))
    const { sending, list } = useReadings.getState()
    expect({ away, sent, opened, sending, reading: list.map((r) => r.id) }).toEqual({ away, sent: ['brf-lonnen'], opened: [], sending: {}, reading: ['brf-lonnen'] })
  }
})

test('an upload that nothing answered, while the list is not answered either, says after a deploy\'s time that the files did not arrive', async () => {
  // the estimator's own connection is down; a test clock on which each wait passes at once
  globalThis.setTimeout = ((go: () => void, ms = 0) => { setSystemTime(new Date(Date.now() + ms)); return wait(go, 0) }) as typeof setTimeout
  const sent = api([0, 202])
  useReadings.setState({ sending: { 'brf-lonnen': own } })
  const t0 = Date.now()
  await send('brf-lonnen', () => {})
  const failed = useReadings.getState().sending['brf-lonnen']?.failed ?? null
  // a deploy gives the new server 30 s to answer, and the one before it 30 s more
  expect(Date.now() - t0).toBeGreaterThan(60_000)
  expect(PHASE[uploadPhase(failed)]).toMatchObject({ title: 'Filerna kom inte fram', act: 'upload' })
  await send('brf-lonnen', () => {})
  expect({ sent, reading: useReadings.getState().list.map((r) => r.id) }).toEqual({ sent: ['brf-lonnen', 'brf-lonnen'], reading: ['brf-lonnen'] })
})

test('an upload whose reading could not start says so, and is sent again under the same name', async () => {
  const sent = api([503, 202])
  useReadings.setState({ sending: { 'brf-lonnen': own } })
  const opened: string[] = []
  await send('brf-lonnen', (s) => opened.push(s))
  const failed = useReadings.getState().sending['brf-lonnen']?.failed ?? null
  expect(PHASE[uploadPhase(failed)]).toMatchObject({ title: 'Läsningen kunde inte starta', note: 'Det beror inte på filerna, och inget är sparat. Försök igen om en stund.', act: 'upload' })
  await send('brf-lonnen', (s) => opened.push(s))
  expect({ sent, opened, reading: useReadings.getState().list.map((r) => r.id) }).toEqual({ sent: ['brf-lonnen', 'brf-lonnen'], opened: [], reading: ['brf-lonnen'] })
})
