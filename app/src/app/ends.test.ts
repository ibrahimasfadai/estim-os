// bun test src/app/ends.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import type { Unfinished } from '../projects'
import type { JobState, RunEvent } from './reading'
import { settle, tabTitle } from './ends'

const end = (outcome: RunEvent['outcome'], reason?: string): RunEvent => ({ at: '2026-12-17T10:00:00Z', step: 'run', event: 'end', outcome, reason })
const entry = (id: string, running: boolean, last: RunEvent | null = null): Unfinished =>
  ({ id, name: `Projekt ${id}`, run_id: 'r1', addedAt: '2026-12-17T09:00:00Z', removable: true, reading: { running, end: last } })

test('a reading seen running is told once when it ends, whether its result is listed or it stopped, and not when it is removed', () => {
  const list = [entry('a', true), entry('b', true), entry('c', true), entry('d', true), entry('e', false, end('cancelled'))]
  const first = settle([], list, [], 0)
  // a reading that had ended before it was seen running is not told
  expect(first).toEqual({ watched: ['a', 'b', 'c', 'd'].map((id) => ({ id, name: `Projekt ${id}`, run: 'r1' })), ended: [] })
  // a: finished and listed as a result; b: paused by the AI gateway; c: removed; d: no process and no end yet, as while
  // a deploy restarts the server, so not told yet
  const later = settle(first.watched, [entry('b', false, end('stopped', 'gateway')), entry('d', false)], ['a'], 10_000)
  expect(later).toEqual({
    watched: [{ id: 'd', name: 'Projekt d', run: 'r1', gone: 10_000 }],
    ended: [{ id: 'a', name: 'Projekt a', phase: 'done' }, { id: 'b', name: 'Projekt b', phase: 'paused' }],
  })
  expect(settle(later.watched, [entry('d', false, end('done'))], [], 20_000).ended).toEqual([{ id: 'd', name: 'Projekt d', phase: 'done' }])
})

test('a reading with no process and no end is told as stopped once it stays so for a minute, and not when it runs again before', () => {
  const watched = [{ id: 'd', name: 'Projekt d', run: 'r1' }]
  const gone = settle(watched, [entry('d', false)], [], 0)
  expect(settle(gone.watched, [entry('d', true)], [], 30_000)).toEqual({ watched, ended: [] })
  expect(settle(gone.watched, [entry('d', false)], [], 59_000).ended).toEqual([])
  expect(settle(gone.watched, [entry('d', false)], [], 60_000)).toEqual({ watched: [], ended: [{ id: 'd', name: 'Projekt d', phase: 'gone' }] })
})

test('a reading held for its bill has not ended: it stays watched and untold until it ends (D37 b)', () => {
  const job = (state: JobState, reason: string | null = null): Unfinished => ({ ...entry('a', false), reading: { running: false, end: null, job: state, reason } })
  const watched = [{ id: 'a', name: 'Projekt a', run: 'r1' }]
  expect(settle(watched, [job('stopped', 'reconciliation')], [], 0)).toEqual({ watched, ended: [] })
  expect(settle(watched, [job('reading')], [], 10_000)).toEqual({ watched, ended: [] })
  expect(settle(watched, [job('stopped', 'reader_failed')], [], 20_000)).toEqual({ watched: [], ended: [{ id: 'a', name: 'Projekt a', phase: 'failed' }] })
})

test('the tab says the latest end not seen, else the open project\'s reading, else the first, and its own name with none', () => {
  const running = [{ id: 'a', name: 'Brf Lönnen', phase: 'verification-queue' as const }, { id: 'b', name: 'Kv Sländan', phase: 'reading' as const }]
  expect(tabTitle([], running, null)).toBe('Läser · Brf Lönnen')
  expect(tabTitle([], running, 'b')).toBe('Läser · Kv Sländan')
  expect(tabTitle([{ id: 'c', name: 'Skolan', phase: 'paused' }, { id: 'd', name: 'Hallen', phase: 'done' }], running, 'b')).toBe('Inläst · Hallen')
  for (const phase of ['failed', 'cancelled', 'paused', 'gone'] as const) expect(tabTitle([{ id: 'c', name: 'Skolan', phase }], running, 'b')).toBe('Stannade · Skolan')
  expect(tabTitle([], [], 'b')).toBe('estim')
})
