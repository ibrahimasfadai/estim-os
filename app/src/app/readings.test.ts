// bun test src/app/readings.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import { PHASE, uploadPhase } from './reading'
import { send, useReadings } from './readings'
import type { Drop } from './upload'

const real = globalThis.fetch
afterEach(() => { globalThis.fetch = real; useReadings.setState({ list: [], sending: {} }) })

const drop: Drop = { name: 'Brf Lönnen', files: [{ path: 'Beskrivning.pdf', file: new File(['%PDF'], 'Beskrivning.pdf') }] }
/** The API answers each upload with the next status; 0 is no answer at all. The slugs the uploads were sent under. */
function api(...answers: number[]): string[] {
  const sent: string[] = []
  globalThis.fetch = (async (url: string) => {
    sent.push(new URL(url, 'http://x').pathname.split('/').pop()!)
    const status = answers.shift() ?? 500
    if (!status) throw new TypeError('no answer')
    return new Response(JSON.stringify(status === 202 ? { run_id: '20261212-180000' } : { error: 'refused' }), { status })
  }) as typeof fetch
  return sent
}

test('an upload refused for anything but a taken name is sent once and stays as files that did not arrive', async () => {
  for (const refused of [413, 400, 500, 0]) {
    const sent = api(refused)
    useReadings.setState({ sending: { 'brf-lonnen': { name: drop.name, drop, failed: null } } })
    const opened: string[] = []
    await send('brf-lonnen', (s) => opened.push(s))
    expect({ refused, sent, opened, failed: useReadings.getState().sending['brf-lonnen']?.failed }).toEqual({ refused, sent: ['brf-lonnen'], opened: [], failed: refused })
  }
  // a taken name is the one refusal passed by: the next slug is opened and read
  const sent = api(409, 202)
  useReadings.setState({ sending: { 'brf-lonnen': { name: drop.name, drop, failed: null } } })
  const opened: string[] = []
  await send('brf-lonnen', (s) => opened.push(s))
  expect({ sent, opened, reading: useReadings.getState().list.map((r) => r.id) }).toEqual({ sent: ['brf-lonnen', 'brf-lonnen-2'], opened: ['brf-lonnen-2'], reading: ['brf-lonnen-2'] })
})

test('an upload whose reading could not start says so, and is sent again under the same name', async () => {
  const sent = api(503, 202)
  useReadings.setState({ sending: { 'brf-lonnen': { name: drop.name, drop, failed: null } } })
  const opened: string[] = []
  await send('brf-lonnen', (s) => opened.push(s))
  const failed = useReadings.getState().sending['brf-lonnen']?.failed ?? null
  expect(PHASE[uploadPhase(failed)]).toMatchObject({ title: 'Läsningen kunde inte starta', note: 'Det beror inte på filerna, och inget är sparat. Försök igen om en stund.', act: 'upload' })
  await send('brf-lonnen', (s) => opened.push(s))
  expect({ sent, opened, reading: useReadings.getState().list.map((r) => r.id) }).toEqual({ sent: ['brf-lonnen', 'brf-lonnen'], opened: [], reading: ['brf-lonnen'] })
})
