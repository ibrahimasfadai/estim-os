// Owner: U1. Dropped folder -> file list -> project match. Pending upload lives in sessionStorage
// so a reload on /nytt or /nytt/las keeps the files.
import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import type { FileEntry, ProjectId } from '../types/bundle'
import kolvenFiles from '../projects/kolven/gen/files.json'
import ekorrenFiles from '../projects/ekorren/gen/files.json'
import fagelnFiles from '../projects/fageln/gen/files.json'

export const KNOWN: Record<ProjectId, FileEntry[]> = {
  kolven: kolvenFiles as FileEntry[],
  ekorren: ekorrenFiles as FileEntry[],
  fageln: fagelnFiles as FileEntry[],
}

/** ak() from the original design file: strip diacritics, lowercase, drop the extension and every non-alphanumeric. */
export const ak = (n: string) =>
  n.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\.[a-z0-9]+$/, '').replace(/[^a-z0-9]/g, '')

const baseName = (p: string) => p.split('/').pop() ?? p
const hidden = (p: string) => p.split('/').some((s) => s.startsWith('.') || s === '__MACOSX') || /^(thumbs\.db|desktop\.ini)$/i.test(baseName(p))

export interface Picked { name: string; path: string; size: number }

/** Share of a project's file names present in the drop, 0–1. */
export function coverage(names: string[], known: FileEntry[]): number {
  if (!known.length) return 0
  const have = new Set(names.map((n) => ak(baseName(n))))
  const haveList = [...have]
  let hit = 0
  for (const f of known) {
    const k = ak(f.name)
    if (have.has(k)) { hit++; continue }
    const pre = k.slice(0, 16)
    if (pre.length >= 10 && haveList.some((h) => h.includes(pre))) hit++
  }
  return hit / known.length
}

/** Best project with at least 80 % of its names present, else null. */
export function matchProject(names: string[]): ProjectId | null {
  let best: ProjectId | null = null
  let bestC = 0
  for (const id of Object.keys(KNOWN) as ProjectId[]) {
    const c = coverage(names, KNOWN[id])
    if (c >= 0.8 && c > bestC) { best = id; bestC = c }
  }
  return best
}

// ---------- reading a drop ----------

interface FsEntry { isFile: boolean; isDirectory: boolean; name: string; fullPath: string }
interface FsFile extends FsEntry { file(ok: (f: File) => void, err?: (e: unknown) => void): void }
interface FsDir extends FsEntry { createReader(): { readEntries(ok: (e: FsEntry[]) => void, err?: (e: unknown) => void): void } }

