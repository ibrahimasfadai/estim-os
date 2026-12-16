// bun test src/app/readings.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import type { Listed } from '../projects'
import { PHASE, uploadPhase } from './reading'
import { send, useReadings } from './readings'
import type { Drop } from './upload'

const real = globalThis.fetch
afterEach(() => { globalThis.fetch = real; useReadings.setState({ list: [], sending: {} }) })

const drop: Drop = { name: 'Brf Lönnen', files: [{ path: 'Beskrivning.pdf', file: new File(['%PDF'], 'Beskrivning.pdf') }] }
/** The API answers each upload with the next status, 0 being no answer at all, and each read of the project list with
 * the next list, null being no answer. The slugs the uploads were sent under. */
function api(answers: number[], lists: (Listed[] | null)[] = []): string[] {
  const sent: string[] = []
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (init?.method !== 'POST') {
      const list = lists.shift()
      if (!list) throw new TypeError('no answer')
      return Response.json(list)
    }
    sent.push(new URL(url, 'http://x').pathname.split('/').pop()!)
    const status = answers.shift() ?? 500
    if (!status) throw new TypeError('no answer')
    return new Response(JSON.stringify(status === 202 ? { run_id: '20261212-180000' } : { error: 'refused' }), { status })
  }) as typeof fetch
  return sent
}

test('an upload refused for anything but a taken name is sent once and stays as files that did not arrive', async () => {
  for (const refused of [413, 400, 500, 0, 502]) {
    const sent = api([refused], [[]])
    useReadings.setState({ sending: { 'brf-lonnen': { name: drop.name, drop, failed: null } } })
    const opened: string[] = []
    await send('brf-lonnen', (s) => opened.push(s))
    expect({ refused, sent, opened, failed: useReadings.getState().sending['brf-lonnen']?.failed }).toEqual({ refused, sent: ['brf-lonnen'], opened: [], failed: refused })
  }
  // a taken name is the one refusal passed by: the next slug is opened and read
  const sent = api([409, 202])
  useReadings.setState({ sending: { 'brf-lonnen': { name: drop.name, drop, failed: null } } })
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
    useReadings.setState({ list: [], sending: { 'brf-lonnen': { name: drop.name, drop, failed: null } } })
    const opened: string[] = []
    await send('brf-lonnen', (s) => opened.push(s))
    const { sending, list } = useReadings.getState()
    expect({ away, sent, opened, sending, reading: list.map((r) => r.id) }).toEqual({ away, sent: ['brf-lonnen'], opened: [], sending: {}, reading: ['brf-lonnen'] })
  }
})

test('an upload whose reading could not start says so, and is sent again under the same name', async () => {
  const sent = api([503, 202])
  useReadings.setState({ sending: { 'brf-lonnen': { name: drop.name, drop, failed: null } } })
  const opened: string[] = []
  await send('brf-lonnen', (s) => opened.push(s))
  const failed = useReadings.getState().sending['brf-lonnen']?.failed ?? null
  expect(PHASE[uploadPhase(failed)]).toMatchObject({ title: 'Läsningen kunde inte starta', note: 'Det beror inte på filerna, och inget är sparat. Försök igen om en stund.', act: 'upload' })
  await send('brf-lonnen', (s) => opened.push(s))
  expect({ sent, opened, reading: useReadings.getState().list.map((r) => r.id) }).toEqual({ sent: ['brf-lonnen', 'brf-lonnen'], opened: [], reading: ['brf-lonnen'] })
})
