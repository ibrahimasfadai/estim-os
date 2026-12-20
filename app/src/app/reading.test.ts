// bun test src/app/reading.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { PHASE, actionReply, elapsed, fileRows, filesLine, phaseOf, readingNote, reconcileAction, view, type FileCheck, type RunEvent, type RunStatus } from './reading'

let t = 0
const ev = (step: string, event: RunEvent['event'], more: Partial<RunEvent> = {}): RunEvent => ({ at: `2026-12-12T16:13:${String(t++ % 60).padStart(2, '0')}+00:00`, step, event, ...more })
const steps = (...names: string[]) => names.flatMap((s) => [ev(s, 'start'), ev(s, 'end')])
const FILES: FileCheck[] = [
  { name: 'Beskrivning.pdf', bytes: 1339, kind: 'pdf', pages: 2 },
  { name: 'Plan garage.dwg', bytes: 23, kind: 'unread', pages: 0, reason: 'dwg' },
  { name: 'äldre/Beskrivning.pdf', bytes: 1339, kind: 'duplicate', pages: 0, duplicate_of: 'Beskrivning.pdf' },
]
const status = (events: RunEvent[], running = true, files: FileCheck[] | null = FILES): Omit<RunStatus, 'now'> => ({ run_id: '20261212-161317', running, files, events })
const LAST = ['review-a', 'review-b', 'antal', 'docs-1']
const upToFrame = [ev('run', 'start'), ...steps('guard', 'intake', 'list-1', 'list-2'), ev('frame', 'start')]
const RECORD = ['Kontrollerade filerna', 'Gick igenom 3 filer och läste in 2 sidor', 'Listade vad underlaget kräver i 2 delar']

test('a cancel needs a fresh status, including when its answer was lost or it was accepted before the process stopped', () => {
  const active = { ...status(upToFrame), now: ev('run', 'start').at, attempt: 'a' }
  const stopped = { ...active, running: false, events: [...active.events, ev('run', 'end', { outcome: 'cancelled' })] }
  const cancel = { act: 'cancel' as const, attempt: 'a', answer: 0 }
  expect(readingNote('', true, cancel)).toContain('om läsningen avbröts')
  expect(reconcileAction(cancel, stopped)).toBeUndefined()
  expect(reconcileAction(cancel, { ...active, attempt: 'b' })).toBeUndefined()
  const accepted = { ...cancel, answer: 202 }
  expect(reconcileAction(accepted, active)).toBe(accepted)
  expect(reconcileAction(accepted, stopped)).toBeUndefined()
  for (const answer of [0, 409, 503]) {
    const checked = reconcileAction({ ...cancel, answer }, active)
    expect(checked?.checked).toBe(true)
    expect(readingNote('', false, checked)).toContain('Försök att avbryta igen')
    expect(reconcileAction(checked!, stopped)).toBeUndefined()
  }
})

test('a failed retry belongs only to the same stopped attempt', () => {
  const stopped = { ...status([ev('run', 'end', { outcome: 'failed' })], false), now: ev('run', 'start').at, attempt: 'a' }
  const retry = { act: 'retry' as const, attempt: 'a', answer: 409 }
  const checked = reconcileAction(retry, stopped)
  expect(checked?.checked).toBe(true)
  expect(readingNote('', false, checked)).toContain('har inte startat igen')
  expect(reconcileAction(retry, { ...stopped, running: true })).toBeUndefined()
  expect(reconcileAction(retry, { ...stopped, attempt: 'next' })).toBeUndefined()
  expect(reconcileAction(retry, { ...stopped, attempt: undefined })).toBe(retry)
  for (const lost of [0, 502, 504]) {
    const pending = actionReply(retry, lost, 10_000)
    expect(reconcileAction(pending, stopped, 11_000)).toBe(pending)
    expect(reconcileAction(pending, stopped, 69_999)).toBe(pending)
    expect(reconcileAction(pending, { ...stopped, running: true }, 12_000)).toBeUndefined()
    expect(reconcileAction(pending, { ...stopped, attempt: 'b' }, 12_000)).toBeUndefined()
    expect(reconcileAction(pending, stopped, 70_000)?.checked).toBe(true)
  }
})

