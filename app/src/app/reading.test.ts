// bun test src/app/reading.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { phaseOf, unreadLine, type UnreadReason } from './reading'

test('a job held for its bill is paused, and every other stop of a job but a cancel has failed (D37 b)', () => {
  const stop = (reason: string) => phaseOf({ running: false, job: 'stopped', reason })
  expect(['reconciliation', 'cancelled', 'reader_failed', 'attempts_exhausted'].map(stop)).toEqual(['paused', 'cancelled', 'failed', 'failed'])
})

test('a file not read says its kind and why, and a reason nobody knows says only that it is not read', () => {
  const line = (name: string, reason?: string) => unreadLine({ name, reason: reason as UnreadReason | undefined })
  expect([line('Plan garage.dwg', 'dwg'), line('Gammal.xls', 'xls'), line('Trasig.pdf', 'broken'), line('R.zip', 'zip'), line('Tom.zip', 'zip-empty'),
    line('Stor.zip', 'zip-large'), line('Modell.ifc', 'type'), line('Äldre')]).toEqual([
    'Ritning · DWG läses inte', 'Excel · gammalt format, läses inte', 'PDF · går inte att öppna', 'ZIP · går inte att packa upp', 'ZIP · innehåller inga filer',
    'ZIP · blir för stor uppackad', 'Fil · filtypen läses inte', 'Fil · läses inte'])
})
