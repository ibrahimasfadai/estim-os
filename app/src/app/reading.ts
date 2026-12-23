// A reading as the API tells it: how it stands (GET /api/projects) and its file check, and what the screens call them.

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
  /** The drawing pages intake read from the picture. */
  ocr_drawings?: number
}
/** How a reading stands. */
export type JobState = 'pending_verification' | 'queued' | 'reading' | 'completed' | 'stopped'
export interface RunState { running: boolean; job: JobState; reason: string | null }

export type Phase = 'verification-queue' | 'verifying' | 'queued' | 'reading' | 'done' | 'cancelled' | 'paused' | 'failed'
export function phaseOf({ running, job, reason }: RunState): Phase {
  if (job === 'pending_verification') return running ? 'verifying' : 'verification-queue'
  // a job held for its bill goes on by itself once it is settled (D37 b)
  if (job === 'stopped') return reason === 'cancelled' ? 'cancelled' : reason === 'reconciliation' ? 'paused' : 'failed'
  return job === 'completed' ? 'done' : job
}

export const pending = (phase: Phase | null) => phase === 'verification-queue' || phase === 'verifying' || phase === 'queued' || phase === 'reading'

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