test('while the frame is asked, one line says so and the steps before it are a record in the past tense', () => {
  const v = view(status(upToFrame))
  expect(v.phase).toBe('reading')
  expect(v.title).toBe('Lägger upp kalkylens poster')
  expect(v.record).toEqual(RECORD)
  expect(v.side).toEqual([])
  expect(v.note).toBe('Du kan stänga fliken. Läsningen fortsätter, och projektet finns under Aktiva projekt.')
})

test('the steps that run side by side are said together, each in its own tense', () => {
  const events = [...upToFrame, ev('frame', 'end'), ...LAST.map((s) => ev(s, 'start')), ev('review-b', 'end'), ev('docs-1', 'end')]
  const v = view(status(events))
  expect(v.title).toBe('Granskar kalkylen och läser resten av underlaget, 4 delar samtidigt')
  expect(v.side).toEqual([
    { text: 'Letar efter saknade handlingar och motsägelser', state: 'active' },
    { text: 'Gick igenom checklistan och produkterna', state: 'done' },
    { text: 'Räknar antalen kalkylen vilar på', state: 'active' },
    { text: 'Sammanfattade sidorna', state: 'done' },
  ])
  const done = view(status([...events, ev('review-a', 'end'), ev('antal', 'end'), ev('check', 'start')]))
  expect(done.title).toBe('Kontrollerar varje källa mot underlaget')
  expect(done.record.slice(-2)).toEqual(['Lade upp kalkylens poster', 'Granskade kalkylen och läste resten av underlaget, 4 delar samtidigt'])
})

test('the sections of the calculation are said as sections, and one alone by its key', () => {
  const posts = ['posts-1', 'posts-63.B']
  const v = view(status([...upToFrame, ev('frame', 'end'), ...posts.map((s) => ev(s, 'start')), ev('posts-1', 'end')]))
  expect(v.title).toBe('Skriver posterna, 2 avsnitt samtidigt')
  expect(v.side).toEqual([{ text: 'Skrev posterna i avsnitt 1', state: 'done' }, { text: 'Skriver posterna i avsnitt 63.B', state: 'active' }])
  expect(view(status([...upToFrame, ev('frame', 'end'), ...steps('posts-7')])).record.pop()).toBe('Skrev posterna i avsnitt 7')
  const two = view(status([...upToFrame, ev('frame', 'end'), ev('docs-1', 'start'), ev('docs-2', 'start')]))
  expect(two.side.map((s) => s.text)).toEqual(['Sammanfattar sidorna, del 1', 'Sammanfattar sidorna, del 2'])
})

test('the parts of the list are one line that counts those done, also when they are many, and no merge follows', () => {
  const started = [ev('run', 'start'), ...steps('guard', 'intake'), ...['list-1', 'list-2', 'list-3'].map((s) => ev(s, 'start'))]
  expect(view(status(started)).title).toBe('Listar vad underlaget kräver')
  const one = view(status([...started, ev('list-2', 'end', { found: { krav: 40 } })]))
  expect(one.title).toBe('Listar vad underlaget kräver, 1 del klar')
  expect(one.side).toEqual([])
  const ended = [...started, ev('list-2', 'end', { found: { krav: 40 } }), ev('list-1', 'end', { found: { krav: 30 } }), ev('list-3', 'end', { found: { krav: 12 } })]
  const framing = view(status([...ended, ev('frame', 'start')]))
  expect(framing.title).toBe('Lägger upp kalkylens poster')
  expect(framing.record.pop()).toBe('Listade 82 krav i 3 delar')
  // the 142 parts of a tender of 402 pages, 32 under way: still one line, and no line per part
  const parts = Array.from({ length: 142 }, (_, i) => `list-${i + 1}`)
  const many = view(status([ev('run', 'start'), ...steps('guard', 'intake'), ...parts.slice(0, 110).flatMap((s) => [ev(s, 'start'), ev(s, 'end', { found: { krav: 5 } })]),
    ...parts.slice(110).map((s) => ev(s, 'start'))]))
  expect([many.title, many.side, many.record.length]).toEqual(['Listar vad underlaget kräver, 110 delar klara', [], 2])
  const all = view(status([ev('run', 'start'), ...steps('guard', 'intake'), ...parts.flatMap((s) => [ev(s, 'start'), ev(s, 'end', { found: { krav: 5 } })]), ev('frame', 'start')]))
  expect(all.record.pop()).toBe('Listade 710 krav i 142 delar')
  // a tender read in one part is said alone
  const alone = [ev('run', 'start'), ...steps('guard', 'intake'), ev('list-1', 'start'), ev('list-1', 'end', { found: { krav: 3 } }), ev('frame', 'start')]
  expect(view(status(alone)).record.pop()).toBe('Listade 3 krav i underlaget')
})

