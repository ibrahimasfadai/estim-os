// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { managedNote } from './ManagedReading'

test('interrupted workers and full scratch direct the estimator to support without inviting a new charge', () => {
  const stopped = { state: 'stopped' as const, reason: 'reader_failed', failure: { reason: 'worker-capacity' }, total: null }
  const interrupted = managedNote({ ...stopped, reason: 'attempts_exhausted', failure: null })
  const capacity = managedNote(stopped)
  expect(managedNote({ ...stopped, reason: 'invalid_input' })).toBe(capacity)
  expect(interrupted).not.toBe(capacity)
  for (const note of [interrupted, capacity]) {
    expect(note).toContain('Kontakta Estim')
    expect(note).not.toMatch(/dela upp|ladda upp|försök igen/i)
  }
  expect(managedNote({ ...stopped, reason: 'reconciliation' })).toContain('debiteringen')
  expect(managedNote({ ...stopped, failure: { reason: 'too-large' } })).toContain('Dela upp filerna')
})
