// bun test src/app/sidebar.test.tsx
// The sidebar's recent projects in private mode, drawn to HTML: what a tender with no result says under its name, and
// how the one that is open stands out (map §1.1, D18 a, D28 a).
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterAll, expect, mock, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import { bindSession, type Unsent } from '../projects'
import type { ProjectId } from '../types/bundle'
import type { JobState } from './reading'
import { useReadings, type Observed } from './readings'

// the sidebar asks the browser how wide the window is; no browser draws here
const ui = await import('./ui')
mock.module('./ui', () => ({ ...ui, useNarrow: () => false }))
const { default: Sidebar } = await import('./Sidebar')

const unsent = (id: string): Unsent => ({ id: id as ProjectId, name: `Projekt ${id}`, run_id: null, addedAt: '2026-12-22T09:00:00Z', removable: false, upload: 'open' })
const reading = (id: string, job: JobState, reason: string | null = null): Observed =>
  ({ id: id as ProjectId, name: `Projekt ${id}`, run_id: 'r1', addedAt: '2026-12-22T08:00:00Z', removable: false, reading: { running: false, end: null, job, reason } })

/** The sidebar at `path`, and the opening tag and text of each project row by id. */
function draw(path: string): Record<string, string> {
  const html = renderToStaticMarkup(<MemoryRouter initialEntries={[path]}><Sidebar /></MemoryRouter>)
  return Object.fromEntries(html.split('data-testid="nav-project-').slice(1).map((part) => [part.slice(0, part.indexOf('"')), part.slice(0, part.indexOf('</button>'))]))
}

bindSession('person', () => {})
// React draws a zustand store to HTML from its first state, so the tenders go there, and back after.
const first = useReadings.getInitialState(), was = { ...first }
Object.assign(first, { loaded: true, unsent: [unsent('u')], list: [reading('s', 'stopped', 'reader_failed'), reading('q', 'queued')] })
afterAll(() => Object.assign(first, was))

test('an upload whose files are not all sent reads as its Nästa steg in the list and on Start, not as its status', () => {
  const rows = draw('/projekt')
  expect(rows.u).toContain('Ladda upp underlaget')
  expect(rows.u).not.toContain('>Ny<')
})

test('an open tender with no result is a dark pill, and the rows not open are not', () => {
  for (const id of ['s', 'q']) {
    const rows = draw(`/p/${id}/oversikt`)
    expect(rows[id]).toContain('background:var(--primary)')
    for (const other of ['s', 'q', 'u'].filter((x) => x !== id)) expect(rows[other]).not.toContain('background:var(--primary)')
  }
})
