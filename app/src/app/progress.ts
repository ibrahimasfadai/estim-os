// What the private reading screen shows of a reading (api/uploads.py, job): one progress card while it runs or once it
// is done, and one stop card with only what the estimator can fix once it stops.
import { plural } from '../lib/format'
import type { Progress } from '../projects'
import { extKind, phaseOf, unreadLine, type FileCheck } from './reading'

export type Mark = 'wait' | 'active' | 'done' | 'warn'
export type Icon = 'doc' | 'drw' | 'lst'
/** A file row: its name, the path it has in the upload, what it is or how far it is read, and how much of it is read. */
export interface FileLine { name: string; path: string; icon: Icon; sub: string; mark: Mark; part: number }
/** A step after the files, and the grey line a done step shows beside its name. */
export interface StepLine { label: string; mark: Mark; detail?: string }
export interface Card {
  heading: string
  percent: number
  /** The files in the upload, and whether they are unpacked. */
  unpack: { text: string; done: boolean }
  rows: FileLine[]
  steps: StepLine[]
  done: boolean
  paused: boolean
}
export interface Stopped { heading: string; line?: string; rows: FileLine[]; upload: boolean; resume?: boolean }

/** The steps after the files, in order, by the step the worker reports, and the line each shows once done (map §6.1). */
const STEPS: [id: string, label: string, done?: string][] = [
  ['facts', 'Hittar projektuppgifter', 'Projektnamn, beställare, adress och sista anbudsdag'],
  ['build', 'Bygger kalkylen'],
  ['link', 'Kopplar posterna till underlaget'],
]
/** Where the bar stands: unpacking takes it to 8 %, reading the files to 70 %, then each named step. */
const BAR = { unpacked: 8, read: 70, facts: 70, build: 80, link: 90 }

const base = (path: string) => path.slice(path.lastIndexOf('/') + 1)
/** A file whose every page is a drawing read from the picture. */
const drawing = (f: FileCheck) => f.kind === 'pdf' && f.pages > 0 && f.ocr_drawings === f.pages
const kindWord = (f: FileCheck) => drawing(f) ? 'Ritning' : f.kind === 'xlsx' || f.kind === 'csv' ? 'Lista'
  : f.kind === 'docx' ? 'Word' : f.kind === 'pdf' ? 'PDF' : 'Fil'
const ICON: Record<string, Icon> = { Ritning: 'drw', Lista: 'lst', Excel: 'lst' }

function line(f: FileCheck, mark: Mark, read: number): FileLine {
  const kind = kindWord(f)
  const sub = mark === 'done'
    ? kind === 'Ritning' ? 'Skannad ritning, läst ur bilden' : kind === 'Lista' ? 'Lista · alla rader lästa'
      : kind === 'Fil' ? 'Läst' : f.pages === 1 ? '1 sida läst' : `${f.pages} sidor lästa`
    : mark === 'active'
      ? kind === 'Ritning' ? 'Tolkar ritningen ur bilden' : kind === 'Lista' ? 'Läser raderna'
        : kind !== 'Fil' && f.pages > 1 ? `Sida ${Math.min(f.pages, read + 1)} av ${f.pages}` : 'Läser'
      : kind + (kind !== 'Lista' && f.pages > 1 ? ` · ${f.pages} sidor` : '')
  return { name: base(f.name), path: f.name, icon: ICON[kind] ?? 'doc', sub, mark, part: f.pages ? Math.min(1, read / f.pages) : 0 }
}

