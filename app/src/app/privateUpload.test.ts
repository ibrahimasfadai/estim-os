// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import { Rejected, resume, submit, type Submission } from './privateUpload'

const real = globalThis.fetch
afterEach(() => { globalThis.fetch = real })

const item: Submission = { firm: 'a', tender: 't', name: 'Test', state: 'open', run_id: null }
const first = { path: 'A.pdf', size: 10, version: 'a', digests: ['x'], accepted: 1 }
const last = { path: 'B.pdf', size: (4 << 20) + 1, version: 'b', digests: ['y', 'z'], accepted: 2 }
const complete = { ...item, files: [first, last] }

function answer(body: unknown, status = 200) {
  const calls: string[] = []
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    calls.push(init.method + ' ' + url.split('/upload/').pop())
    return Response.json(body, { status })
  }) as unknown as typeof fetch
  return calls
}

test('only every accepted part makes an open upload ready, even when the last part is tiny', async () => {
  const signal = new AbortController().signal
  for (const files of [[first, { ...last, accepted: 1 }], [{ ...first, accepted: 0 }, last]]) {
    const calls = answer({ ...item, files })
    expect((await resume(item, signal)).ready).toBeUndefined()
    expect((await resume(item, signal, ['a', 'b'])).ready).toBeUndefined()
    expect(calls).toEqual(['POST resume', 'POST resume'])
  }
  const calls = answer(complete)
  expect((await resume(item, signal)).ready).toEqual({ versions: ['a', 'b'], paths: ['A.pdf', 'B.pdf'] })
  expect(calls).toEqual(['POST resume'])
})

test('a stale confirmation cannot submit another upload, changed versions or an invalid part count', async () => {
  for (const change of [{ tender: 'other' }, { firm: 'other' }, { run_id: 'started' }, { files: [] },
    { files: [first, { ...last, version: 'different' }] }, { files: [first, { ...last, accepted: 3 }] },
    { files: [first, { ...last, digests: [], accepted: 0 }] }]) {
    const calls = answer({ ...complete, ...change })
    await expect(resume(item, new AbortController().signal, ['a', 'b'])).rejects.toBeInstanceOf(Rejected)
    expect(calls).toEqual(['POST resume'])
  }
})

test('another desktop submitted or cancelled, or access ended while the button was visible', async () => {
  const signal = new AbortController().signal
  const calls = answer({ ...complete, state: 'queued', run_id: 'job' })
  expect(await resume(item, signal, ['a', 'b'])).toEqual({ ...item, state: 'queued', run_id: 'job' })
  expect(calls).toEqual(['POST resume'])
  for (const status of [403, 404, 410]) {
    const denied = answer({}, status)
    await expect(resume(item, signal, ['a', 'b'])).rejects.toBeInstanceOf(Rejected)
    expect(denied).toEqual(['POST resume'])
  }
})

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
