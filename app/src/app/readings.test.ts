// bun test src/app/readings.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, setSystemTime, test } from 'bun:test'
import type { Listed } from '../projects'
import { PHASE, uploadPhase } from './reading'
import { doneRun, refreshProjects, send, useReadings } from './readings'
import { useMe } from './me'
import type { Drop } from './upload'

const real = globalThis.fetch
const realXhr = globalThis.XMLHttpRequest
const wait = globalThis.setTimeout
afterEach(() => { globalThis.fetch = real; globalThis.XMLHttpRequest = realXhr; globalThis.setTimeout = wait; setSystemTime(); useReadings.setState({ list: [], sending: {} }); useMe.setState({ me: null }) })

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

test('a person in two or more firms sees each project\'s firm by name, and a person in one firm sees none', async () => {
  const p = (id: string, firm: string) => ({ id, firm, name: id, role: 'editor', removable: false, run_id: 'r1', addedAt: '2026-12-21T10:00:00', posts: 1, hours: 1, changes: 0 }) as Listed
  const list = [p('brf-lonnen', 'f1'), p('kv-asken', 'f2')]
  useMe.setState({ me: { email: 'a@b.se', firms: [{ id: 'f1', name: 'Norrel AB', role: 'member' }, { id: 'f2', name: 'Söderel AB', role: 'member' }] } })
  api([], [list])
  await refreshProjects()
  expect(useReadings.getState().bolag).toEqual({ 'brf-lonnen': 'Norrel AB', 'kv-asken': 'Söderel AB' })
  expect(useReadings.getState().names).toEqual({ 'brf-lonnen': 'brf-lonnen', 'kv-asken': 'kv-asken' })

  useMe.setState({ me: { email: 'a@b.se', firms: [{ id: 'f1', name: 'Norrel AB', role: 'member' }] } })
  api([], [list])
  await refreshProjects()
  expect(useReadings.getState().bolag).toEqual({})
})

test('a private reading seen to end in this tab opens as done, even when the list that gives it as done does not answer', () => {
  const job = (state: string) => ({ id: 'bilia', run_id: 'r1', reading: { job: state, running: false, reason: null, end: null } }) as never
  useReadings.setState({ list: [job('running')], delivered: {} })
  expect(doneRun(useReadings.getState(), 'bilia')).toBeUndefined()
  useReadings.setState({ list: [job('completed')] })
  expect(doneRun(useReadings.getState(), 'bilia')).toBe('r1')
  useReadings.setState({ list: [], delivered: { bilia: { run_id: 'r2' } as never } })
  expect(doneRun(useReadings.getState(), 'bilia')).toBe('r2')
  useReadings.setState({ delivered: {} })
})

test('a stopped private reading that was continued is followed again, and an answer from before the stop does not revive it', async () => {
  const listed = (job: string, reason: string | null = null) => Response.json([{ id: 'bilia', run_id: 'r1', name: 'Bilia', firm: 'f1', role: 'owner',
    removable: false, reading: { job, reason, running: job === 'reading', end: null } }])
  const shown = () => useReadings.getState().list[0]?.reading.job
  let late: (answer: Response) => void = () => {}
  const answers = [Promise.resolve(listed('reading')), new Promise<Response>(r => { late = r }),
    Promise.resolve(listed('stopped', 'reader_failed')), Promise.resolve(listed('queued'))]
  globalThis.fetch = (() => answers.shift()) as unknown as typeof fetch
  await refreshProjects()
  const before = refreshProjects()
  await refreshProjects()
  late(listed('queued'))
  await before
  expect(shown()).toBe('stopped')
  await refreshProjects()
  expect(shown()).toBe('queued')
})
