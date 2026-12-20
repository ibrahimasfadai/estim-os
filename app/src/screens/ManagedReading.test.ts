// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { fileStop, managedNote } from './ManagedReading'

test('interrupted workers and full scratch direct the estimator to support without inviting a new charge', () => {
  const stopped = { state: 'stopped' as const, reason: 'reader_failed', failure: { reason: 'worker-capacity' }, total: null, steps: 0 }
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

const stopped = {
  state: 'stopped' as const, reason: 'reader_failed', failure: { step: 'intake', reason: 'unsupported' },
  own: true, steps: 0, files: [
    { name: 'Kopia.pdf', kind: 'duplicate' as const, bytes: 42, pages: 0 },
    { name: 'Plan.pdf', kind: 'pdf' as const, bytes: 42, pages: 1 },
    { name: 'Entré/Plan.pdf', kind: 'unread' as const, reason: 'broken' as const, bytes: 1, pages: 0 },
  ],
}

test('only a confirmed file stop can direct the owner to submit a complete new tender', () => {
  const diagnosis = fileStop(stopped)
  expect(diagnosis?.issues.map(i => i.name)).toEqual(['Entré/Plan.pdf'])
  expect(diagnosis?.upload).toBe(true)
  expect(fileStop({ ...stopped, own: false })?.upload).toBe(false)
  expect(fileStop({ ...stopped, steps: 1 })?.upload).toBe(false)
  expect(fileStop({ ...stopped, steps: 1 })?.note).toContain('Skicka inte in igen')
  expect(fileStop({ ...stopped, files: [] })?.upload).toBe(false)
  for (const reason of ['reconciliation', 'cancelled', 'recovery_hold', 'revoked', 'provider_refused', 'attempts_exhausted']) {
    expect(fileStop({ ...stopped, reason })).toBeUndefined()
  }
  expect(fileStop({ ...stopped, state: 'reading' })).toBeUndefined()
  expect(fileStop({ ...stopped, failure: { reason: 'worker-capacity' } })).toBeUndefined()
  expect(fileStop({ ...stopped, failure: { reason: 'record' } })).toBeUndefined()
})

test('a zip over the unpacking limit must not suggest omitting any files', () => {
  const issue = { name: 'Ritningar.zip', bytes: 42, pages: 0, kind: 'unread' as const, reason: 'zip-large' as const }
  const diagnosis = fileStop({ ...stopped, files: [issue] })
  expect(diagnosis?.issues[0]?.text).toContain('för stor')
  expect(diagnosis?.issues[0]?.text).not.toContain('de filer som behövs')
})

test('only the named single-page size limit identifies an oversized file', () => {
  const failure = { step: 'intake', reason: 'too-large', file: 'Plan.pdf' }
  const diagnosis = fileStop({ ...stopped, failure })
  expect(diagnosis?.issues.map(i => i.name)).toEqual(['Plan.pdf'])
  expect(diagnosis?.issues[0]?.text).toContain('för stor')
  expect(fileStop({ ...stopped, failure: { step: 'intake', reason: 'too-large' } })).toBeUndefined()
  expect(managedNote({ ...stopped, total: 1, steps: 1, failure: { reason: 'too-large' } })).toContain('Skicka inte in igen')
})

test('a missing or changed object is a storage stop before and after sealing', () => {
  const failure = { reason: 'input-unavailable', file: 'Plan.pdf' }
  for (const reason of ['invalid_input', 'reader_failed']) {
    const diagnosis = fileStop({ ...stopped, failure, reason, files: null })
    expect(diagnosis?.issues.map(i => i.name)).toEqual(['Plan.pdf'])
    expect(diagnosis?.upload).toBe(false)
    expect(diagnosis?.note).toContain('Kontakta Estim')
    expect(diagnosis?.note).not.toMatch(/filformat|dela upp|ladda upp|försök igen/i)
  }
})