test('a step that waits says why by its reason, and the reading goes on by itself', () => {
  const held = view(status([...upToFrame, ev('frame', 'wait', { reason: 'held' })]))
  expect(held.title).toBe('Lägger upp kalkylens poster')
  expect(held.note).toBe('Väntar på sin tur. Läsningen fortsätter av sig själv.')
  const retry = view(status([...upToFrame, ev('frame', 'wait', { reason: 'retry' })]))
  expect(retry.note).toBe('Frågar igen om en stund. Läsningen fortsätter av sig själv.')
  expect(view(status([...upToFrame, ev('frame', 'wait', { reason: 'held' }), ev('frame', 'start')])).note).toBe(view(status(upToFrame)).note)
})

test('each way a reading ends has its own state, and only those that can go on offer to', () => {
  const end = (more: Partial<RunEvent>) => view(status([...upToFrame, ev('run', 'end', more)], false))
  expect(end({ outcome: 'done' }).phase).toBe('done')
  expect(end({ outcome: 'cancelled' })).toMatchObject({ phase: 'cancelled', title: 'Läsningen är avbruten' })
  expect(end({ outcome: 'stopped', reason: 'gateway' })).toMatchObject({ phase: 'paused', title: 'Läsningen är pausad', note: 'Den kan fortsätta senare. Det som redan är läst finns kvar.' })
  expect(end({ outcome: 'stopped', reason: 'held' }).phase).toBe('paused')
  // Google refused the AI gateway's account: paused, the files not the cause, the owner told, go on later
  expect(end({ outcome: 'stopped', reason: 'provider' })).toMatchObject({
    phase: 'down',
    title: 'Läsningen är pausad',
    note: 'Läsningen ligger nere just nu, och det beror inte på filerna. Allt som redan är läst finns kvar. De som driver Estim har fått veta det. Du kan fortsätta läsa senare.',
    record: RECORD,
  })
  expect(PHASE.down).toMatchObject({ short: 'Läsningen ligger nere', act: 'retry', actText: 'Fortsätt läsa' })
  // a reading stored before the reason existed, its refusal filed as request, still says it stopped
  expect(end({ outcome: 'stopped', reason: 'request' })).toMatchObject({ phase: 'failed', title: 'Läsningen stannade' })
  expect(end({ outcome: 'stopped', reason: 'constructor' }).phase).toBe('failed')
  expect(end({ outcome: 'stopped', reason: 'tries' })).toMatchObject({ phase: 'failed', title: 'Läsningen stannade' })
  expect(end({ outcome: 'failed' }).phase).toBe('failed')
  expect(end({ outcome: 'refused', reason: 'answer-key' })).toMatchObject({ phase: 'refused', title: 'Underlaget läses inte', note: 'En av filerna är ett av firmans egna anbud. Ladda upp underlaget igen utan den filen.' })
  expect(end({ outcome: 'refused', reason: 'settings' }).note).toBe('Läsningen kunde inte börja.')
  expect(view(status(upToFrame, false))).toMatchObject({ phase: 'gone', title: 'Läsningen avbröts oväntat' })
  // the step under way when it ended is no longer done or under way
  expect(end({ outcome: 'cancelled' }).record).toEqual(RECORD)
})

