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
export const cancel = (tender: string) => request(path(tender) + '/cancel', { method: 'POST' })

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
  const href = globalThis.location?.href
  function write(endpoint: string, init: RequestInit) {
    // A hash or request can resolve after navigation, before React aborts the transfer.
    if (globalThis.location?.href !== href) throw new Rejected('Uppladdningen har pausats.')
    return request(endpoint, { ...init, signal })
  }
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
  const { tender: id, state } = upload
  const summary = { tender: id, name: upload.name, firm, state, run_id: upload.run_id }
  if (state !== 'open') return summary
  onOpen(summary)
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
  const receipt = await write(endpoint + '/seal', {
    method: 'POST', body: JSON.stringify({ versions: upload.files.map(f => f.version) }),
  })
  const job: Pick<Submission, 'state' | 'tender' | 'run_id'> = await receipt.json()
  if (job.tender !== id || !job.state || !job.run_id) throw new Error('missing receipt')
  return { ...summary, state: job.state, run_id: job.run_id }
}
