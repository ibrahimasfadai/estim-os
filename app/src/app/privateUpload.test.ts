// bun test src/app/privateUpload.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import { lacks, open, percent, progressOf, seal, send, type Sending, type Upload } from './privateUpload'
import type { Drop } from './upload'

const CHUNK = 4 << 20
const real = globalThis.fetch
afterEach(() => { globalThis.fetch = real })

/** The server answers each request with the next answer: a status and body, or null for no answer at all. The
 * requests as method, path and part. */
function server(answers: ({ status: number; body?: object } | null)[]) {
  const asked: string[] = []
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const part = new Headers(init?.headers).get('X-Estim-Part')
    asked.push(`${init?.method ?? 'GET'} /api/${url.split('/api/')[1]}${part === null ? '' : ` ${part}`}`)
    const answer = answers.shift()
    if (!answer) throw new TypeError('no answer')
    return new Response(answer.body ? JSON.stringify(answer.body) : null, { status: answer.status })
  }) as unknown as typeof fetch
  return asked
}

const file = (name: string, size: number) => ({ path: name, file: new File([new Uint8Array(size)], name) })
const upload = (accepted: number[]): Upload => ({
  tender: 't1', firm: 'f1', name: 'Brf Lönnen', run_id: null, state: 'open',
  files: [
    { path: 'Beskrivning.pdf', size: 10, digests: ['a'], version: 'v1', accepted: accepted[0] },
    { path: 'Ritningar/Plan 1.pdf', size: CHUNK + 1, digests: ['b', 'c'], version: 'v2', accepted: accepted[1] },
  ],
})
const drop: Drop = { name: 'Brf Lönnen', files: [file('Beskrivning.pdf', 10), file('Ritningar/Plan 1.pdf', CHUNK + 1)] }

test('a pick to finish an upload is named by the files it lacks, then by a file whose size changed', () => {
  expect(lacks(upload([1, 0]), { name: 'x', files: [] })).toBe('Saknas: Plan 1.pdf')
  expect(lacks(upload([0, 1]), { name: 'x', files: [] })).toBe('Saknas: Beskrivning.pdf, Plan 1.pdf')
  expect(lacks(upload([1, 0]), { name: 'x', files: [file('Ritningar/Plan 1.pdf', 5)] })).toBe('Plan 1.pdf har ändrats.')
  expect(lacks(upload([1, 0]), drop)).toBeNull()
  expect(lacks(upload([1, 2]), { name: 'x', files: [] })).toBeNull()
})

test('a send stores only the parts the server lacks, and the percent reaches 100 only when all are stored', async () => {
  const asked = server([{ status: 204 }])
  const seen: Sending[] = []
  await send(upload([1, 1]), drop, new AbortController().signal, (s) => seen.push(s))
  expect(asked).toEqual(['PUT /api/projects/t1/upload 1'])
  expect(seen.map(percent)).toEqual([99, 100])
  expect(percent({ files: progressOf(upload([0, 0])), at: 0 })).toBe(0)
})

test('a part the server finds unlike its hash, or the browser cannot read, names its file; a lost answer is not a refusal', async () => {
  server([{ status: 400 }])
  await expect(send(upload([1, 0]), drop, new AbortController().signal, () => {})).rejects.toThrow('Plan 1.pdf har ändrats.')
  server([null])
  await expect(send(upload([1, 0]), drop, new AbortController().signal, () => {})).rejects.toThrow(TypeError)
  const unread = { path: 'Ritningar/Plan 1.pdf', file: { size: CHUNK + 1, slice: () => ({ arrayBuffer: () => Promise.reject(new DOMException('changed', 'NotReadableError')) }) } as unknown as File }
  const asked = server([])
  await expect(send(upload([1, 0]), { name: 'x', files: [drop.files[0], unread] }, new AbortController().signal, () => {})).rejects.toThrow('Plan 1.pdf kunde inte läsas.')
  expect(asked).toEqual([])
})

test('the seal starts the reading; with no receipt the readback decides, and a refused seal says so', async () => {
  const signal = new AbortController().signal
  server([{ status: 200, body: { tender: 't1', state: 'queued', run_id: 'r1' } }])
  expect(await seal(upload([1, 2]), signal)).toBe('r1')
  server([null, { status: 200, body: { tender: 't1', state: 'reading', run_id: 'r2' } }])
  expect(await seal(upload([1, 2]), signal)).toBe('r2')
  const asked = server([null, { status: 200, body: { tender: 't1', state: 'open', run_id: null } }])
  expect(await seal(upload([1, 2]), signal)).toBeNull()
  expect(asked).toEqual(['POST /api/projects/t1/upload/seal', 'GET /api/projects/t1/upload'])
  server([{ status: 409 }])
  await expect(seal(upload([1, 2]), signal)).rejects.toThrow('Uppladdningen kunde inte slutföras.')
})

test('an upload is refused before anything is sent when a file is empty or twice, or the tender is over 4 GB', async () => {
  const asked = server([])
  const signal = new AbortController().signal
  const go = (files: Drop['files']) => open('f1', 'ticket', { name: 'x', files }, signal)
  await expect(go([file('a/Tom.pdf', 0)])).rejects.toThrow('Tom.pdf är tom.')
  await expect(go([file('a/Två.pdf', 1), file('a/Två.pdf', 1)])).rejects.toThrow('Två.pdf finns två gånger.')
  const big = { path: 'Stor.zip', file: { size: 4 * 2 ** 30 + 1 } as File }
  await expect(go([big])).rejects.toThrow('Underlaget är över 4 GB.')
  expect(asked).toEqual([])
})

test('the server refusing an upload says why: too large, files it cannot take, gone, or else not finished', async () => {
  const signal = new AbortController().signal
  const go = () => open('f1', 'ticket', { name: 'x', files: [file('a.pdf', 3)] }, signal)
  for (const [status, line] of [[413, 'Underlaget är över 4 GB.'], [400, 'Filerna kunde inte tas emot.'], [404, 'Uppladdningen har gått ut.'],
    [410, 'Uppladdningen har gått ut.'], [409, 'Uppladdningen kunde inte slutföras.']] as const) {
    server([{ status }])
    await expect(go(), String(status)).rejects.toThrow(line)
  }
})
