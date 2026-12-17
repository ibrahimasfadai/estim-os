// A reading as the API tells it (GET /api/projects/<slug>/runs/<run_id>, see api/README.md and the run folder in
// pipeline/README.md) and what the wait screen says of it, in the estimator's words. Every sentence here comes from a
// step's id or a typed `reason`; the API sends no event's English `why`.
import { fmtNum } from '../lib/format'

/** One line of the run's events.jsonl. */
export interface RunEvent {
  at: string
  step: string
  event: 'start' | 'end' | 'wait' | 'fail'
  reason?: string
  outcome?: 'done' | 'stopped' | 'refused' | 'failed' | 'cancelled'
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
export interface RunStatus { run_id: string; running: boolean; files: FileCheck[] | null; events: RunEvent[] }
/** How a reading stands: whether a process reads it now, and the run event its last invocation ended with. */
export interface RunState { running: boolean; end: RunEvent | null }

export type Phase = 'uploading' | 'upload-failed' | 'unstarted' | 'reading' | 'done' | 'cancelled' | 'paused' | 'down' | 'failed' | 'gone' | 'refused'
export type Action = 'cancel' | 'retry' | 'upload'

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
export function phaseOf({ running, end }: RunState): Phase {
  if (running) return 'reading'
  if (!end) return 'gone'
  if (end.outcome === 'done' || end.outcome === 'cancelled' || end.outcome === 'refused') return end.outcome
  const reason = end.reason ?? ''
  return end.outcome === 'stopped' && Object.hasOwn(STOPPED, reason) ? STOPPED[reason] : 'failed'
}

/** What each phase is called and offers. `title` of a reading is the step that runs; see view(). */
export const PHASE: Record<Phase, { title: string; note: string; short: string; act: Action | null; actText: string }> = {
  uploading: { title: 'Laddar upp filerna', note: 'Låt fliken vara öppen tills filerna är uppladdade.', short: 'Laddas upp', act: null, actText: '' },
  'upload-failed': { title: 'Filerna kom inte fram', note: 'Inget är sparat. Försök igen.', short: 'Kom inte fram', act: 'upload', actText: 'Försök igen' },
  unstarted: { title: 'Läsningen kunde inte starta', note: 'Det beror inte på filerna, och inget är sparat. Försök igen om en stund.', short: 'Startade inte', act: 'upload', actText: 'Försök igen' },
  reading: { title: 'Läser underlaget', note: 'Du kan stänga fliken. Läsningen fortsätter, och projektet finns under Aktiva projekt.', short: 'Läses', act: 'cancel', actText: 'Avbryt läsningen' },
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
  'answer-key': 'En av filerna är ett av firmans egna anbud. Ladda upp mappen igen utan den filen.',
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

type Group = 'posts' | 'last'
interface Kind { now: (part: string, parts: number) => string; done: (part: string, parts: number) => string; group?: Group }
const same = (now: string, done: string): Kind => ({ now: () => now, done: () => done })
/** Each step the pipeline writes events for (pipeline/README.md, Run folder). posts-<k> and docs-<n> carry a part. */
const KIND: Record<string, Kind> = {
  guard: same('Kontrollerar filerna', 'Kontrollerade filerna'),
  intake: same('Läser in filerna', 'Läste in filerna'),
  krav: same('Listar vad underlaget kräver', 'Listade vad underlaget kräver'),
  villkor: same('Går igenom avtalsvillkoren', 'Gick igenom avtalsvillkoren'),
  frame: same('Lägger upp kalkylens poster', 'Lade upp kalkylens poster'),
  posts: { now: (k) => `Skriver posterna i avsnitt ${k}`, done: (k) => `Skrev posterna i avsnitt ${k}`, group: 'posts' },
  'review-a': { ...same('Letar efter saknade handlingar och motsägelser', 'Letade efter saknade handlingar och motsägelser'), group: 'last' },
  motstrid: { ...same('Prövar motsägelserna', 'Prövade motsägelserna'), group: 'last' },
  'review-b': { ...same('Går igenom checklistan och produkterna', 'Gick igenom checklistan och produkterna'), group: 'last' },
  form: { ...same('Läser anbudsformuläret', 'Läste anbudsformuläret'), group: 'last' },
  docs: { now: (n, all) => `Sammanfattar sidorna${all > 1 ? `, del ${n}` : ''}`, done: (n, all) => `Sammanfattade sidorna${all > 1 ? `, del ${n}` : ''}`, group: 'last' },
  antal: { ...same('Räknar antalen kalkylen vilar på', 'Räknade antalen kalkylen vilar på'), group: 'last' },
  check: same('Kontrollerar varje källa mot underlaget', 'Kontrollerade varje källa mot underlaget'),
}
const UNKNOWN_KIND = same('Läser underlaget', 'Läste en del av underlaget')
/** Steps that run side by side, said together when more than one of them is in the reading. */
const GROUP: Record<Group, { now: (n: number) => string; done: (n: number) => string }> = {
  posts: { now: (n) => `Skriver posterna, ${n} avsnitt samtidigt`, done: (n) => `Skrev posterna, ${n} avsnitt samtidigt` },
  last: {
    now: (n) => `Granskar kalkylen och läser resten av underlaget, ${n} delar samtidigt`,
    done: (n) => `Granskade kalkylen och läste resten av underlaget, ${n} delar samtidigt`,
  },
}

/** A step id as its kind and part: posts-63.B is posts and 63.B; review-a is itself. */
function parse(id: string): { kind: string; part: string } {
  if (Object.hasOwn(KIND, id)) return { kind: id, part: '' }
  const i = id.indexOf('-')
  return i > 0 && Object.hasOwn(KIND, id.slice(0, i)) ? { kind: id.slice(0, i), part: id.slice(i + 1) } : { kind: id, part: '' }
}

type StepState = 'active' | 'waiting' | 'done' | 'failed' | 'stopped'
interface Step { id: string; kind: string; part: string; state: StepState; reason?: string }
/** A step, or the steps of a group, in the order the reading first reached them. */
interface Entry { group: Group | null; steps: Step[] }

/** Each step's last state over every invocation. A step that was running when an invocation began or ended stopped. */
function entries(events: RunEvent[]): Entry[] {
  const steps = new Map<string, Step>()
  const out: Entry[] = []
  const groups = new Map<Group, Entry>()
  const halt = () => { for (const s of steps.values()) if (s.state === 'active' || s.state === 'waiting') s.state = 'stopped' }
  for (const e of events) {
    if (e.step === 'run') { halt(); continue }
    let s = steps.get(e.step)
    if (!s) {
      s = { id: e.step, ...parse(e.step), state: 'active' }
      steps.set(e.step, s)
      const group = (KIND[s.kind] ?? UNKNOWN_KIND).group ?? null
      const entry = group ? groups.get(group) : undefined
      if (entry) entry.steps.push(s)
      else { const made: Entry = { group, steps: [s] }; out.push(made); if (group) groups.set(group, made) }
    }
    s.state = e.event === 'start' ? 'active' : e.event === 'wait' ? 'waiting' : e.event === 'end' ? 'done' : 'failed'
    s.reason = e.event === 'wait' ? e.reason : undefined
  }
  return out
}

export interface SideStep { text: string; state: 'done' | 'active' | 'waiting' | 'stopped' }
export interface View {
  phase: Phase
  /** What happens now, or how the reading ended. */
  title: string
  note: string
  /** The steps that run side by side now, each in its own tense. Empty while one step runs. */
  side: SideStep[]
  /** The steps that are done, oldest first, in the past tense. */
  record: string[]
}

export function view(s: RunStatus): View {
  const state = runState(s)
  const phase = phaseOf(state)
  const all = entries(s.events)
  const docs = all.flatMap((e) => e.steps).filter((x) => x.kind === 'docs').length
  const say = (x: Step, tense: 'now' | 'done') => {
    const k = KIND[x.kind] ?? UNKNOWN_KIND
    if (x.kind === 'intake' && tense === 'done' && s.files) return intakeDone(s.files)
    return k[tense](x.part, x.kind === 'docs' ? docs : 1)
  }
  const said = (e: Entry, tense: 'now' | 'done') => (e.group && e.steps.length > 1 ? GROUP[e.group][tense](e.steps.length) : say(e.steps[0], tense))
  const running = (x: Step) => x.state === 'active' || x.state === 'waiting'
  const record = all.filter((e) => e.steps.every((x) => x.state === 'done')).map((e) => said(e, 'done'))
  const now = phase === 'reading' ? all.filter((e) => e.steps.some(running)).pop() : undefined
  const waiting = now?.steps.find((x) => x.state === 'waiting')
  return {
    phase,
    title: phase === 'reading' ? (now ? said(now, 'now') : PHASE.reading.title) : PHASE[phase].title,
    note: waiting ? WAIT[waiting.reason ?? ''] ?? WAIT_ELSE : endNote(phase, state.end),
    side: now && now.steps.length > 1 ? now.steps.map((x) => ({ text: say(x, x.state === 'done' ? 'done' : 'now'), state: x.state === 'failed' ? 'stopped' : x.state })) : [],
    record,
  }
}

/* ---------------------------------------------------------------- the file check */

const plural = (n: number, one: string, many: string) => `${fmtNum(n)} ${n === 1 ? one : many}`
const pagesOf = (files: FileCheck[]) => files.reduce((a, f) => a + f.pages, 0)
/** "Gick igenom 3 filer och läste in 2 sidor" */
const intakeDone = (files: FileCheck[]) =>
  `Gick igenom ${plural(files.length, 'fil', 'filer')}` + (pagesOf(files) ? ` och läste in ${plural(pagesOf(files), 'sida', 'sidor')}` : '')
const filesPages = (files: FileCheck[]) =>
  [plural(files.length, 'fil', 'filer'), pagesOf(files) ? plural(pagesOf(files), 'sida', 'sidor') : ''].filter(Boolean).join(', ')
const KIND_WORD: Record<FileCheck['kind'], string> = { pdf: 'PDF', docx: 'Word', xlsx: 'Excel', csv: 'CSV', image: 'Bild', duplicate: '', unread: '' }
/** Why a file is not read and what to do about it, on the wait screen and in the result. */
const UNREAD: Record<UnreadReason, string> = {
  dwg: 'Ritningen är i DWG, som inte läses. Be beställaren om den som PDF.',
  type: 'Den här filtypen läses inte. Behövs filen, be beställaren om den som PDF.',
  xls: 'Excel i det gamla formatet läses inte. Sparad som .xlsx läses den.',
  zip: 'Zip-filen går inte att packa upp. Be beställaren om den igen.',
  'zip-empty': 'Zip-filen innehåller inga filer. Be beställaren om den igen.',
  'zip-large': 'Zip-filen blir för stor när den packas upp. Packa upp den och ladda upp de filer som behövs.',
  broken: 'Filen går inte att öppna. Be beställaren om den igen.',
}

/** A file whose drawing pages were read from the picture, said in the form of a file that is not read. */
const pictures = (n: number) => `${plural(n, 'ritningssida', 'ritningssidor')} har texten som bild. Be beställaren om ${n === 1 ? 'den' : 'dem'} som PDF med text.`

/** A file's pages read from the picture with no text found; an image file is its one picture. */
const empty = (f: FileCheck) => `Ingen text hittades på ${f.kind === 'image' ? 'bilden' : plural(f.ocr_empty ?? 0, 'sida', 'sidor')}`
/** A file read from the picture whose every page has no text: nothing in it can be quoted. */
export const allEmpty = (f: FileCheck) => f.pages > 0 && f.ocr_empty === f.pages

/** A file's path in the tender folder, its folder (empty at the top) and its own name: the name stays readable where
 * the path is too long for a line. */
export interface FileRow { name: string; folder: string; file: string; text: string; kind: FileCheck['kind'] }
/** Each file as the check found it: what it is and its pages, the file it repeats, or why it is not read, what to
 * ask the client for a drawing read from the picture, and on how many pages read from the picture no text was found.
 * A file that is not read comes first, then one whose drawing pages were read from the picture or that has no text on
 * any page, then a copy, then the rest in the check's order. */
export function fileRows(files: FileCheck[]): FileRow[] {
  const rank = (f: FileCheck) => (f.kind === 'unread' ? 0 : f.ocr_drawings || allEmpty(f) ? 1 : f.kind === 'duplicate' ? 2 : 3)
  return [...files].sort((a, b) => rank(a) - rank(b)).map((f) => ({
    name: f.name,
    folder: f.name.slice(0, Math.max(0, f.name.lastIndexOf('/'))),
    file: f.name.slice(f.name.lastIndexOf('/') + 1),
    kind: f.kind,
    text: f.kind === 'unread' ? (f.reason && UNREAD[f.reason]) || 'Filen läses inte'
      : f.kind === 'duplicate' ? `Samma fil som ${f.duplicate_of ?? 'en annan'}`
        : [f.kind === 'image' ? KIND_WORD.image : `${KIND_WORD[f.kind]} · ${plural(f.pages, 'sida', 'sidor')}`,
          f.ocr_empty ? empty(f) : '', f.ocr_drawings ? pictures(f.ocr_drawings) : ''].filter(Boolean).join('. '),
  }))
}
/** "4 filer, 3 sidor · 1 läses inte · 1 dubblett" */
export function filesLine(files: FileCheck[]): string {
  const unread = files.filter((f) => f.kind === 'unread').length
  const copies = files.filter((f) => f.kind === 'duplicate').length
  return [filesPages(files), unread ? `${fmtNum(unread)} läses inte` : '', copies ? plural(copies, 'dubblett', 'dubbletter') : ''].filter(Boolean).join(' · ')
}