test('a reading stopped by an answer cut at the answer limit says why in the estimator\'s words, and can be tried again', () => {
  const end = (reason: string) => view(status([...upToFrame, ev('frame', 'fail', { reason }), ev('run', 'end', { outcome: 'stopped', reason })], false))
  expect(end('cut')).toMatchObject({
    phase: 'failed',
    title: 'Läsningen stannade',
    note: 'Ett steg i läsningen fick mer att skriva än det rymmer och blev inte klart. Det händer med mycket stora underlag. Det som redan är läst finns kvar, och du kan försöka igen.',
    record: RECORD,
  })
  expect(PHASE.failed).toMatchObject({ act: 'retry', actText: 'Försök igen' })
  // an answer that ended for another reason, and a reason that is a name on every object, still say only that it stopped
  expect(end('incomplete').note).toBe(PHASE.failed.note)
  expect(end('constructor').note).toBe(PHASE.failed.note)
})

test('steps read side by side move up into the record together, once the last of them is done', () => {
  const started = [...upToFrame, ev('frame', 'end'), ...LAST.map((s) => ev(s, 'start'))]
  const one = view(status([...started, ev('docs-1', 'end')]))
  expect(one.record).toEqual([...RECORD, 'Lade upp kalkylens poster'])
  expect(one.title).toBe('Granskar kalkylen och läser resten av underlaget, 4 delar samtidigt')
  const all = view(status([...started, ...LAST.map((s) => ev(s, 'end'))]))
  expect(all.record).toEqual([...RECORD, 'Lade upp kalkylens poster', 'Granskade kalkylen och läste resten av underlaget, 4 delar samtidigt'])
})

test('a reading stopped before the form moved into the page summaries still says its form step among the steps side by side', () => {
  const old = ['review-a', 'review-b', 'form', 'docs-1', 'antal']
  const events = [...upToFrame, ev('frame', 'end'), ...old.map((s) => ev(s, 'start')), ...old.map((s) => ev(s, 'end')), ev('run', 'end', { outcome: 'stopped', reason: 'gateway' })]
  const v = view(status(events, false))
  expect(v.record).toEqual([...RECORD, 'Lade upp kalkylens poster', 'Granskade kalkylen och läste resten av underlaget, 5 delar samtidigt'])
})

test('a retry that has begun is being read, even before its first event, and asks again what had no answer', () => {
  const cancelled = [...upToFrame, ev('run', 'end', { outcome: 'cancelled' })]
  expect(phaseOf({ running: true, end: cancelled[cancelled.length - 1] })).toBe('reading')
  // the frame the cancel stopped is not what is read while the retry goes over the steps before it
  expect(view(status([...cancelled, ev('run', 'start'), ev('guard', 'start')])).title).toBe('Kontrollerar filerna')
  const v = view(status([...cancelled, ev('run', 'start'), ...steps('guard'), ev('frame', 'start')]))
  expect(v).toMatchObject({ phase: 'reading', title: 'Lägger upp kalkylens poster' })
  expect(v.record).toEqual(RECORD)
})

test('a step the app does not know is read, not named', () => {
  expect(view(status([ev('run', 'start'), ev('summera', 'start')])).title).toBe('Läser underlaget')
})

