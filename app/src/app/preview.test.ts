// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { ReadingPreview } from '../screens/ReadingPreview'
import type { RunEvent, RunStatus } from './reading'
import { currentPreview, type Preview } from './preview'

const start: RunEvent = { at: '2026-01-01T10:00:00Z', step: 'run', event: 'start' }
const status: RunStatus = { run_id: 'r1', running: true, events: [start, { ...start, step: 'frame' }], now: start.at, files: null }
const preview: Preview = { slug: 'test', run_id: 'r1', attempt: 'a', version: 'v1', rows: [], docs: [], processed: 1, total: 3 }
const docs = [{ id: 'D1', name: 'Bilaga', printed: false }]
const ref: Preview['rows'][number]['refs'][number] = {
  d: 'D1', name: 'Bilaga.pdf', q: 'Eluttag', p: 1, line: 1, endLine: 1, ocr: false, ar: 1.5, boxes: [[1, 2, 3, 4]],
}
const tally = { what: 'Uttag enligt D1', n: 2.5, how: 'Räknat på D1', countSource: true, refs: [ref] }

test('provisional counts can arrive before requirements and unknown stays distinct from zero', () => {
  const data = { ...preview, docs, tallies: [tally, { ...tally, n: null }, { ...tally, n: 0, countSource: false }] }
  expect(currentPreview('test', 'r1', { ...status, preview: data })).toBe(data)
  const render = (preview: Preview) => renderToStaticMarkup(createElement(ReadingPreview, { preview }))
  const counts = render(data)
  expect(counts).toContain('Preliminära mängder')
  expect(counts).toContain('Antalen är inte bekräftade')
  expect(counts).toContain('Uttag enligt Bilaga')
  expect(counts).toContain('Räknat på Bilaga')
  expect(counts).toContain('Föreslaget antal')
  expect(counts).toContain('Angiven antalskälla')
  expect(counts).toContain('Ingen särskild antalskälla')
  expect(counts).toContain('2,5')
  expect(counts).toContain('Okänt antal')
  expect(counts).toContain('>0<')
  expect(counts).toContain('Bilaga.pdf · sida 1')
  expect(counts).not.toContain('Preliminär kravlista')
  expect(counts).not.toContain('<input')
  const rows = [{ text: 'Montera uttag', refs: [ref] }]
  expect(render({ ...data, rows })).toContain('Montera uttag')
  const legacy = render({ ...preview, docs, rows })
  expect(legacy).toContain('Preliminär kravlista')
  expect(legacy).not.toContain('Preliminära mängder')
})

test('a snapshot is used only on its own project and run while the reader is active', () => {
  const s = { ...status, preview }
  expect(currentPreview('test', 'r1', s)).toBe(preview)
  expect(currentPreview('other', 'r1', s)).toBeUndefined()
  expect(currentPreview('test', 'r2', s)).toBeUndefined()
  expect(currentPreview('test', 'r1', { ...s, preview: { ...preview, run_id: 'r0' } })).toBeUndefined()
  expect(currentPreview('test', 'r1', { ...s, running: false })).toBeUndefined()
  expect(currentPreview('test', 'r1', { ...s, events: [] })).toBeUndefined()
  for (const outcome of ['cancelled', 'failed', 'stopped', 'done', 'refused'] as const) {
    const events: RunEvent[] = [start, { ...start, event: 'end', outcome }]
    expect(currentPreview('test', 'r1', { ...s, events })).toBeUndefined()
  }
})

test('only an explicit match keeps a previous snapshot and a retry can start over', () => {
  const s = { ...status, preview: preview.version }
  expect(currentPreview('test', 'r1', s, preview)).toBe(preview)
  expect(currentPreview('test', 'r1', { ...s, attempt: 'b' }, preview)).toBeUndefined()
  expect(currentPreview('test', 'r1', { ...status, attempt: 'b', preview })).toBeUndefined()
  expect(currentPreview('test', 'r1', s)).toBeUndefined()
  expect(currentPreview('test', 'r1', status, preview)).toBeUndefined()
  expect(currentPreview('test', 'r1', { ...s, preview: 'v2' }, preview)).toBeUndefined()
  const events: RunEvent[] = [start, { ...start, event: 'end', outcome: 'cancelled' }, start]
  const fresh = { ...preview, version: 'v3', attempt: 'b' }
  expect(currentPreview('test', 'r1', { ...status, events }, preview)).toBeUndefined()
  expect(currentPreview('test', 'r1', { ...status, events, preview: fresh }, preview)).toBe(fresh)
})

test('a malformed snapshot retires only the optional list, even when it arrives after a valid one', () => {
  for (const bad of [{ rows: null }, { rows: [null] }, { docs: [null] }, { version: null }, { processed: '1' },
    { tallies: null }, { tallies: [null] }, { tallies: [{ ...tally, refs: [] }] },
    { tallies: [{ ...tally, countSource: 'false' }] },
    { tallies: [{ ...tally, text: {} }] },
    { tallies: [{ ...tally, refs: [{ ...ref, d: 'D2' }] }] }, { tallies: [{ ...tally, how: null }] },
    { tallies: [{ ...tally, what: '' }] }, ...[undefined, -1, Infinity, true, '6'].map((n) => ({ tallies: [{ ...tally, n }] })),
    { rows: [{ text: 'Montera', refs: null }] }, { rows: [{ text: 'Montera', refs: [null] }] },
    { rows: [{ text: 'Montera', refs: [{ ...ref, boxes: [[1, 2, 3, null]] }] }] }]) {
    const invalid = { ...preview, docs, ...bad } as unknown as Preview
    expect(currentPreview('test', 'r1', { ...status, preview: invalid }, preview)).toBeUndefined()
  }
})
