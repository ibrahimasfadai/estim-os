// bun test src/app/upload.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { filesFromDrop, filesFromInput, slugFor } from './upload'

/** The API's rule for a slug (api/reading.py SLUG). */
const SLUG = /^[a-z0-9][a-z0-9-]{0,62}$/
const none = new Set<string>()

test('a folder name becomes a slug the API takes, whatever its letters', () => {
  expect(slugFor('Brf Lönnen', none)).toBe('brf-lonnen')
  expect(slugFor('Kv. Venus – förfrågningsunderlag 2026/12', none)).toBe('kv-venus-forfragningsunderlag-2026-12')
  expect(slugFor('ÅÄÖ', none)).toBe('aao')
  for (const name of ['___', '', '–', '.hidden', 'Møller & Søn', '-Brf-', 'a'.repeat(300), `${'x'.repeat(55)} y`]) {
    expect(slugFor(name, none)).toMatch(SLUG)
  }
  expect(slugFor('___', none)).toBe('projekt')
})

test('a name that is taken gets the next free number, within the length the API takes', () => {
  expect(slugFor('Brf Lönnen', new Set(['brf-lonnen']))).toBe('brf-lonnen-2')
  expect(slugFor('Brf Lönnen', new Set(['brf-lonnen', 'brf-lonnen-2']))).toBe('brf-lonnen-3')
  const long = 'a'.repeat(300)
  const taken = new Set(Array.from({ length: 120 }, (_, i) => (i ? `${'a'.repeat(56)}-${i + 1}` : 'a'.repeat(56))))
  expect(slugFor(long, taken)).toMatch(SLUG)
  expect(taken.has(slugFor(long, taken))).toBe(false)
})

const chosen = (paths: string[]) => paths.map((p) => Object.defineProperty(new File(['x'], p.split('/').pop()!), 'webkitRelativePath', { value: p })) as unknown as FileList

test('a chosen folder names the project, its files keep their paths inside it, and hidden files stay behind', async () => {
  const d = await filesFromInput(chosen(['Brf Lönnen/Beskrivning.pdf', 'Brf Lönnen/äldre/Beskrivning.pdf', 'Brf Lönnen/.DS_Store', 'Brf Lönnen/__MACOSX/x.pdf']))
  expect(d.name).toBe('Brf Lönnen')
  expect(d.files.map((f) => f.path)).toEqual(['Beskrivning.pdf', 'äldre/Beskrivning.pdf'])
})

test('one zip names the project by its own name and goes as it is; loose files make a new project', async () => {
  const zip = await filesFromInput([new File(['PK'], 'Kv Venus.zip')] as unknown as FileList)
  expect([zip.name, zip.files.map((f) => f.path)]).toEqual(['Kv Venus', ['Kv Venus.zip']])
  const loose = await filesFromInput([new File(['x'], 'AF.pdf'), new File(['x'], 'E-01.pdf')] as unknown as FileList)
  expect([loose.name, loose.files.map((f) => f.path)]).toEqual(['Nytt projekt', ['AF.pdf', 'E-01.pdf']])
})

test('a folder with an unreadable entry cannot become a partial tender', async () => {
  const good = { isFile: true, fullPath: '/good.pdf', file: (ok: (file: File) => void) => ok(new File(['x'], 'good.pdf')) }
  const bad = { isFile: true, fullPath: '/bad.pdf', file: (_: unknown, fail: () => void) => fail() }
  const items = [good, bad].map(entry => ({ kind: 'file', webkitGetAsEntry: () => entry }))
  await expect(filesFromDrop({ items } as unknown as DataTransfer)).rejects.toThrow()
})

test('a hidden folder the browser cannot list, such as .Trashes on a USB stick, does not stop the drop', async () => {
  const batches = (...all: object[][]) => () => ({ readEntries: (ok: (e: object[]) => void) => ok(all.shift() ?? []) })
  const file = { isFile: true, fullPath: '/Brf Lönnen/AF.pdf', file: (ok: (file: File) => void) => ok(new File(['x'], 'AF.pdf')) }
  const trash = { isDirectory: true, fullPath: '/Brf Lönnen/.Trashes', createReader: () => ({ readEntries: (_: unknown, fail: () => void) => fail() }) }
  const folder = { isDirectory: true, fullPath: '/Brf Lönnen', createReader: batches([file, trash]) }
  const d = await filesFromDrop({ items: [{ kind: 'file', webkitGetAsEntry: () => folder }] } as unknown as DataTransfer)
  expect([d.name, d.files.map((f) => f.path)]).toEqual(['Brf Lönnen', ['AF.pdf']])
})
