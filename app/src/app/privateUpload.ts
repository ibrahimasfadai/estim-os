// A private upload: the browser hashes the tender's files and opens the upload, sends each 4 MiB part the server does
// not hold yet, and seals it, which starts the reading. The server checks every part against its hash.
import { API, api } from '../projects'
import { baseName, type Drop } from './upload'

const CHUNK = 4 << 20
const LIMIT = 4 * 2 ** 30

type State = 'open' | 'pending_verification' | 'queued' | 'reading' | 'stopped' | 'completed' | 'sealed'
/** A file of an upload as the server holds it: `accepted` of its parts are stored. */
interface Stored { path: string; size: number; digests: string[]; version: string; accepted: number }
/** An upload as the server answers it. */
export interface Upload { tender: string; firm: string; name: string; run_id: string | null; state: State; files: Stored[] }
/** How far a send has come: each file with its parts and how many are stored, and the file being worked on. */
export interface Sending { files: { path: string; size: number; parts: number; stored: number }[]; at: number }

/** The upload cannot go on as chosen; the message says why in one line. */
export class Refused extends Error {
  constructor(message: string, readonly status?: number) { super(message) }
}
export const GONE = 'Uppladdningen har gått ut.'
const TOO_LARGE = 'Underlaget är över 4 GB.'

async function request(path: string, signal: AbortSignal, init?: RequestInit) {
  signal.throwIfAborted()
  if (globalThis.document?.body.hidden) throw new DOMException('The page is leaving.', 'AbortError')
  const response = await api(`${API}/api/${path}`, { ...init, signal }, '/nytt?avslutad')
  if (response.ok) return response
  const { status } = response
  if (status >= 500 || status === 408 || status === 429) throw new Error('transfer interrupted')
  throw new Refused(status === 413 ? TOO_LARGE : status === 400 ? 'Filerna kunde inte tas emot.'
    : [403, 404, 410].includes(status) ? GONE : 'Uppladdningen kunde inte slutföras.', status)
}

function parsed(upload: Upload, tender?: string): Upload {
  if ((tender && upload.tender !== tender) || (upload.state === 'open' && (!upload.files.length ||
    upload.files.some((f) => f.digests.length !== Math.ceil(f.size / CHUNK) || !(f.accepted >= 0 && f.accepted <= f.digests.length)))))
    throw new Refused('Uppladdningen kunde inte slutföras.')
  return upload
}

/** A drop as it would go, every file waiting. */
export const waiting = (drop: Drop): Sending['files'] =>
  drop.files.map(({ path, file }) => ({ path, size: file.size, parts: Math.ceil(file.size / CHUNK), stored: 0 }))

/** An upload's files as far as the server holds them. */
export const progressOf = (upload: Upload): Sending['files'] =>
  upload.files.map((f) => ({ path: f.path, size: f.size, parts: f.digests.length, stored: f.accepted }))

/** The percent of the bytes stored, 100 only when every part is. */
export const percent = ({ files }: Sending) => {
  const total = files.reduce((n, f) => n + f.size, 0)
  return total ? Math.floor(files.reduce((n, f) => n + Math.min(f.size, f.stored * CHUNK), 0) / total * 100) : 0
}

async function hashed(path: string, file: File, signal: AbortSignal) {
  const digests = []
  for (let i = 0; i < file.size; i += CHUNK) {
    signal.throwIfAborted()
    const bytes = await file.slice(i, i + CHUNK).arrayBuffer().catch(() => { throw new Refused(`${baseName(path)} kunde inte läsas.`) })
    const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
    digests.push(Array.from(hash, (b) => b.toString(16).padStart(2, '0')).join(''))
  }
  return digests
}

/** Hashes the drop and opens its upload in the firm under the drop's name. The same ticket finds the upload it opened. */
export async function open(firm: string, ticket: string, drop: Drop, signal: AbortSignal) {
  const paths = new Set<string>()
  for (const { path, file } of drop.files) {
    if (paths.has(path)) throw new Refused(`${baseName(path)} finns två gånger.`)
    if (!file.size) throw new Refused(`${baseName(path)} är tom.`)
    paths.add(path)
  }
  if (drop.files.reduce((n, f) => n + f.file.size, 0) > LIMIT) throw new Refused(TOO_LARGE)
  const described = []
  for (const { path, file } of drop.files) described.push({ path, size: file.size, digests: await hashed(path, file, signal) })
  const response = await request(`firms/${firm}/uploads`, signal, {
    method: 'POST', body: JSON.stringify({ request: ticket, name: drop.name, files: described }),
  })
  return parsed(await response.json())
}

/** The upload as the server holds it now. Asking recovers a part stored before its receipt was lost. */
export async function check(tender: string, signal: AbortSignal) {
  const response = await request(`projects/${tender}/upload/resume`, signal, { method: 'POST' })
  return parsed(await response.json(), tender)
}

/** What a pick lacks to finish the upload, as one line: the files the server still needs parts of that it leaves out,
 * else the first whose size differs. */
export function lacks(upload: Upload, drop: Drop): string | null {
  const picked = new Map(drop.files.map((f) => [f.path, f.file.size]))
  const needed = upload.files.filter((f) => f.accepted < f.digests.length)
  const absent = needed.filter((f) => !picked.has(f.path)).map((f) => baseName(f.path))
  if (absent.length) return `Saknas: ${absent.join(', ')}`
  const changed = needed.find((f) => picked.get(f.path) !== f.size)
  return changed ? `${baseName(changed.path)} har ändrats.` : null
}

/** Sends every part the server lacks, in its order, from the dropped file at each path. A part is read before it goes,
 * so a file the browser no longer reads is named instead of failing as a broken line on every retry. A part the
 * server refuses as unlike its hash means the file changed since the upload was opened. */
export async function send(upload: Upload, drop: Drop, signal: AbortSignal, progress: (s: Sending) => void) {
  const sources = new Map(drop.files.map((f) => [f.path, f.file]))
  const files = progressOf(upload)
  for (const [at, f] of upload.files.entries()) {
    for (let i = f.accepted; i < f.digests.length; i++) {
      progress({ files: [...files], at })
      const body = await sources.get(f.path)!.slice(i * CHUNK, (i + 1) * CHUNK).arrayBuffer()
        .catch(() => { throw new Refused(`${baseName(f.path)} kunde inte läsas.`) })
      await request(`projects/${upload.tender}/upload`, signal, {
        method: 'PUT', body,
        headers: { 'X-Estim-Version': f.version, 'X-Estim-Part': String(i) },
      }).catch((e) => { throw e instanceof Refused && e.status === 400 ? new Refused(`${baseName(f.path)} har ändrats.`) : e })
      files[at] = { ...files[at], stored: i + 1 }
    }
  }
  progress({ files, at: files.length - 1 })
}

/** Seals a fully stored upload, which starts its reading: the run's id, or null when neither the seal nor a readback
 * gave a receipt. */
export async function seal(upload: Upload, signal: AbortSignal): Promise<string | null> {
  const endpoint = `projects/${upload.tender}/upload`
  const receipt = async (path: string, init: RequestInit) => {
    try {
      const job: Partial<Upload> = await (await request(path, signal, init)).json()
      if (job.tender === upload.tender && job.state && job.state !== 'open' && job.run_id) return job.run_id
    } catch (e) {
      if (e instanceof Refused || signal.aborted) throw e
    }
    return null
  }
  return await receipt(`${endpoint}/seal`, { method: 'POST', body: JSON.stringify({ versions: upload.files.map((f) => f.version) }) })
    ?? await receipt(endpoint, { method: 'GET' })
}