// The tests above use events with no found and no section, as a run read before the pipeline wrote them.
test('each step that is done says what its end found, and a section is named by its name', () => {
  const ended = (step: string, found: RunEvent['found'], more: Partial<RunEvent> = {}) => [ev(step, 'start', more), ev(step, 'end', { ...more, found })]
  const sections = [ev('run', 'start'), ...steps('guard', 'intake'), ...ended('list-1', { krav: 112 }), ...ended('list-2', { krav: 9 }),
    ...ended('frame', { sections: 2, outline: 34 }), ev('posts-1', 'start', { section: 'Belysning' }), ev('posts-2', 'start', { section: 'Kraft' }),
    ev('posts-1', 'end', { section: 'Belysning', found: { posts: 14 } })]
  const v = view(status(sections))
  expect(v.record).toEqual(['Kontrollerade filerna', 'Gick igenom 3 filer och läste in 2 sidor', 'Listade 121 krav i 2 delar',
    'Lade upp 2 avsnitt med 34 poster'])
  expect(v.title).toBe('Skriver posterna, 2 avsnitt samtidigt')
  expect(v.side).toEqual([{ text: 'Skrev 14 poster i avsnittet Belysning', state: 'done' }, { text: 'Skriver posterna i avsnittet Kraft', state: 'active' }])
  const posts = [...sections, ev('posts-2', 'end', { section: 'Kraft', found: { posts: 1 } })]
  expect(view(status(posts)).record.pop()).toBe('Skrev 15 poster i 2 avsnitt samtidigt')

  const last = [...posts, ...LAST.map((s) => ev(s, 'start')), ev('review-a', 'end', { found: { flags: 12 } }), ev('review-b', 'end', { found: { checklist: 18, products: 25 } }),
    ev('docs-1', 'end', { found: { docs: 8, form: 31 } })]
  expect(view(status(last)).side.map((s) => s.text)).toEqual(['Skrev 12 noteringar om saknade handlingar och motsägelser',
    'Gick igenom 18 punkter i checklistan och 25 produkter', 'Räknar antalen kalkylen vilar på', 'Sammanfattade sidorna i 8 handlingar och läste 31 fält i anbudsformuläret'])
  // one step alone is said by itself: pages with no form, the counts, a section the frame gave no name, a frame that told no outline
  const alone = (...events: RunEvent[]) => view(status([...upToFrame, ev('frame', 'end'), ...events])).record.pop()
  expect(alone(...ended('docs-1', { docs: 3, form: 0 }))).toBe('Sammanfattade sidorna i 3 handlingar')
  expect(alone(...ended('docs-1', { docs: 1, form: 1 }))).toBe('Sammanfattade sidorna i 1 handling och läste 1 fält i anbudsformuläret')
  expect(alone(...ended('antal', { tallies: 22 }))).toBe('Räknade antalen för 22 saker kalkylen vilar på')
  expect(alone(...ended('posts-63.B', { posts: 1 }))).toBe('Skrev 1 post i avsnitt 63.B')
  // a section that came back empty says so, and notes the reading did not find say what the step did
  expect(alone(...ended('posts-2', { posts: 0 }, { section: 'Kraft' }))).toBe('Skrev 0 poster i avsnittet Kraft')
  expect(alone(...ended('review-b', { checklist: 18, products: 0 }))).toBe('Gick igenom 18 punkter i checklistan och 0 produkter')
  expect(alone(...ended('review-a', { flags: 0 }))).toBe('Letade efter saknade handlingar och motsägelser')
  expect(view(status([...upToFrame, ev('frame', 'end', { found: { sections: 3 } })])).record.pop()).toBe('Lade upp kalkylens poster')
  // a section whose end told no count, beside one that did, leaves the group without a sum
  expect(view(status([...sections, ev('posts-2', 'end', { section: 'Kraft' })])).record.pop()).toBe('Skrev posterna, 2 avsnitt samtidigt')
})

