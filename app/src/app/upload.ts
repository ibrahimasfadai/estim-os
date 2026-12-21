// Owner: U1. A dropped folder, zip or set of files as the tender to upload: each file with its path in the tender
// folder, and the name and slug the new project gets. A zip goes as it is; the pipeline unpacks it.

export const baseName = (p: string) => p.split('/').pop() ?? p
const KINDS: Record<string, string> = { pdf: 'PDF', doc: 'Word', docx: 'Word', xls: 'Excel', xlsx: 'Excel', csv: 'Excel', dwg: 'Ritning', zip: 'ZIP' }
export const kindOf = (p: string) => KINDS[p.split('.').pop()?.toLowerCase() ?? ''] ?? 'Fil'
const hidden = (p: string) => p.split('/').some((s) => s.startsWith('.') || s === '__MACOSX') || /^(thumbs\.db|desktop\.ini)$/i.test(baseName(p))

export interface Picked { path: string; file: File }
/** The files of a drop, each at its path inside the tender folder, and the name the estimator knows the tender by. */
export interface Drop { files: Picked[]; name: string }

interface FsEntry { isFile: boolean; isDirectory: boolean; name: string; fullPath: string }
interface FsFile extends FsEntry { file(ok: (f: File) => void, err?: (e: unknown) => void): void }
interface FsDir extends FsEntry { createReader(): { readEntries(ok: (e: FsEntry[]) => void, err?: (e: unknown) => void): void } }

async function walk(entry: FsEntry, out: Picked[]): Promise<void> {
  if (hidden(entry.fullPath)) return
  if (entry.isFile) {
    const f = await new Promise<File>((res, reject) => (entry as FsFile).file(res, () => reject(new Error('unreadable file'))))
    out.push({ path: entry.fullPath.replace(/^\//, ''), file: f })
    return
  }
  if (entry.isDirectory) {
    const reader = (entry as FsDir).createReader()
    // readEntries returns batches (Chrome: 100 at a time) until an empty batch.
    for (;;) {
      const batch = await new Promise<FsEntry[]>((res, reject) => reader.readEntries(res, () => reject(new Error('unreadable folder'))))
      if (!batch.length) break
      for (const e of batch) await walk(e, out)
    }
  }
}

/** Folder drops via webkitGetAsEntry (recursive), and plain file drops. */
export async function filesFromDrop(dt: DataTransfer): Promise<Drop> {
  const out: Picked[] = []
  const entries: FsEntry[] = []
  const loose: File[] = []
  const all = Array.from(dt.files ?? []) // read now: the list is emptied once the drop event ends
  for (const item of Array.from(dt.items ?? [])) {
    if (item.kind !== 'file') continue
    const e = (item as DataTransferItem & { webkitGetAsEntry?: () => FsEntry | null }).webkitGetAsEntry?.()
    if (e) entries.push(e)
    else {
      const f = item.getAsFile()
      if (!f) throw new Error('unreadable file')
      loose.push(f)
    }
  }
  if (!entries.length && !loose.length) loose.push(...all)
  for (const e of entries) await walk(e, out)
  for (const f of loose) out.push({ path: f.name, file: f })
  return finish(out)
}

/** The folder picker (webkitdirectory) gives each file's path under the chosen folder. */
export function filesFromInput(list: FileList | null): Promise<Drop> {
  return Promise.resolve(finish(Array.from(list ?? [], (f) => ({ path: (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name, file: f }))))
}

/** Hidden system files are left out. One folder is the tender folder: its name names the project, and the paths start
 * inside it. One zip names the project by its own name. */
function finish(raw: Picked[]): Drop {
  const files = raw.filter((f) => !hidden(f.path))
  const top = files[0]?.path.split('/')[0] ?? ''
  if (files.length && files.every((f) => f.path.startsWith(`${top}/`))) {
    return { files: files.map((f) => ({ ...f, path: f.path.slice(top.length + 1) })), name: top }
  }
  const one = files.length === 1 ? files[0].path : ''
  return { files, name: (one.toLowerCase().endsWith('.zip') ? one.slice(0, -4) : '') || 'Nytt projekt' }
}

/** A slug the API takes (1 to 63 of a-z, 0-9 and -) from a project's name, not one of `taken`: the name in plain
 * letters, then -2, -3 ... after it. */
export function slugFor(name: string, taken: ReadonlySet<string>): string {
  const base = name.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 56).replace(/^-+|-+$/g, '') || 'projekt'
  let slug = base
  for (let n = 2; taken.has(slug); n++) slug = `${base}-${n}`
  return slug
}
