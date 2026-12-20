// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { submit } from './privateUpload'

test('reject the entire selection before hashing the first file', async () => {
  let reads = 0
  const file = (size: number) => {
    const f = new File(['x'], 'A.pdf')
    Object.defineProperty(f, 'size', { value: size })
    f.slice = () => { reads++; throw new Error('unexpected read') }
    return f
  }
  for (const [path, size, reason] of [['B.pdf', 2 ** 31 + 1, '4 GiB'], ['B.pdf', 0, 'tomma'], ['A.pdf', 1, 'dubbletter']] as const) {
    const files = [{ path: 'A.pdf', file: file(2 ** 31) }, { path, file: file(size) }]
    const selection = { firm: 'a', ticket: 'ticket', drop: { files, name: 'Test' } }
    await expect(submit(selection, new AbortController().signal, () => {}, () => {})).rejects.toThrow(reason)
    expect(reads).toBe(0)
  }
})
