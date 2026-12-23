// bun test src/app/readings.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import type { Listed } from '../projects'
import { doneRun, refreshProjects, useReadings } from './readings'
import { useMe, type Firm } from './me'

const real = globalThis.fetch
afterEach(() => { globalThis.fetch = real; useReadings.setState({ list: [], delivered: {} }); useMe.setState({ me: null }) })

test('a person in two or more firms sees each project\'s firm by name, and a person in one firm sees none', async () => {
  const p = (id: string, firm: string): Listed => ({ id, firm, name: id, role: 'editor', removable: false, run_id: 'r1', addedAt: '2026-12-21T10:00:00', managed: true, client: '', place: '', deadline: '' })
  globalThis.fetch = (async () => Response.json([p('brf-lonnen', 'f1'), p('kv-asken', 'f2')])) as unknown as typeof fetch
  const of = (...firms: Firm[]) => useMe.setState({ me: { email: 'a@b.se', id: 'p1', session: 's1', firms } })
  const norrel: Firm = { id: 'f1', name: 'Norrel AB', role: 'member' }
  of(norrel, { id: 'f2', name: 'Söderel AB', role: 'member' })
  await refreshProjects()
  expect(useReadings.getState().bolag).toEqual({ 'brf-lonnen': 'Norrel AB', 'kv-asken': 'Söderel AB' })
  expect(useReadings.getState().names).toEqual({ 'brf-lonnen': 'brf-lonnen', 'kv-asken': 'kv-asken' })

  of(norrel)
  await refreshProjects()
  expect(useReadings.getState().bolag).toEqual({})
})

test('a private reading seen to end in this tab opens as done, even when the list that gives it as done does not answer', () => {
  const job = (state: string) => ({ id: 'bilia', run_id: 'r1', reading: { job: state, running: false, reason: null } }) as never
  useReadings.setState({ list: [job('running')], delivered: {} })
  expect(doneRun(useReadings.getState(), 'bilia')).toBeUndefined()
  useReadings.setState({ list: [job('completed')] })
  expect(doneRun(useReadings.getState(), 'bilia')).toBe('r1')
  useReadings.setState({ list: [], delivered: { bilia: { run_id: 'r2' } as never } })
  expect(doneRun(useReadings.getState(), 'bilia')).toBe('r2')
})

test('a stopped private reading that was continued is followed again, and an answer from before the stop does not revive it', async () => {
  const listed = (job: string, reason: string | null = null) => Response.json([{ id: 'bilia', run_id: 'r1', name: 'Bilia', firm: 'f1', role: 'owner',
    removable: false, reading: { job, reason, running: job === 'reading' } }])
  const shown = () => useReadings.getState().list[0]?.reading.job
  let late: (answer: Response) => void = () => {}
  const answers = [Promise.resolve(listed('reading')), new Promise<Response>(r => { late = r }),
    Promise.resolve(listed('stopped', 'reader_failed')), Promise.resolve(listed('queued'))]
  globalThis.fetch = (() => answers.shift()) as unknown as typeof fetch
  await refreshProjects()
  const before = refreshProjects()
  await refreshProjects()
  late(listed('queued'))
  await before
  expect(shown()).toBe('stopped')
  await refreshProjects()
  expect(shown()).toBe('queued')
})
