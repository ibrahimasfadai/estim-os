// bun test src/app/progress.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import type { Progress } from '../projects'
import { card, isPaused, stopped, summary } from './progress'
import type { FileCheck } from './reading'

const FILES: FileCheck[] = [
  { name: 'A/Rambeskrivning.pdf', bytes: 1, kind: 'pdf', pages: 33 },
  { name: 'A/Plan 5.pdf', bytes: 1, kind: 'pdf', pages: 1, ocr_drawings: 1 },
  { name: 'Lista.xlsx', bytes: 1, kind: 'xlsx', pages: 2 },
  { name: 'B/Rambeskrivning.pdf', bytes: 1, kind: 'duplicate', pages: 0, duplicate_of: 'A/Rambeskrivning.pdf' },
]
const job = (over: Partial<Progress>): Progress => ({
  state: 'reading', running: true, run_id: 'r', tender: 't', own: true, reason: null, steps: 0, step: null, refusal: null,
  resumable: false, failure: null, total_bytes: 400, verified_bytes: 400, total_files: 3, processed: 0, total: 36, read: {}, files: FILES, ...over,
})
const subs = (c: ReturnType<typeof card>) => c.rows.map(r => [r.name, r.sub, r.mark])
const steps = (c: ReturnType<typeof card>) => c.steps.map(s => s.mark)

test('before the file check the card unpacks the upload', () => {
  const c = card(job({ state: 'pending_verification', files: null, total: null, verified_bytes: 100 }))
  expect([c.heading, c.percent, c.unpack, c.rows, steps(c)])
    .toEqual(['Packar upp', 2, { text: '3 filer i uppladdningen', done: false }, [], ['wait', 'wait', 'wait']])
  expect(card(job({ state: 'queued', files: null, total: null })).percent).toBe(8)
})

test('once every byte is checked the unpack line is done while the reading waits for a reader (D49 b)', () => {
  expect(card(job({ state: 'queued', files: null, total: null })).unpack).toEqual({ text: '3 filer i uppladdningen', done: true })
  expect(card(job({ state: 'pending_verification', files: null, total: null, verified_bytes: 399 })).unpack.done).toBe(false)
  expect(card(job({ state: 'pending_verification', files: null, total: null, total_bytes: 0, verified_bytes: 0 })).unpack.done).toBe(false)
})

test('while files are read the card names the file and its page', () => {
  const c = card(job({ processed: 20, read: { 'A/Rambeskrivning.pdf': 20 } }))
  expect([c.heading, c.percent, c.unpack]).toEqual(['Läser fil 1 av 3', 42, { text: '4 filer i uppladdningen', done: true }])
  expect(subs(c)).toEqual([
    ['Rambeskrivning.pdf', 'Sida 21 av 33', 'active'],
    ['Plan 5.pdf', 'Ritning', 'wait'],
    ['Lista.xlsx', 'Lista', 'wait'],
    ['Rambeskrivning.pdf', 'Kopia av Rambeskrivning.pdf', 'wait'],
  ])
  expect(c.rows[0].part).toBeCloseTo(20 / 33)
  const later = card(job({ processed: 34, read: { 'A/Rambeskrivning.pdf': 33, 'A/Plan 5.pdf': 1 } }))
  expect([later.heading, ...subs(later).map(r => r[1])])
    .toEqual(['Läser fil 3 av 3', '33 sidor lästa', 'Skannad ritning, läst ur bilden', 'Läser raderna', 'Kopia av Rambeskrivning.pdf'])
  expect(later.rows[3].mark).toBe('done')
})

test('after the last page the card names the step the reading has reached', () => {
  const read = { 'A/Rambeskrivning.pdf': 33, 'A/Plan 5.pdf': 1, 'Lista.xlsx': 2 }
  const waiting = card(job({ processed: 36, read }))
  expect([waiting.heading, waiting.percent, steps(waiting)]).toEqual(['Bygger kalkylen', 70, ['wait', 'wait', 'wait']])
  const building = card(job({ processed: 36, read, step: 'build' }))
  expect([building.heading, building.percent, steps(building)]).toEqual(['Bygger kalkylen', 80, ['done', 'active', 'wait']])
  expect(building.steps.map(s => s.label)).toEqual(['Hittar projektuppgifter', 'Bygger kalkylen', 'Kopplar posterna till underlaget'])
  expect(subs(building).map(r => r[2])).toEqual(['done', 'done', 'done', 'done'])
})

test("the facts step shows the prototype's grey detail once it is done, and no other step does (map §6.1)", () => {
  const read = { 'A/Rambeskrivning.pdf': 33, 'A/Plan 5.pdf': 1, 'Lista.xlsx': 2 }
  const facts = { label: 'Hittar projektuppgifter', mark: 'done', detail: 'Projektnamn, beställare, adress och sista anbudsdag' }
  expect(card(job({ processed: 36, read, step: 'facts' })).steps).toEqual([
    { label: 'Hittar projektuppgifter', mark: 'active' },
    { label: 'Bygger kalkylen', mark: 'wait' },
    { label: 'Kopplar posterna till underlaget', mark: 'wait' },
  ])
  expect(card(job({ processed: 36, read, step: 'build' })).steps).toEqual([
    facts,
    { label: 'Bygger kalkylen', mark: 'active' },
    { label: 'Kopplar posterna till underlaget', mark: 'wait' },
  ])
  expect(card(job({ state: 'completed', running: false, step: 'link' })).steps).toEqual([
    facts,
    { label: 'Bygger kalkylen', mark: 'done' },
    { label: 'Kopplar posterna till underlaget', mark: 'done' },
  ])
})