test('what happens now carries when it began, and a clock of it never goes back or counts down', () => {
  const at = (hms: string) => `2026-12-12T${hms}+00:00`
  const reading = [ev('run', 'start', { at: at('16:00:00') }), ...steps('guard', 'intake', 'list-1'), ev('frame', 'start', { at: at('16:01:00') })]
  expect(view(status(reading)).since).toBe(at('16:01:00'))
  // sections started in turns: the first one done, the clock still counts from it
  const posts = [...reading, ev('frame', 'end'), ev('posts-1', 'start', { at: at('16:09:00') }),
    ev('posts-2', 'start', { at: at('16:09:30') }), ev('posts-1', 'end', { at: at('16:10:00') })]
  expect(view(status(posts)).since).toBe(at('16:09:00'))
  // continued after a cancel: a section done before counts no more, the one asked again counts from its new start
  const again = [...posts, ev('run', 'end', { outcome: 'cancelled' }), ev('run', 'start', { at: at('17:00:00') }), ev('posts-2', 'start', { at: at('17:00:05') })]
  expect(view(status(again)).since).toBe(at('17:00:05'))
  expect(view(status([...posts, ev('run', 'end', { outcome: 'cancelled' })], false)).since).toBeNull()
  expect([0, 42_400, 421_000, 3_723_000, -5_000, NaN].map(elapsed)).toEqual(['0:00', '0:42', '7:01', '1:02:03', '0:00', '0:00'])
})

test('the file check names each file, a copy by the file it repeats, and a file not read by why, first', () => {
  const more: FileCheck[] = [...FILES, { name: 'Gammal.xls', bytes: 9, kind: 'unread', pages: 0, reason: 'xls' },
    { name: 'Trasig.pdf', bytes: 9, kind: 'unread', pages: 0, reason: 'broken' }, { name: 'R.zip', bytes: 9, kind: 'unread', pages: 0, reason: 'zip' },
    { name: 'Tom.zip', bytes: 9, kind: 'unread', pages: 0, reason: 'zip-empty' }, { name: 'Stor.zip', bytes: 9, kind: 'unread', pages: 0, reason: 'zip-large' },
    { name: 'Modell.ifc', bytes: 9, kind: 'unread', pages: 0, reason: 'type' },
    { name: 'Foto.jpg', bytes: 9, kind: 'image', pages: 1 }, { name: 'Lista.xlsx', bytes: 9, kind: 'xlsx', pages: 1 }, { name: 'Äldre', bytes: 9, kind: 'unread', pages: 0 }]
  expect(fileRows(more).map((r) => [r.name, r.text])).toEqual([
    ['Plan garage.dwg', 'Ritningen är i DWG, som inte läses. Be beställaren om den som PDF.'],
    ['Gammal.xls', 'Excel i det gamla formatet läses inte. Sparad som .xlsx läses den.'],
    ['Trasig.pdf', 'Filen går inte att öppna. Be beställaren om den igen.'],
    ['R.zip', 'Zip-filen går inte att packa upp. Be beställaren om den igen.'],
    ['Tom.zip', 'Zip-filen innehåller inga filer. Be beställaren om den igen.'],
    ['Stor.zip', 'Zip-filen blir för stor när den packas upp. Packa upp den och ladda upp de filer som behövs.'],
    ['Modell.ifc', 'Den här filtypen läses inte. Behövs filen, be beställaren om den som PDF.'],
    ['Äldre', 'Filen läses inte'],
    ['äldre/Beskrivning.pdf', 'Samma fil som Beskrivning.pdf'],
    ['Beskrivning.pdf', 'PDF · 2 sidor'],
    ['Foto.jpg', 'Bild'],
    ['Lista.xlsx', 'Excel · 1 sida'],
  ])
  expect(filesLine(FILES)).toBe('3 filer, 2 sidor · 1 läses inte · 1 dubblett')
})

test('a file whose drawing pages were read from the picture says how many and what to ask the client for, after a file not read', () => {
  const rows = fileRows([{ name: 'A.pdf', bytes: 9, kind: 'pdf', pages: 2 }, { name: 'Plan.pdf', bytes: 9, kind: 'pdf', pages: 4, ocr_drawings: 3 },
    { name: 'Skiss.png', bytes: 9, kind: 'image', pages: 1, ocr_drawings: 1 }, { name: 'Plan.dwg', bytes: 9, kind: 'unread', pages: 0, reason: 'dwg' }])
  expect(rows.map((r) => [r.name, r.text])).toEqual([
    ['Plan.dwg', 'Ritningen är i DWG, som inte läses. Be beställaren om den som PDF.'],
    ['Plan.pdf', 'PDF · 4 sidor. 3 ritningssidor har texten som bild. Be beställaren om dem som PDF med text.'],
    ['Skiss.png', 'Bild. 1 ritningssida har texten som bild. Be beställaren om den som PDF med text.'],
    ['A.pdf', 'PDF · 2 sidor'],
  ])
})

