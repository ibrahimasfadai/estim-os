import { API, api } from '../projects'
import type { Drop } from './upload'

const CHUNK = 4 << 20
export interface Submission { tender: string; firm: string; name: string; state: 'open' | 'sealed' }
export interface Transfers { firms: string[]; uploads: Submission[] }
interface Description { path: string; size: number; digests: string[] }
interface Progress extends Submission {
  files: (Description & { version: string; accepted: number })[]
}

async function request(path: string, init?: RequestInit) {
  const response = await api(`${API}/api/${path}`, init)
  if (!response.ok) throw new Error('transfer failed')
  return response
}

export const transfers = async (): Promise<Transfers> => (await request('uploads')).json()
const path = (tender: string) => `projects/${tender}/upload`
export const cancel = (tender: string) => request(path(tender) + '/cancel', { method: 'POST' })

async function describe(drop: Drop, signal: AbortSignal) {
  const files = new Map<string, Description>()
  for (const { path, file } of drop.files) {
    if (!file.size || files.has(path)) throw new Error('invalid files')
    const digests = []
    for (let i = 0; i < file.size; i += CHUNK) {
      signal.throwIfAborted()
      const bytes = await file.slice(i, i + CHUNK).arrayBuffer()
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
  progress('Kontrollerar filerna …')
  const files = await describe(drop, signal)
  const response = tender
    ? await request(path(tender) + '/resume', { signal, method: 'POST' })
    : await request(`firms/${firm}/uploads`, {
      signal, method: 'POST', body: JSON.stringify({ request: ticket, name: drop.name, files: [...files.values()] }),
    })
  const upload: Progress = await response.json()
  // Verify the whole selection before sending any bytes, even when resuming the last file.
  if (upload.firm !== firm || (tender && tender !== upload.tender) || files.size !== upload.files.length ||
    upload.files.some(f => {
      const picked = files.get(f.path)
      return !picked || picked.size !== f.size || picked.digests.join() !== f.digests.join()
    })) throw new Error('different files')
  const { tender: id, name, state } = upload
  const summary = { tender: id, name, firm, state }
  if (state === 'sealed') return summary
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
      await request(endpoint, { signal, method: 'PUT', body, headers: {
        'X-Estim-Version': f.version, 'X-Estim-Part': String(i),
      } })
      saved += body.size
    }
  }
  progress('Verifierar de sparade filerna …')
  await request(endpoint + '/seal', {
    signal, method: 'POST', body: JSON.stringify({ versions: upload.files.map(f => f.version) }),
  })
  return { ...summary, state: 'sealed' as const }
}
