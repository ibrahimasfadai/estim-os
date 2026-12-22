// A reading as the API tells it (GET /api/projects/<slug>/runs/<run_id>, see api/README.md and the run folder in
// pipeline/README.md) and what the wait screen says of it, in the estimator's words. Every sentence here comes from a
// step's id, a typed `reason`, the counts in `found` and the names in `section`; the API sends no event's English `why`.
import { fmtNum, plural } from '../lib/format'

/** The lists of a model step's answer whose length the wait screen says, by the answer's key. */
type Listed = 'krav' | 'sections' | 'outline' | 'posts' | 'flags' | 'checklist' | 'products' | 'form' | 'docs' | 'tallies'
type Found = Partial<Record<Listed, number>>
/** One line of the run's events.jsonl. An event written before `found` and `section` existed has neither. */
export interface RunEvent {
  at: string
  step: string
  event: 'start' | 'end' | 'wait' | 'fail'
  reason?: string
  outcome?: 'done' | 'stopped' | 'refused' | 'failed' | 'cancelled'
  /** On a model step's end: the length of each list in its answer. */
  found?: Found
  /** On the start and end of posts-<k>: the section's name. */
  section?: string
}
/** Why the pipeline did not read a file (pipeline/README.md, Reasons). */
export type UnreadReason = 'dwg' | 'type' | 'xls' | 'zip' | 'zip-empty' | 'zip-large' | 'broken'
/** One file of the run's file check, files.json. */
export interface FileCheck {
  name: string
  bytes: number
  kind: 'pdf' | 'docx' | 'xlsx' | 'csv' | 'image' | 'duplicate' | 'unread'
  pages: number
  duplicate_of?: string
  reason?: UnreadReason
  /** The drawing pages intake read from the picture with no label in their text layer: code finds none to count. */
  ocr_drawings?: number
  /** The pages intake read from the picture and found no text on, such as the blank back of a scanned sheet. */
  ocr_empty?: number
}
/** `now` is the server's time as it answered, the clock every event's `at` is on. */
export interface RunStatus { run_id: string; running: boolean; files: FileCheck[] | null; events: RunEvent[]; now: string }
/** How a reading stands: whether a process reads it now, and the run event its last invocation ended with. */
export type JobState = 'pending_verification' | 'queued' | 'reading' | 'completed' | 'stopped'
export interface RunState { running: boolean; end: RunEvent | null; job?: JobState; reason?: string | null }

export type Phase = 'uploading' | 'upload-failed' | 'unstarted' | 'verification-queue' | 'verifying' | 'queued' | 'reading' | 'done' | 'cancelled' | 'paused' | 'down' | 'failed' | 'gone' | 'refused'
export type Action = 'cancel' | 'retry' | 'upload'

/** A missing POST reply does not tell us whether the server acted. Check the same attempt before offering
 * the button again. A 202 can arrive before cancellation appears in the log. Never repeat the POST on a timer. */
export interface ReadingAction {
  act: 'cancel' | 'retry'
  attempt: string
  answer?: number
  checkUntil?: number
  checked?: boolean
}

/** A proxy can lose the response before the new reader takes the lock. The old stopped status can
 * still be current during startup (up to BEGIN seconds in api/reading.py). */
export function actionReply(action: ReadingAction, answer: number, now: number): ReadingAction {
  const uncertain = action.act === 'retry' && [0, 502, 504].includes(answer)
  return { ...action, answer, checkUntil: uncertain ? now + 60_000 : undefined }
}

export function reconcileAction(action: ReadingAction, status: RunStatus & { attempt?: string }, now = Date.now()): ReadingAction | undefined {
  if (action.answer === undefined) return action
  if (PHASE[phaseOf(runState(status))].act !== action.act || (status.attempt && status.attempt !== action.attempt)) return
  if (action.answer === 202 || action.checked || !status.attempt || (action.checkUntil && now < action.checkUntil)) return action
  return { ...action, checked: true }
}

export function readingNote(note: string, offline: boolean, action?: ReadingAction): string {
  if (offline) {
    const unknown = !action || action.checked ? '' : action.act === 'cancel'
      ? ' Vi vet ännu inte om läsningen avbröts.' : ' Vi vet ännu inte om läsningen startade igen.'
    return `Det går inte att nå Estim.${unknown} Vi försöker igen automatiskt.`
  }
  if (!action) return note
  if (!action.checked) return action.act === 'cancel' ? 'Kontrollerar om läsningen har avbrutits.' : 'Kontrollerar om läsningen har startat igen.'
  if (action.act === 'cancel') return 'Läsningen pågår fortfarande. Försök att avbryta igen.'
  return action.answer === 503 ? PHASE.failed.note : 'Läsningen har inte startat igen. Du kan försöka igen.'
}

