// bun test src/app/upload.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { filesFromDrop, filesFromInput } from './upload'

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