test('a file read from the picture says on how many pages no text was found, and one with none on any page comes after a file not read', () => {
  const rows = fileRows([{ name: 'A.pdf', bytes: 9, kind: 'pdf', pages: 2 }, { name: 'Inskannad.pdf', bytes: 9, kind: 'pdf', pages: 4, ocr_empty: 2 },
    { name: 'Baksida.pdf', bytes: 9, kind: 'pdf', pages: 1, ocr_empty: 1 }, { name: 'Tom.png', bytes: 9, kind: 'image', pages: 1, ocr_empty: 1 },
    { name: 'Plan.pdf', bytes: 9, kind: 'pdf', pages: 2, ocr_drawings: 1, ocr_empty: 1 }, { name: 'Plan.dwg', bytes: 9, kind: 'unread', pages: 0, reason: 'dwg' }])
  expect(rows.map((r) => [r.name, r.text])).toEqual([
    ['Plan.dwg', 'Ritningen är i DWG, som inte läses. Be beställaren om den som PDF.'],
    ['Baksida.pdf', 'PDF · 1 sida. Ingen text hittades på 1 sida'],
    ['Tom.png', 'Bild. Ingen text hittades på bilden'],
    ['Plan.pdf', 'PDF · 2 sidor. Ingen text hittades på 1 sida. 1 ritningssida har texten som bild. Be beställaren om den som PDF med text.'],
    ['A.pdf', 'PDF · 2 sidor'],
    ['Inskannad.pdf', 'PDF · 4 sidor. Ingen text hittades på 2 sidor'],
  ])
})

test('a file in a folder keeps its own name apart from its folder, so two in the same folder read apart', () => {
  const rows = fileRows([{ name: '07 Övriga Handlingar/7 Relation/A-40.1-012.dwg', bytes: 9, kind: 'unread', pages: 0, reason: 'dwg' },
    { name: '07 Övriga Handlingar/7 Relation/V57_p12.dwg', bytes: 9, kind: 'unread', pages: 0, reason: 'dwg' }, { name: 'Beskrivning.pdf', bytes: 9, kind: 'pdf', pages: 1 }])
  expect(rows.map((r) => [r.folder, r.file])).toEqual([['07 Övriga Handlingar/7 Relation', 'A-40.1-012.dwg'], ['07 Övriga Handlingar/7 Relation', 'V57_p12.dwg'], ['', 'Beskrivning.pdf']])
})

test('the integrated review can finish beside the sections and has a separate conflict check', () => {
  const compared = [ev('run', 'start'), ...steps('list-1'), ev('advice', 'start'), ev('embed-0001', 'wait'),
    ev('decision-price-001', 'wait'), ev('advice', 'end'), ev('frame', 'start')]
  expect(view(status(compared)).title).toBe('Lägger upp kalkylens poster')
  expect(view(status(compared)).record.pop()).toBe('Jämförde kraven och vad som behöver prissättas')
  const reviewing = [...compared, ev('frame', 'end'), ev('review', 'start')]
  expect(view(status(reviewing)).title).toBe('Granskar avtalet och checklistan')
  const section = [...reviewing, ev('posts-1', 'start'), ev('review', 'end')]
  expect(view(status(section)).title).toBe('Skriver posterna i avsnitt 1')
  expect(view(status([...section, ev('posts-1', 'end'), ev('reconcile', 'start')])).title).toBe('Kontrollerar skillnader mellan avsnitten')
})