export function runState(s: Pick<RunStatus, 'running' | 'events'>): RunState {
  const told = s.events.filter((e) => e.step === 'run')
  const last = told[told.length - 1]
  return { running: s.running, end: last?.event === 'end' ? last : null }
}

/** A run that stopped for one of these reasons can go on later, and nothing the estimator does is the cause: the AI
 * gateway held or refused it (paused), or Google refused the AI gateway's account (down). Any other stop failed. */
const STOPPED: Record<string, Phase> = { gateway: 'paused', held: 'paused', provider: 'down' }

/** An upload this tab sends: on its way while `failed` is null, else refused with the API's status (0 when nothing
 * answered). 503 is a reading that could not start: the files came, the API kept nothing, and the name is free. */
export const uploadPhase = (failed: number | null): Phase => (failed === null ? 'uploading' : failed === 503 ? 'unstarted' : 'upload-failed')

/** While a process reads the run it is being read, also in the moment its last event is written. */
export function phaseOf({ running, end, job, reason: jobReason }: RunState): Phase {
  if (job === 'pending_verification') return running ? 'verifying' : 'verification-queue'
  // a job held for its bill goes on by itself once it is settled (D37 b)
  if (job === 'stopped') return jobReason === 'cancelled' ? 'cancelled' : jobReason === 'reconciliation' ? 'paused' : 'failed'
  if (job) return job === 'completed' ? 'done' : job
  if (running) return 'reading'
  if (!end) return 'gone'
  if (end.outcome === 'done' || end.outcome === 'cancelled' || end.outcome === 'refused') return end.outcome
  const reason = end.reason ?? ''
  return end.outcome === 'stopped' && Object.hasOwn(STOPPED, reason) ? STOPPED[reason] : 'failed'
}

export const pending = (phase: Phase | null) => phase === 'verification-queue' || phase === 'verifying' || phase === 'queued' || phase === 'reading'

const active = { note: 'Du kan stänga fliken och följa läsningen under Förfrågningar.', act: 'cancel', actText: 'Avbryt läsningen' } as const

/** What each phase is called and offers. `title` of a reading is the step that runs; see view(). */
export const PHASE: Record<Phase, { title: string; note: string; short: string; act: Action | null; actText: string }> = {
  uploading: { title: 'Laddar upp filerna', note: 'Låt fliken vara öppen tills filerna är uppladdade.', short: 'Laddas upp', act: null, actText: '' },
  'upload-failed': { title: 'Filerna kom inte fram', note: 'Inget är sparat. Försök igen.', short: 'Kom inte fram', act: 'upload', actText: 'Försök igen' },
  unstarted: { title: 'Läsningen kunde inte starta', note: 'Det beror inte på filerna, och inget är sparat. Försök igen om en stund.', short: 'Startade inte', act: 'upload', actText: 'Försök igen' },
  'verification-queue': { ...active, title: 'Filkontrollen står i kö', short: 'Filkontroll i kö' },
  verifying: { ...active, title: 'Kontrollerar filerna', short: 'Kontrolleras' },
  queued: { ...active, title: 'Läsningen står i kö', short: 'Läsning i kö' },
  reading: { ...active, title: 'Läser underlaget', note: 'Du kan stänga fliken. Läsningen fortsätter, och projektet finns under Förfrågningar.', short: 'Läses' },
  done: { title: 'Underlaget är läst', note: 'Öppnar resultatet.', short: 'Läst', act: null, actText: '' },
  cancelled: { title: 'Läsningen är avbruten', note: 'Det som redan är läst finns kvar. Du kan fortsätta där den slutade.', short: 'Avbruten', act: 'retry', actText: 'Fortsätt läsa' },
  paused: { title: 'Läsningen är pausad', note: 'Den kan fortsätta senare. Det som redan är läst finns kvar.', short: 'Pausad', act: 'retry', actText: 'Fortsätt läsa' },
  down: {
    title: 'Läsningen är pausad',
    note: 'Läsningen ligger nere just nu, och det beror inte på filerna. Allt som redan är läst finns kvar. De som driver Estim har fått veta det. Du kan fortsätta läsa senare.',
    short: 'Läsningen ligger nere',
    act: 'retry',
    actText: 'Fortsätt läsa',
  },
  failed: { title: 'Läsningen stannade', note: 'Något gick fel. Det som redan är läst finns kvar, och du kan försöka igen.', short: 'Stannade', act: 'retry', actText: 'Försök igen' },
  gone: { title: 'Läsningen avbröts oväntat', note: 'Det som redan är läst finns kvar. Du kan fortsätta där den slutade.', short: 'Avbröts', act: 'retry', actText: 'Fortsätt läsa' },
  refused: { title: 'Underlaget läses inte', note: 'Läsningen kunde inte börja.', short: 'Läses inte', act: null, actText: '' },
}
const REFUSED: Record<string, string> = {
  'answer-key': 'En av filerna är ett av firmans egna anbud. Ladda upp underlaget igen utan den filen.',
}
const FAILED: Record<string, string> = {
  cut: 'Ett steg i läsningen fick mer att skriva än det rymmer och blev inte klart. Det händer med mycket stora underlag. Det som redan är läst finns kvar, och du kan försöka igen.',
}
/** The note of an ended reading, by the reason its end gives where the phase has more than one. */
export const endNote = (phase: Phase, end: RunEvent | null) => {
  const reason = end?.reason ?? ''
  return (phase === 'refused' && REFUSED[reason]) || (phase === 'failed' && Object.hasOwn(FAILED, reason) && FAILED[reason]) || PHASE[phase].note
}