async function walk(entry: FsEntry, out: Picked[]): Promise<void> {
  if (entry.isFile) {
    const f = await new Promise<File | null>((res) => (entry as FsFile).file(res, () => res(null)))
    if (f) out.push({ name: f.name, path: entry.fullPath.replace(/^\//, ''), size: f.size })
    return
  }
  if (entry.isDirectory) {
    const reader = (entry as FsDir).createReader()
    // readEntries returns batches (Chrome: 100 at a time) until an empty batch.
    for (;;) {
      const batch = await new Promise<FsEntry[]>((res) => reader.readEntries(res, () => res([])))
      if (!batch.length) break
      for (const e of batch) await walk(e, out)
    }
  }
}

export interface DropResult { files: Picked[]; folder: string; zip?: string }

/** Folder drops via webkitGetAsEntry (recursive), plain file drops, and zip files (names read from the central directory). */
export async function filesFromDrop(dt: DataTransfer): Promise<DropResult> {
  const out: Picked[] = []
  const roots: string[] = []
  const entries: FsEntry[] = []
  const loose: File[] = []
  const all = Array.from(dt.files ?? []) // read now: the list is emptied once the drop event ends
  for (const item of Array.from(dt.items ?? [])) {
    if (item.kind !== 'file') continue
    const e = (item as DataTransferItem & { webkitGetAsEntry?: () => FsEntry | null }).webkitGetAsEntry?.()
    if (e) entries.push(e)
    else { const f = item.getAsFile(); if (f) loose.push(f) }
  }
  if (!entries.length && !loose.length) loose.push(...all)
  for (const e of entries) { if (e.isDirectory) roots.push(e.name); await walk(e, out) }
  for (const f of loose) out.push({ name: f.name, path: f.name, size: f.size })
  return finish(out, roots[0] ?? '', all)
}

export async function filesFromInput(list: FileList | null): Promise<DropResult> {
  const files = Array.from(list ?? [])
  const out: Picked[] = files.map((f) => ({ name: f.name, path: (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name, size: f.size }))
  const root = out.find((f) => f.path.includes('/'))?.path.split('/')[0] ?? ''
  return finish(out, root, files)
}

async function finish(raw: Picked[], folder: string, list: File[]): Promise<DropResult> {
  const files = raw.filter((f) => !hidden(f.path))
  // A single zip: list its contents instead.
  if (files.length === 1 && /\.zip$/i.test(files[0].name)) {
    const zf = list.find((f) => f.name === files[0].name)
    if (zf) {
      const names = await zipNames(zf).catch(() => [] as Picked[])
      const inner = names.filter((f) => !hidden(f.path))
      if (inner.length) {
        const top = inner.every((f) => f.path.includes('/')) ? inner[0].path.split('/')[0] : ''
        const allSame = top && inner.every((f) => f.path.split('/')[0] === top)
        return { files: inner, folder: (allSame ? top : '') || zf.name.replace(/\.zip$/i, ''), zip: zf.name }
      }
    }
  }
  return { files, folder }
}

/** File names and sizes from a zip's central directory. No decompression needed. */
export async function zipNames(file: Blob): Promise<Picked[]> {
  const tailLen = Math.min(file.size, 65557)
  const tail = new DataView(await file.slice(file.size - tailLen).arrayBuffer())
  let eocd = -1
  for (let i = tailLen - 22; i >= 0; i--) if (tail.getUint32(i, true) === 0x06054b50) { eocd = i; break }
  if (eocd < 0) return []
  const count = tail.getUint16(eocd + 10, true)
  const size = tail.getUint32(eocd + 12, true)
  const offset = tail.getUint32(eocd + 16, true)
  const cd = new DataView(await file.slice(offset, offset + size).arrayBuffer())
  const out: Picked[] = []
  const utf8 = new TextDecoder('utf-8')
  const cp437 = (b: Uint8Array) => Array.from(b, (c) => (c < 128 ? String.fromCharCode(c) : CP437_HI[c - 128])).join('')
  let p = 0
  for (let i = 0; i < count && p + 46 <= cd.byteLength; i++) {
    if (cd.getUint32(p, true) !== 0x02014b50) break
    const flags = cd.getUint16(p + 8, true)
    const usize = cd.getUint32(p + 24, true)
    const nl = cd.getUint16(p + 28, true), xl = cd.getUint16(p + 30, true), cl = cd.getUint16(p + 32, true)
    const bytes = new Uint8Array(cd.buffer, cd.byteOffset + p + 46, nl)
    const path = flags & 0x800 ? utf8.decode(bytes) : cp437(bytes)
    if (!path.endsWith('/')) out.push({ name: baseName(path), path, size: usize })
    p += 46 + nl + xl + cl
  }
  return out
}
const CP437_HI = 'ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜ¢£¥₧ƒáíóúñÑªº¿⌐¬½¼¡«»░▒▓│┤╡╢╖╕╣║╗╝╜╛┐└┴┬├─┼╞╟╚╔╩╦╠═╬╧╨╤╥╙╘╒╓╫╪┘┌█▄▌▐▀αßΓπΣσµτΦΘΩδ∞φε∩≡±≥≤⌠⌡÷≈°∙·√ⁿ²■ '

// ---------- pending upload ----------

export interface Pending {
  files: Picked[]
  folder: string
  zip?: string
  match: ProjectId | null
  at: string
  /** What the estimator wrote on the start page, shown above the reading. */
  prompt?: string
}
interface UploadStore {
  pending: Pending | null
  setPending(p: Pending | null): void
}
export const useUpload = create<UploadStore>()(persist((set) => ({
  pending: null,
  setPending: (pending) => set({ pending }),
}), { name: 'estim:upload', storage: createJSONStorage(() => sessionStorage) }))

export async function acceptDrop(r: DropResult): Promise<Pending | null> {
  if (!r.files.length) return null
  const p: Pending = { files: r.files, folder: r.folder, zip: r.zip, match: matchProject(r.files.map((f) => f.path)), at: new Date().toISOString() }
  useUpload.getState().setPending(p)
  return p
}

/** The start page sent without files: the sample project's own folder, as in the reference design. */
export function samplePending(id: ProjectId, folder: string): Pending {
  const files = KNOWN[id].map((f) => ({ name: f.name, path: f.folder ? `${folder}/${f.folder}/${f.name}` : `${folder}/${f.name}`, size: 0 }))
  return { files, folder, zip: `${folder}.zip`, match: id, at: new Date().toISOString() }
}

// ---------- display helpers ----------

export function extKind(name: string): { kind: string; icon: 'doc' | 'drw' | 'lst' } {
  const x = (name.split('.').pop() ?? '').toLowerCase()
  if (x === 'pdf') return { kind: 'PDF', icon: 'doc' }
  if (x === 'docx' || x === 'doc') return { kind: 'Word', icon: 'doc' }
  if (x === 'xlsx' || x === 'xls' || x === 'csv') return { kind: 'Excel', icon: 'lst' }
  if (x === 'dwg' || x === 'dxf' || x === 'ifc') return { kind: 'Ritning', icon: 'drw' }
  if (x === 'zip') return { kind: 'ZIP', icon: 'doc' }
  if (/^(jpe?g|png|tiff?|heic)$/.test(x)) return { kind: 'Bild', icon: 'doc' }
  return { kind: x ? x.toUpperCase() : 'Fil', icon: 'doc' }
}

/** Drawing-like names (E-63-01-1100.pdf, A-40-1-101.pdf) get the drawing icon. */
export function iconFor(name: string): 'doc' | 'drw' | 'lst' {
  const k = extKind(name)
  return k.icon === 'doc' && k.kind === 'PDF' && /^[A-Z]{1,2}-\d/.test(name) ? 'drw' : k.icon
}

export function fmtSize(b: number): string {
  if (b >= 1e6) return (Math.round(b / 1e5) / 10).toString().replace('.', ',') + ' MB'
  if (b >= 1e3) return Math.max(1, Math.round(b / 1e3)) + ' kB'
  return b + ' B'
}

export const pagesWord = (n: number) => `${n} ${n === 1 ? 'sida' : 'sidor'}`
export const filesWord = (n: number) => `${n} ${n === 1 ? 'fil' : 'filer'}`

/** Upload rows for a matched project. Kolven folds the A-set into one row. */
export interface UpRow { key: string; name: string; typ: string; icon: 'doc' | 'drw' | 'lst' | 'grp'; pages: number; files: number }
export function matchedRows(id: ProjectId, picked: Picked[]): UpRow[] {
  const known = KNOWN[id]
  const byAk = new Map(known.map((f) => [ak(f.name), f]))
  const folderOf = (p: Picked) => byAk.get(ak(p.name))?.folder ?? (p.path.includes('/') ? p.path.split('/').slice(1, -1).join('/') : '')
  const entries = picked.map((p) => ({ p, f: byAk.get(ak(p.name)), folder: folderOf(p) }))
    .sort((a, b) => (a.folder === b.folder ? 0 : !a.folder ? -1 : !b.folder ? 1 : a.folder.localeCompare(b.folder, 'sv')) || a.p.name.localeCompare(b.p.name, 'sv', { numeric: true }))
  const rows: UpRow[] = []
  const fold = id === 'kolven'
  const aSet = fold ? entries.filter((e) => e.folder === 'A') : []
  let grouped = false
  for (const e of entries) {
    if (fold && e.folder === 'A') {
      if (!grouped) {
        grouped = true
        const pages = aSet.reduce((a, x) => a + (x.f?.pages ?? 0), 0)
        rows.push({ key: 'grp-A', name: `A-ritningar · ${filesWord(aSet.length)}`, typ: `PDF · ${pagesWord(pages)}`, icon: 'grp', pages, files: aSet.length })
      }
      continue
    }
    const { kind, icon } = extKind(e.p.name)
    const pages = e.f?.pages ?? 0
    const drawing = /^[A-Z]{1,2}-\d/.test(e.p.name) && kind === 'PDF' && pages === 1
    const typ = kind === 'Excel' ? 'Excel' : drawing ? 'Ritning · 1 sida' : pages ? `${kind} · ${pagesWord(pages)}` : `${kind} · ${fmtSize(e.p.size)}`
    rows.push({ key: e.p.path, name: e.p.name, typ, icon: drawing ? 'drw' : icon, pages, files: 1 })
  }
  return rows
}

export function totals(id: ProjectId | null, picked: Picked[]) {
  const files = picked.length
  if (!id) return { files, pages: 0, lists: picked.filter((p) => extKind(p.name).kind === 'Excel').length }
  const byAk = new Map(KNOWN[id].map((f) => [ak(f.name), f]))
  let pages = 0, lists = 0
  for (const p of picked) {
    if (extKind(p.name).kind === 'Excel') { lists++; continue }
    pages += byAk.get(ak(p.name))?.pages ?? 0
  }
  return { files, pages, lists }
}

/** "A 81 · EL 15 · Övriga handlingar 5 · AF 1" style grouping by sub folder. */
export function folderGroups(id: ProjectId, picked: Picked[]): { label: string; n: number }[] {
  const byAk = new Map(KNOWN[id].map((f) => [ak(f.name), f]))
  const m = new Map<string, number>()
  for (const p of picked) {
    const f = byAk.get(ak(p.name))
    const g = f?.folder || (f?.doc === 'af' ? 'AF' : 'Huvudmapp')
    m.set(g, (m.get(g) ?? 0) + 1)
  }
  return [...m.entries()].sort((a, b) => b[1] - a[1]).map(([label, n]) => ({ label, n }))
}
