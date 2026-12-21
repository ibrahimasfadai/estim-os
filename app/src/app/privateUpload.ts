import { API, api } from '../projects'
import type { Drop } from './upload'

const CHUNK = 4 << 20
export interface Submission {
  tender: string
  firm: string
  name: string
  run_id: string | null
  state: 'open' | 'pending_verification' | 'queued' | 'reading' | 'stopped' | 'completed' | 'sealed'
}
export interface Transfers { firms: string[]; uploads: Submission[] }
export interface Checked extends Submission {
  ready?: { versions: string[]; paths: string[] }
  uncertain?: boolean
}
interface Description { path: string; size: number; digests: string[] }
interface Progress extends Submission {
  files: (Description & { version: string; accepted: number })[]
}

export class Rejected extends Error {}
export const closed = 'Uppladdningen har gått ut eller så saknar du behörighet.'

async function request(path: string, init?: RequestInit) {
  const response = await api(`${API}/api/${path}`, init, path === 'uploads' ? '/projekt' : '/nytt?avslutad')
  if (response.ok) return response
  const { status } = response
  if (status >= 500 || status === 408 || status === 429) throw new Error('transfer interrupted')
  if ([401, 403, 404, 410].includes(status)) throw new Rejected(closed)
  if (status === 413) throw new Rejected('Underlaget är för stort. Välj färre eller mindre filer.')
  if (status === 400) throw new Rejected('Kontrollera filnamn och innehåll och välj filerna igen.')
  throw new Rejected('Uppladdningen kunde inte slutföras. Ladda om sidan för att se aktuell status.')
}

export const transfers = async (): Promise<Transfers> => (await request('uploads')).json()
const path = (tender: string) => `projects/${tender}/upload`
export const cancel = (tender: string, signal: AbortSignal) => writer(signal)(path(tender) + '/cancel', { method: 'POST' })

function writer(signal: AbortSignal) {
  const href = globalThis.location?.href
  return (endpoint: string, init: RequestInit) => {
    // A hash or request can resolve after navigation, before React aborts the transfer.
    signal.throwIfAborted()
    if (globalThis.location?.href !== href || globalThis.document?.body.hidden)
      throw new Rejected('Uppladdningen har pausats.')
    return request(endpoint, { ...init, signal })
  }
}

function summary({ tender, firm, name, state, run_id }: Progress): Submission {
  return { tender, firm, name, state, run_id }
}

async function seal(upload: Submission, versions: string[], write: ReturnType<typeof writer>): Promise<Checked> {
  const endpoint = path(upload.tender)
  async function receipt(method: 'POST' | 'GET') {
    try {
      const response = method === 'POST'
        ? await write(endpoint + '/seal', { method, body: JSON.stringify({ versions }) })
        : await write(endpoint, { method })
      const job: Partial<Submission> = await response.json()
      if (job?.tender !== upload.tender || (method === 'GET' && job.firm !== upload.firm)) return
      if (job.state && job.state !== 'open' && job.run_id)
        return { ...upload, state: job.state, run_id: job.run_id }
    } catch (e) {
      if (e instanceof Rejected || (e instanceof DOMException && e.name === 'AbortError')) throw e
    }
  }
  return await receipt('POST') ?? await receipt('GET') ?? { ...upload, uncertain: true }
}

// Opening recovers a missing part receipt. Only the submit button confirms the versions shown as ready.
export async function resume(item: Submission, signal: AbortSignal, confirmed?: string[]): Promise<Checked> {
  const write = writer(signal)
  const response = await write(path(item.tender) + '/resume', { method: 'POST' })
  const upload: Progress = await response.json()
  if (upload.tender !== item.tender || upload.firm !== item.firm) throw new Rejected(closed)
  const current = summary(upload)
  if (current.state !== 'open') return current
  const { files } = upload
  if (current.run_id || !files.length || files.some(f => !f.version || f.size <= 0 ||
    f.digests.length !== Math.ceil(f.size / CHUNK) || !Number.isInteger(f.accepted) ||
    f.accepted < 0 || f.accepted > f.digests.length)) throw new Rejected(closed)
  if (files.some(f => f.accepted !== f.digests.length)) return current
  const versions = files.map(f => f.version)
  if (!confirmed) return { ...current, ready: { versions, paths: files.map(f => f.path) } }
  if (confirmed.length !== versions.length || versions.some((v, i) => v !== confirmed[i])) throw new Rejected(closed)
  return seal(current, versions, write)
}

async function describe(drop: Drop, signal: AbortSignal) {
  const paths = new Set(drop.files.map(f => f.path))
  if (!paths.size || paths.size !== drop.files.length || drop.files.some(f => !f.file.size))
    throw new Rejected('Ta bort tomma filer och dubbletter.')
  if (drop.files.reduce((sum, f) => sum + f.file.size, 0) > 4 * 2 ** 30)
    throw new Rejected('Underlaget är för stort. Välj högst 4 GiB.')
  const files = new Map<string, Description>()
  for (const { path, file } of drop.files) {
    const digests = []
    for (let i = 0; i < file.size; i += CHUNK) {
      signal.throwIfAborted()
      const bytes = await file.slice(i, i + CHUNK).arrayBuffer().catch(() => {
        throw new Rejected('Filen kunde inte läsas. Välj filerna igen.')
      })
      const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
      digests.push(Array.from(hash, b => b.toString(16).padStart(2, '0')).join(''))
    }
    files.set(path, { path, size: file.size, digests })
  }
  return files
}

export interface Selection { drop: Drop; firm: string; ticket: string; tender?: string }

export async function submit(selection: Selection, signal: AbortSignal,
  onOpen: (s: Submission) => void, progress: (message: string) => void) {
  const { drop, firm, ticket, tender } = selection
  const write = writer(signal)
  progress('Kontrollerar filerna …')
  const files = await describe(drop, signal)
  const name = drop.name === 'Nytt projekt' ? drop.files[0].file.name : drop.name
  const response = tender
    ? await write(path(tender) + '/resume', { method: 'POST' })
    : await write(`firms/${firm}/uploads`, {
      method: 'POST', body: JSON.stringify({ request: ticket, name, files: [...files.values()] }),
    })
  const upload: Progress = await response.json()
  // Verify the whole selection before sending any bytes, even when resuming the last file.
  if (upload.firm !== firm || (tender && tender !== upload.tender) || files.size !== upload.files.length ||
    upload.files.some(f => {
      const picked = files.get(f.path)
      return !picked || picked.size !== f.size || picked.digests.join() !== f.digests.join()
    })) throw new Rejected('Välj samma filer som när du började.')
  const current = summary(upload)
  if (current.state !== 'open') return current
  onOpen(current)
  const endpoint = path(upload.tender)
  const total = upload.files.reduce((n, f) => n + f.size, 0)
  let saved = upload.files.reduce((n, f) => n + Math.min(f.size, f.accepted * CHUNK), 0)
  const sources = new Map(drop.files.map(f => [f.path, f.file]))
  for (const f of upload.files) {
    const file = sources.get(f.path)!
    for (let i = f.accepted; i < f.digests.length; i++) {
      progress(`${saved.toLocaleString('sv-SE')} av ${total.toLocaleString('sv-SE')} byte sparade`)
      const body = file.slice(i * CHUNK, (i + 1) * CHUNK)
      await write(endpoint, { method: 'PUT', body, headers: {
        'X-Estim-Version': f.version, 'X-Estim-Part': String(i),
      } })
      saved += body.size
    }
  }
  progress('Skickar filerna för kontroll …')
  return seal(current, upload.files.map(f => f.version), write)
}
