// bun test src/screens/private.test.tsx
// The private reading screen before its first status reply, and Nytt projekt for an upload reopened and for a person
// in two firms, drawn to HTML as they first render.
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import type { ReactNode } from 'react'
import type { ProjectId } from '../types/bundle'
import type { JobState } from '../app/reading'
import type { Upload } from '../app/privateUpload'
import { handOver, takeDropped } from '../app/dropped'
import { useMe, type Firm } from '../app/me'
import ManagedReading from './ManagedReading'
import PrivateUpload, { Saved } from './PrivateUpload'

const real = { location: globalThis.location }
// React draws a zustand store to HTML from its first state, so the person goes there, and back after.
const me = useMe.getInitialState()
afterEach(() => { Object.assign(globalThis, real); takeDropped(); me.me = null })

const draw = (node: ReactNode) => renderToStaticMarkup(<MemoryRouter>{node}</MemoryRouter>)
const count = (html: string, part: string) => html.split(part).length - 1

test('before the first status reply only a waiting reading shows its card, with the waiting heading (D45 b)', () => {
  const opened = (job: JobState, reason: string | null = null) =>
    draw(<ManagedReading entry={{ id: 't' as ProjectId, run_id: 'r1', reading: { running: false, job, reason } }} />)
  for (const job of ['pending_verification', 'queued'] as const) {
    expect(opened(job)).toContain('data-testid="reading-card"')
    expect(opened(job)).toContain('Packar upp')
  }
  for (const [job, reason] of [['reading', null], ['completed', null], ['stopped', 'reader_failed'], ['stopped', 'reconciliation']] as const) {
    expect(opened(job, reason)).not.toContain('data-testid="reading-card"')
  }
})

test('an upload reopened lists its first five files and folds the rest, as a new pick does (map §5)', () => {
  const upload = (n: number): Upload => ({
    tender: 't', firm: 'f', name: 'Underlag', run_id: null, state: 'open',
    files: Array.from({ length: n }, (_, i) => ({ path: `Mapp/F${String(i).padStart(3, '0')}.pdf`, size: 10, digests: ['d'], version: 'v', accepted: i % 2 })),
  })
  const folded = draw(<Saved upload={upload(102)} more={false} onMore={() => {}} />)
  expect([count(folded, '.pdf</div>'), folded.includes('97 filer till'), folded.includes('F005.pdf')]).toEqual([5, true, false])
  const open = draw(<Saved upload={upload(102)} more onMore={() => {}} />)
  expect([count(open, '.pdf</div>'), open.includes('Visa färre')]).toEqual([102, true])
  const few = draw(<Saved upload={upload(5)} more={false} onMore={() => {}} />)
  expect([count(few, '.pdf</div>'), few.includes('filer till'), few.includes('Visa färre')]).toEqual([5, false, false])
})

test('a person in two firms picks the firm in a Bolag select before the tender can be read; with one firm nothing asks (D22 b)', () => {
  Object.assign(globalThis, { location: { search: '', href: '' } })
  const firm = (id: string): Firm => ({ id, name: `Bolag ${id}`, role: 'member', upload: true })
  const chosen = () => {
    handOver({ name: 'Underlag', files: [{ path: 'Underlag/A.pdf', file: new File(['x'], 'A.pdf') }] })
    return draw(<PrivateUpload />)
  }
  me.me = { email: 'e@example.test', id: 'p1', session: 's1', firms: [firm('a'), firm('b'), { ...firm('c'), upload: false }] }
  const two = chosen()
  expect(two).toContain('>Bolag<select')
  expect(two).toContain('<option value="" disabled="" selected="">Välj bolag</option>')
  expect([two.includes('Bolag a'), two.includes('Bolag b'), two.includes('Bolag c')]).toEqual([true, true, false])
  expect(two).toContain('class="btnp" disabled=""')
  me.me = { email: 'e@example.test', id: 'p1', session: 's1', firms: [firm('a')] }
  const one = chosen()
  expect([one.includes('Bolag'), one.includes('Läs underlaget'), one.includes('class="btnp" disabled=""')]).toEqual([false, true, false])
})