const WAIT: Record<string, string> = {
  held: 'Väntar på sin tur. Läsningen fortsätter av sig själv.',
  retry: 'Frågar igen om en stund. Läsningen fortsätter av sig själv.',
  'no-answer': 'Frågar igen om en stund. Läsningen fortsätter av sig själv.',
}
const WAIT_ELSE = 'Väntar en stund. Läsningen fortsätter av sig själv.'

/* ---------------------------------------------------------------- steps */

type Group = 'list' | 'posts' | 'last'
type StepState = 'active' | 'waiting' | 'done' | 'failed' | 'stopped'
/** since is the time of the step's start in this invocation; found and section are what its events told, empty in an
 * old run. */
interface Step { id: string; kind: string; part: string; state: StepState; reason?: string; since?: string; found: Found; section?: string }
interface Kind { now: (x: Step, parts: number) => string; done: (x: Step, parts: number) => string; group?: Group }
/** A step that says the same while it runs. Done, it says what its end found, or `done` where its end told nothing, as in
 * a run read before the end told it, or where nothing found says no more than `done`. */
const same = (now: string, done: string, found?: (f: Found) => string | false): Kind => ({ now: () => now, done: (x) => found?.(x.found) || done })
/** A section by the name the frame gave it, or by its key where the events do not name it. */
const section = (x: Step) => (x.section ? `avsnittet ${x.section}` : `avsnitt ${x.part}`)
const piece = (x: Step, parts: number) => (parts > 1 ? `, del ${x.part}` : '')
/** Each step the pipeline writes events for (pipeline/README.md, Run folder). list-<n>, posts-<k> and docs-<n> carry a
 * part. */