/** The progress card of a reading that has not stopped, or that waits for its bill to be settled. */
export function card(s: Progress): Card {
  const done = s.state === 'completed'
  const paused = s.state === 'stopped'
  // A lease that ran out leaves the reading queued until the next claim: what it read stays, nothing is under way.
  const running = s.state === 'reading'
  const files = s.files
  const count = files ? files.length : s.total_files
  // the files are checked once every byte is (D49 b), and read in once the reader names them
  const unpack = { text: `${plural(count, 'fil', 'filer')} i uppladdningen`, done: done || !!files || (s.total_bytes > 0 && s.verified_bytes >= s.total_bytes) }
  const readable = (files ?? []).filter(f => f.kind !== 'duplicate' && f.kind !== 'unread' && f.pages > 0)
  const finished = (f: FileCheck) => done || (s.read[f.name] ?? 0) >= f.pages
  const left = readable.filter(f => !finished(f))
  // The worker reports a file once a group of its pages is checked: a file part read is active, else the first one left.
  const partly = left.filter(f => (s.read[f.name] ?? 0) > 0)
  const active = new Set(!running ? [] : partly.length ? partly : left.slice(0, 1))
  const marks = new Map<string, FileLine>()
  for (const f of files ?? []) {
    if (f.kind === 'duplicate' || f.kind === 'unread') continue
    marks.set(f.name, line(f, finished(f) ? 'done' : active.has(f) ? 'active' : 'wait', s.read[f.name] ?? 0))
  }
  const rows = (files ?? []).map((f): FileLine => {
    if (f.kind === 'unread') return { name: base(f.name), path: f.name, icon: ICON[extKind(f.name)] ?? 'doc', sub: unreadLine(f), mark: 'warn', part: 0 }
    if (f.kind !== 'duplicate') return marks.get(f.name)!
    const original = f.duplicate_of ? marks.get(f.duplicate_of) : undefined
    return {
      name: base(f.name), path: f.name, icon: original?.icon ?? 'doc', sub: f.duplicate_of ? `Kopia av ${base(f.duplicate_of)}` : '',
      mark: original?.mark === 'done' ? 'done' : 'wait', part: 0,
    }
  })
  const reached = done ? STEPS.length : STEPS.findIndex(([id]) => id === s.step)
  const steps = STEPS.map(([, label, detail], i): StepLine => i < reached
    ? { label, mark: 'done', ...(detail ? { detail } : {}) }
    : { label, mark: i === reached && running ? 'active' : 'wait' })
  const filesRead = !!files && !left.length
  const heading = done ? 'Underlaget är inläst' : paused ? 'Läsningen är pausad' : !files || !running ? 'Packar upp'
    : !filesRead ? `Läser fil ${Math.min(readable.length, readable.length - left.length + 1)} av ${readable.length}` : 'Bygger kalkylen'
  const percent = done ? 100 : !files ? Math.floor(BAR.unpacked * (s.total_bytes ? s.verified_bytes / s.total_bytes : 0))
    : !filesRead ? BAR.unpacked + Math.floor((BAR.read - BAR.unpacked) * (s.total ? s.processed / s.total : 0))
      : s.step ? BAR[s.step] : BAR.read
  return { heading, percent, unpack, rows, steps, done, paused }
}

/** What a reading that is done read (D52): the files it could not read, and "{R} av {N} filer lästa", then the pages
 * and the lists of the files it read when there are any (reference design §6.1). */
export function summary(s: Progress): { unread: string[]; line: string } {
  const files = s.files ?? []
  const unread = files.filter(f => f.kind === 'unread')
  const read = files.filter(f => f.kind !== 'unread' && f.kind !== 'duplicate')
  const list = (f: FileCheck) => f.kind === 'xlsx' || f.kind === 'csv'
  const pages = read.filter(f => !list(f)).reduce((n, f) => n + f.pages, 0)
  const lists = read.filter(list).length
  return {
    unread: unread.map(f => base(f.name)),
    line: `${files.length - unread.length} av ${files.length} filer lästa` + (pages > 0 ? ` · ${pages} sidor` : '')
      + (lists > 0 ? ` · ${plural(lists, 'lista', 'listor')}` : ''),
  }
}

/** A reading that waits for its bill to be settled stays on the progress card; it goes on by itself. */
export const isPaused = (s: Pick<Progress, 'state' | 'reason'>) => phaseOf({ running: false, end: null, job: s.state, reason: s.reason }) === 'paused'

/** The stop card: a heading, a line only for the one thing the estimator can fix, the files that stopped the reading,
 * and for the uploader the way on: to continue the reading, or a new upload while nothing of the tender was read. */
export function stopped(s: Progress): Stopped {
  const upload = s.own && s.steps === 0
  const failure = s.failure ?? {}
  if (s.reason === 'cancelled') return { heading: 'Läsningen är stoppad', rows: [], upload: s.own }
  if (s.resumable) return { heading: 'Läsningen stannade', rows: [], upload: false, resume: true }
  if (s.reason === 'reader_failed' && s.refusal) return { heading: 'Läsningen stannade', rows: [], upload: false }
  if (s.reason === 'reader_failed' && failure.step === 'intake') {
    const files = s.files ?? []
    const warn = (f: FileCheck, sub: string): FileLine => ({ name: base(f.name), path: f.name, icon: ICON[extKind(f.name)] ?? 'doc', sub, mark: 'warn', part: 0 })
    const rows = failure.reason === 'unsupported' ? files.filter(f => f.kind === 'unread').map(f => warn(f, unreadLine(f)))
      : failure.reason === 'too-large' ? files.filter(f => f.name === failure.file).map(f => warn(f, 'PDF · en sida är för stor')) : []
    if (rows.length) return { heading: 'Underlaget är inte komplett', rows, upload }
  }
  if (failure.reason === 'too-large' && s.steps === 0) return { heading: 'Läsningen stannade', line: 'En del av underlaget är för stor.', rows: [], upload }
  return { heading: 'Läsningen stannade', rows: [], upload }
}