test('a finished reading is read in full', () => {
  const c = card(job({ state: 'completed', running: false, processed: 36, read: {}, step: 'link', steps: 8 }))
  expect([c.heading, c.percent, c.done, steps(c)]).toEqual(['Underlaget är inläst', 100, true, ['done', 'done', 'done']])
  expect(subs(c).map(r => r[1])).toEqual(['33 sidor lästa', 'Skannad ritning, läst ur bilden', 'Lista · alla rader lästa', 'Kopia av Rambeskrivning.pdf'])
})

test('a reading that waits for its bill pauses without a spinner', () => {
  const s = job({ state: 'stopped', running: false, reason: 'reconciliation', processed: 36, step: 'facts',
    read: { 'A/Rambeskrivning.pdf': 33, 'A/Plan 5.pdf': 1, 'Lista.xlsx': 1 } })
  const c = card(s)
  expect([isPaused(s), c.heading, c.paused, steps(c)]).toEqual([true, 'Läsningen är pausad', true, ['wait', 'wait', 'wait']])
  expect(c.rows.some(r => r.mark === 'active')).toBe(false)
  expect(isPaused({ state: 'stopped', reason: 'cancelled' })).toBe(false)
})

test('a reading whose lease ran out waits under the waiting heading and keeps what it read', () => {
  const mid = card(job({ state: 'queued', running: false, processed: 20, read: { 'A/Rambeskrivning.pdf': 20 } }))
  expect([mid.heading, mid.percent, subs(mid).map(r => r[2]), steps(mid)])
    .toEqual(['Packar upp', 42, ['wait', 'wait', 'wait', 'wait'], ['wait', 'wait', 'wait']])
  const read = { 'A/Rambeskrivning.pdf': 33, 'A/Plan 5.pdf': 1, 'Lista.xlsx': 2 }
  const after = card(job({ state: 'queued', running: false, processed: 36, read, step: 'build' }))
  expect([after.heading, after.percent, subs(after).map(r => r[2]), steps(after)])
    .toEqual(['Packar upp', 80, ['done', 'done', 'done', 'done'], ['done', 'wait', 'wait']])
})

const stop = (over: Partial<Progress>) => stopped(job({ state: 'stopped', running: false, ...over }))

test('a stopped reading says only what the estimator can fix', () => {
  expect(stop({ reason: 'cancelled', steps: 3 })).toEqual({ heading: 'Läsningen är stoppad', rows: [], upload: true })
  expect(stop({ reason: 'cancelled', own: false })).toEqual({ heading: 'Läsningen är stoppad', rows: [], upload: false })
  expect(stop({ reason: 'reader_failed', refusal: 'day', failure: { reason: 'gateway' } }))
    .toEqual({ heading: 'Läsningen stannade', rows: [], upload: false })
  expect(stop({ reason: 'reader_failed', failure: { reason: 'too-large' } }))
    .toEqual({ heading: 'Läsningen stannade', line: 'En del av underlaget är för stor.', rows: [], upload: true })
  expect(stop({ reason: 'reader_failed', steps: 2, failure: { reason: 'too-large' } }))
    .toEqual({ heading: 'Läsningen stannade', rows: [], upload: false })
  expect(stop({ reason: 'invalid_input', failure: { reason: 'input-unavailable', file: 'A/Plan 5.pdf' } }))
    .toEqual({ heading: 'Läsningen stannade', rows: [], upload: true })
  expect(stop({ reason: 'attempts_exhausted', own: false })).toEqual({ heading: 'Läsningen stannade', rows: [], upload: false })
})

test('a stopped reading that can go on is continued, not uploaded again', () => {
  const on = { heading: 'Läsningen stannade', rows: [], upload: false, resume: true }
  expect(stop({ reason: 'reader_failed', resumable: true, steps: 57, failure: { step: 'list-3', reason: 'incomplete' } })).toEqual(on)
  expect(stop({ reason: 'reader_failed', resumable: true, refusal: 'day', failure: { reason: 'gateway' } })).toEqual(on)
  expect(stop({ reason: 'attempts_exhausted', resumable: true })).toEqual(on)
  expect(stop({ reason: 'provider_refused', resumable: true })).toEqual(on)
})

test('files that stopped the reading are listed with why each is not read', () => {
  const files: FileCheck[] = [
    { name: 'Plan garage.dwg', bytes: 1, kind: 'unread', pages: 0, reason: 'dwg' },
    { name: 'Trasig.xlsx', bytes: 1, kind: 'unread', pages: 0, reason: 'broken' },
    { name: 'Beskrivning.pdf', bytes: 1, kind: 'pdf', pages: 2 },
  ]
  const s = stop({ reason: 'reader_failed', files, failure: { step: 'intake', reason: 'unsupported' } })
  expect([s.heading, s.upload, s.rows.map(r => [r.name, r.icon, r.sub, r.mark])]).toEqual(['Underlaget är inte komplett', true, [
    ['Plan garage.dwg', 'drw', 'Ritning · DWG läses inte', 'warn'],
    ['Trasig.xlsx', 'lst', 'Excel · går inte att öppna', 'warn'],
  ]])
  const large = stop({ reason: 'reader_failed', files, failure: { step: 'intake', reason: 'too-large', file: 'Beskrivning.pdf' } })
  expect(large.rows.map(r => r.sub)).toEqual(['PDF · en sida är för stor'])
  expect(stop({ reason: 'reader_failed', files: [], failure: { step: 'intake', reason: 'unsupported' } }))
    .toEqual({ heading: 'Läsningen stannade', rows: [], upload: true })
})

test('a finished reading counts its Excel files as lists, not pages (reference design §6.1)', () => {
  expect(summary(job({ state: 'completed', running: false })).line).toBe('4 av 4 filer lästa · 34 sidor · 1 lista')
})
