// bun test src/viewers/data.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import { getJson } from './data'

const real = globalThis.fetch
afterEach(() => { globalThis.fetch = real })

test('a file the server does not have is the value given for it, and a failed fetch is null', async () => {
  const status: Record<string, number> = { '/b/x/here.json': 200, '/b/x/old.json': 404, '/b/x/down.json': 500 }
  globalThis.fetch = (async (url: string) => {
    if (!(url in status)) throw new TypeError('no answer')
    return new Response(status[url] === 200 ? '{"D1": {}}' : 'nej', { status: status[url] })
  }) as typeof fetch
  const missing = {}
  const got = await Promise.all(['here', 'old', 'down', 'gone'].map((f) => getJson(`/b/x/${f}.json`, missing)))
  expect(got).toEqual([{ D1: {} }, {}, null, null])
  expect(got[1]).toBe(missing)
  status['/b/x/none.json'] = 404
  expect(await getJson('/b/x/none.json')).toBeNull()
})