const KIND: Record<string, Kind> = {
  guard: same('Kontrollerar filerna', 'Kontrollerade filerna'),
  intake: same('Läser in filerna', 'Läste in filerna'),
  list: {
    now: (x, parts) => `Listar vad underlaget kräver${piece(x, parts)}`,
    done: (x, parts) => (x.found.krav !== undefined ? `Listade ${fmtNum(x.found.krav)} krav i underlaget` : 'Listade vad underlaget kräver') + piece(x, parts),
    group: 'list',
  },
  advice: same('Jämför kraven och vad som behöver prissättas', 'Jämförde kraven och vad som behöver prissättas'),
  review: same('Granskar avtalet och checklistan', 'Granskade avtalet och checklistan'),
  reconcile: same('Kontrollerar skillnader mellan avsnitten', 'Kontrollerade skillnader mellan avsnitten'),
  frame: same('Lägger upp kalkylens poster', 'Lade upp kalkylens poster', ({ sections, outline }) => sections !== undefined && outline !== undefined && `Lade upp ${plural(sections, 'avsnitt', 'avsnitt')} med ${plural(outline, 'post', 'poster')}`),
  posts: {
    now: (x) => `Skriver posterna i ${section(x)}`,
    done: (x) => (x.found.posts !== undefined ? `Skrev ${plural(x.found.posts, 'post', 'poster')} i ${section(x)}` : `Skrev posterna i ${section(x)}`),
    group: 'posts',
  },
  'review-a': {
    ...same('Letar efter saknade handlingar och motsägelser', 'Letade efter saknade handlingar och motsägelser', ({ flags }) => !!flags && `Skrev ${plural(flags, 'notering', 'noteringar')} om saknade handlingar och motsägelser`),
    group: 'last',
  },
  'review-b': {
    ...same('Går igenom checklistan och produkterna', 'Gick igenom checklistan och produkterna', ({ checklist, products }) => checklist !== undefined && products !== undefined && `Gick igenom ${plural(checklist, 'punkt', 'punkter')} i checklistan och ${plural(products, 'produkt', 'produkter')}`),
    group: 'last',
  },
  // form-<n> reads a complete form. Older readings used one form step for the whole tender.
  form: { ...same('Läser anbudsformuläret', 'Läste anbudsformuläret', ({ form }) => (form === 0 ? 'Hittade inget anbudsformulär' : !!form && `Läste ${plural(form, 'fält', 'fält')} i anbudsformuläret`)), group: 'last' },
  docs: {
    now: (x, parts) => `Sammanfattar sidorna${piece(x, parts)}`,
    done: (x, parts) => (x.found.docs !== undefined ? `Sammanfattade sidorna i ${plural(x.found.docs, 'handling', 'handlingar')}` : 'Sammanfattade sidorna') + (x.found.form ? ` och läste ${plural(x.found.form, 'fält', 'fält')} i anbudsformuläret` : '') + piece(x, parts),
    group: 'last',
  },
  antal: { ...same('Räknar antalen kalkylen vilar på', 'Räknade antalen kalkylen vilar på', ({ tallies }) => tallies !== undefined && `Räknade ${tallies === 1 ? 'antalet' : 'antalen'} för ${plural(tallies, 'sak', 'saker')} kalkylen vilar på`), group: 'last' },
  check: same('Kontrollerar varje källa mot underlaget', 'Kontrollerade varje källa mot underlaget'),
}
const UNKNOWN_KIND = same('Läser underlaget', 'Läste en del av underlaget')
/** The sum of one count over the steps of a group, once each step's end told it. */
const all = (steps: Step[], key: Listed) => (steps.every((x) => x.found[key] !== undefined) ? steps.reduce((a, x) => a + (x.found[key] ?? 0), 0) : undefined)
/** Steps that run side by side, said together when more than one of them is in the reading. */
const GROUP: Record<Group, { now: (steps: Step[]) => string; done: (steps: Step[]) => string }> = {
  // a part is a few pages, so a tender of 402 pages is 142 parts, read some at a time: one line counts those done
  list: {
    now: (xs) => {
      const done = xs.filter((x) => x.state === 'done').length
      return done ? `Listar vad underlaget kräver, ${plural(done, 'del', 'delar')} ${done === 1 ? 'klar' : 'klara'}` : 'Listar vad underlaget kräver'
    },
    done: (xs) => {
      const n = all(xs, 'krav')
      return n === undefined ? `Listade vad underlaget kräver i ${fmtNum(xs.length)} delar` : `Listade ${fmtNum(n)} krav i ${fmtNum(xs.length)} delar`
    },
  },
  posts: {
    now: (xs) => `Skriver posterna, ${xs.length} avsnitt samtidigt`,
    done: (xs) => {
      const n = all(xs, 'posts')
      return n === undefined ? `Skrev posterna, ${xs.length} avsnitt samtidigt` : `Skrev ${plural(n, 'post', 'poster')} i ${xs.length} avsnitt samtidigt`
    },
  },
  last: {
    now: (xs) => `Granskar kalkylen och läser resten av underlaget, ${xs.length} delar samtidigt`,
    done: (xs) => `Granskade kalkylen och läste resten av underlaget, ${xs.length} delar samtidigt`,
  },
}

/** A step id as its kind and part: posts-63.B is posts and 63.B; review-a is itself. */
function parse(id: string): { kind: string; part: string } {
  if (Object.hasOwn(KIND, id)) return { kind: id, part: '' }
  const i = id.indexOf('-')
  return i > 0 && Object.hasOwn(KIND, id.slice(0, i)) ? { kind: id.slice(0, i), part: id.slice(i + 1) } : { kind: id, part: '' }
}

/** A step, or the steps of a group, in the order the reading first reached them. */
interface Entry { group: Group | null; steps: Step[] }

/** Each step's last state over every invocation. A step that was running when an invocation began or ended stopped, and
 * a start before the invocation began is no start of what happens now. */
