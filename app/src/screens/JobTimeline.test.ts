// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { guidance, usd } from './JobTimeline'

const base = {
  state: 'reading' as const, processed: 0, reason: null,
  timeline: {
    now: '2026-12-20T08:03:00Z', submitted: '2026-12-20T08:00:00Z', progress: null,
    queue_seconds: null, first_source_ms: null, expired: false, refusal: null, sealed: null, finished: null,
    attempts: [{ phase: 'reading' as const, started: '2026-12-20T08:00:09Z', heartbeat: '2026-12-20T08:02:59Z',
      wait_seconds: 9, outcome: null, ended: null }],
  },
}

test('fresh heartbeats never dismiss missing progress, queue wait or a missing source', () => {
  expect(guidance(base)).toContain('framsteg')
  expect(guidance({ ...base, processed: 12, timeline: { ...base.timeline, progress: base.timeline.now } })).toContain('källa')
  expect(guidance({ ...base, state: 'queued', timeline: { ...base.timeline, queue_seconds: 130 } })).toContain('kön')
  expect(guidance({ ...base, timeline: { ...base.timeline, first_source_ms: 500, progress: base.timeline.now } })).toBeNull()
})

test('expired lease, cumulative refusal, and missing bill have different actions', () => {
  const timeline = { ...base.timeline, expired: true }
  expect(guidance({ ...base, state: 'queued', timeline })).toContain('avbrutits')
  expect(guidance({ ...base, state: 'queued', timeline: { ...timeline, queue_seconds: 120 } })).toContain('Kontakta Estim')
  expect(guidance({ ...base, state: 'stopped', reason: 'reader_failed', timeline: { ...timeline, refusal: 'experiment' } })).toContain('totala')
  expect(guidance({ ...base, state: 'stopped', reason: 'reconciliation', timeline })).toContain('debitering')
})

test('USD uses Swedish precision without losing tiny amounts or inventing a charge', () => {
  expect(usd('0.000131669999999999987')).toBe('0,00013167 USD')
  expect(usd('12345.6000000000001')).toBe('12\u00a0345,6 USD')
  expect(usd('0.0000000001')).toBe('0,0000000001 USD')
  expect(usd('0.000000000001')).toBe('< 0,0000000001 USD')
  expect(usd('0.0000000000000')).toBe('0 USD')
  expect(usd(null)).toBe('Okänt belopp')
})
