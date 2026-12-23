// bun test src/app/ends.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import type { Unfinished } from '../projects'
import type { JobState } from './reading'
import { settle, tabTitle } from './ends'

const entry = (id: string, job: JobState, reason: string | null = null): Unfinished =>
  ({ id, name: `Projekt ${id}`, run_id: 'r1', addedAt: '2026-12-17T09:00:00Z', removable: false, reading: { running: job === 'reading', job, reason } })
const watched = (...ids: string[]) => ids.map((id) => ({ id, name: `Projekt ${id}` }))

test('a reading seen running is told once when it ends, whether its result is listed or it stopped, and not when it is removed', () => {
  const list = [entry('a', 'reading'), entry('b', 'queued'), entry('c', 'pending_verification'), entry('e', 'stopped', 'cancelled')]
  const first = settle([], list, [])
  // a reading that had ended before it was seen running is not told
  expect(first).toEqual({ watched: watched('a', 'b', 'c'), ended: [] })
  // a: finished and listed as a result; b: stopped; c: removed
  expect(settle(first.watched, [entry('b', 'stopped', 'reader_failed')], ['a'])).toEqual({
    watched: [], ended: [{ id: 'a', name: 'Projekt a', phase: 'done' }, { id: 'b', name: 'Projekt b', phase: 'failed' }],
  })
})

test('a reading held for its bill has not ended: it stays watched and untold until it ends (D37 b)', () => {
  expect(settle(watched('a'), [entry('a', 'stopped', 'reconciliation')], [])).toEqual({ watched: watched('a'), ended: [] })
  expect(settle(watched('a'), [entry('a', 'reading')], [])).toEqual({ watched: watched('a'), ended: [] })
  expect(settle(watched('a'), [entry('a', 'stopped', 'reader_failed')], [])).toEqual({ watched: [], ended: [{ id: 'a', name: 'Projekt a', phase: 'failed' }] })
})

test('the tab says the latest end not seen, else the open project\'s reading, else the first, and its own name with none', () => {
  const running = [{ id: 'a', name: 'Brf Lönnen', phase: 'verification-queue' as const }, { id: 'b', name: 'Kv Sländan', phase: 'reading' as const }]
  expect(tabTitle([], running, null)).toBe('Läser · Brf Lönnen')
  expect(tabTitle([], running, 'b')).toBe('Läser · Kv Sländan')
  expect(tabTitle([{ id: 'c', name: 'Skolan', phase: 'failed' }, { id: 'd', name: 'Hallen', phase: 'done' }], running, 'b')).toBe('Inläst · Hallen')
  for (const phase of ['failed', 'cancelled'] as const) expect(tabTitle([{ id: 'c', name: 'Skolan', phase }], running, 'b')).toBe('Stannade · Skolan')
  expect(tabTitle([], [], 'b')).toBe('estim')
})