function entries(events: RunEvent[]): Entry[] {
  const steps = new Map<string, Step>()
  const out: Entry[] = []
  const groups = new Map<Group, Entry>()
  const halt = () => {
    for (const s of steps.values()) {
      if (s.state === 'active' || s.state === 'waiting') s.state = 'stopped'
      s.since = undefined
    }
  }
  for (const e of events) {
    if (e.step === 'run') { halt(); continue }
    // Keep individual wait events traceable in the run. Show all the advice requests as a single step.
    const id = e.step.startsWith('embed-') || e.step.startsWith('decision-') ? 'advice' : e.step
    let s = steps.get(id)
    if (!s) {
      s = { id, ...parse(id), state: 'active', found: {} }
      steps.set(id, s)
      const group = (KIND[s.kind] ?? UNKNOWN_KIND).group ?? null
      const entry = group ? groups.get(group) : undefined
      if (entry) entry.steps.push(s)
      else { const made: Entry = { group, steps: [s] }; out.push(made); if (group) groups.set(group, made) }
    }
    s.state = e.event === 'start' ? 'active' : e.event === 'wait' ? 'waiting' : e.event === 'end' ? 'done' : 'failed'
    s.reason = e.event === 'wait' ? e.reason : undefined
    if (e.event === 'start') s.since = e.at
    if (e.found) s.found = e.found
    if (e.section) s.section = e.section
  }
  return out
}

export interface SideStep { text: string; state: 'done' | 'active' | 'waiting' | 'stopped' }
export interface View {
  phase: Phase
  /** What happens now, or how the reading ended. */
  title: string
  note: string
  /** The steps that run side by side now, each in its own tense. Empty while one step runs, and for the list's parts. */
  side: SideStep[]
  /** The steps that are done, oldest first, in the past tense. */
  record: string[]
  /** When what happens now began, on the server's clock: the earliest start of its steps since the reading last began.
   * Null when nothing is under way. */
  since: string | null
}

export function view(s: Omit<RunStatus, 'now'>): View {
  const state = runState(s)
  const phase = phaseOf(state)
  const all = entries(s.events)
  const parts = (kind: string) => all.flatMap((e) => e.steps).filter((x) => x.kind === kind).length
  const say = (x: Step, tense: 'now' | 'done') => {
    const k = KIND[x.kind] ?? UNKNOWN_KIND
    if (x.kind === 'intake' && tense === 'done' && s.files) return intakeDone(s.files)
    return k[tense](x, parts(x.kind))
  }
  const said = (e: Entry, tense: 'now' | 'done') => (e.group && e.steps.length > 1 ? GROUP[e.group][tense](e.steps) : say(e.steps[0], tense))
  const running = (x: Step) => x.state === 'active' || x.state === 'waiting'
  const record = all.filter((e) => e.steps.every((x) => x.state === 'done')).map((e) => said(e, 'done'))
  const now = phase === 'reading' ? all.filter((e) => e.steps.some(running)).pop() : undefined
  const waiting = now?.steps.find((x) => x.state === 'waiting')
  // the earliest start of what happens now, also of its steps that are done, so the clock never goes back
  const starts = (now?.steps ?? []).flatMap((x) => (x.since ? [x.since] : [])).sort()
  return {
    phase,
    title: phase === 'reading' ? (now ? said(now, 'now') : PHASE.reading.title) : PHASE[phase].title,
    note: waiting ? WAIT[waiting.reason ?? ''] ?? WAIT_ELSE : endNote(phase, state.end),
    side: now && now.steps.length > 1 && now.group !== 'list' ? now.steps.map((x) => ({ text: say(x, x.state === 'done' ? 'done' : 'now'), state: x.state === 'failed' ? 'stopped' : x.state })) : [],
    record,
    since: starts[0] ?? null,
  }
}

/** How long what happens now has run, as a clock: 0:42, 7:01, 1:02:03. Never a time left. */
export function elapsed(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000) || 0)
  const two = (n: number) => String(n).padStart(2, '0')
  const h = Math.floor(s / 3600)
  const m = Math.floor(s / 60) % 60
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`
}

/* ---------------------------------------------------------------- the file check */

const pagesOf = (files: FileCheck[]) => files.reduce((a, f) => a + f.pages, 0)
/** "Gick igenom 3 filer och läste in 2 sidor" */
const intakeDone = (files: FileCheck[]) =>
  `Gick igenom ${plural(files.length, 'fil', 'filer')}` + (pagesOf(files) ? ` och läste in ${plural(pagesOf(files), 'sida', 'sidor')}` : '')
const filesPages = (files: FileCheck[]) =>
  [plural(files.length, 'fil', 'filer'), pagesOf(files) ? plural(pagesOf(files), 'sida', 'sidor') : ''].filter(Boolean).join(', ')
const KIND_WORD: Record<FileCheck['kind'], string> = { pdf: 'PDF', docx: 'Word', xlsx: 'Excel', csv: 'CSV', image: 'Bild', duplicate: '', unread: '' }
/** A file's kind by its extension, in the words a file row uses before the kind is read. */
export function extKind(name: string): 'PDF' | 'Word' | 'Excel' | 'Ritning' | 'ZIP' | 'Fil' {
  const x = name.slice(name.lastIndexOf('/') + 1).split('.').slice(1).pop()?.toLowerCase()
  return x === 'pdf' ? 'PDF' : x === 'docx' || x === 'doc' ? 'Word' : x === 'xlsx' || x === 'xls' || x === 'csv' ? 'Excel'
    : x === 'dwg' ? 'Ritning' : x === 'zip' ? 'ZIP' : 'Fil'
}
const UNREAD: Partial<Record<UnreadReason, string>> = {
  dwg: 'Ritning · DWG läses inte',
  type: 'Fil · filtypen läses inte',
  xls: 'Excel · gammalt format, läses inte',
  zip: 'ZIP · går inte att packa upp',
  'zip-empty': 'ZIP · innehåller inga filer',
  'zip-large': 'ZIP · blir för stor uppackad',
}
/** Why a file is not read, on the wait screen and in the result. */
export const unreadLine = (f: Pick<FileCheck, 'name' | 'reason'>) => (f.reason && UNREAD[f.reason])
  || `${extKind(f.name)} · ${f.reason === 'broken' ? 'går inte att öppna' : 'läses inte'}`

/** A file whose drawing pages were read from the picture, said in the form of a file that is not read. */
const pictures = (n: number) => `${plural(n, 'ritningssida', 'ritningssidor')} har texten som bild`

/** A file's pages read from the picture with no text found; an image file is its one picture. */
const empty = (f: FileCheck) => `Ingen text hittades på ${f.kind === 'image' ? 'bilden' : plural(f.ocr_empty ?? 0, 'sida', 'sidor')}`
/** A file read from the picture whose every page has no text: nothing in it can be quoted. */
export const allEmpty = (f: FileCheck) => f.pages > 0 && f.ocr_empty === f.pages

/** A file's path in the tender folder, its folder (empty at the top) and its own name: the name stays readable where
 * the path is too long for a line. */
export interface FileRow { name: string; folder: string; file: string; text: string; kind: FileCheck['kind'] }
/** Each file as the check found it: what it is and its pages, the file it copies, or why it is not read, how many of
 * its drawing pages were read from the picture, and on how many pages read from the picture no text was found.
 * A file that is not read comes first, then one whose drawing pages were read from the picture or that has no text on
 * any page, then a copy, then the rest in the check's order. */
export function fileRows(files: FileCheck[]): FileRow[] {
  const rank = (f: FileCheck) => (f.kind === 'unread' ? 0 : f.ocr_drawings || allEmpty(f) ? 1 : f.kind === 'duplicate' ? 2 : 3)
  return [...files].sort((a, b) => rank(a) - rank(b)).map((f) => ({
    name: f.name,
    folder: f.name.slice(0, Math.max(0, f.name.lastIndexOf('/'))),
    file: f.name.slice(f.name.lastIndexOf('/') + 1),
    kind: f.kind,
    text: f.kind === 'unread' ? unreadLine(f)
      : f.kind === 'duplicate' ? (f.duplicate_of ? `Kopia av ${f.duplicate_of}` : '')
        : [f.kind === 'image' ? KIND_WORD.image : `${KIND_WORD[f.kind]} · ${plural(f.pages, 'sida', 'sidor')}`,
          f.ocr_empty ? empty(f) : '', f.ocr_drawings ? pictures(f.ocr_drawings) : ''].filter(Boolean).join('. '),
  }))
}
/** "4 filer, 3 sidor · 1 läses inte" */
export function filesLine(files: FileCheck[]): string {
  const unread = files.filter((f) => f.kind === 'unread').length
  return [filesPages(files), unread ? `${fmtNum(unread)} läses inte` : ''].filter(Boolean).join(' · ')
}
