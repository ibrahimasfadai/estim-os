// bun test src/projects/index.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import { REFUSED, api, bindSession } from '.'

const real = { fetch: globalThis.fetch, location: globalThis.location, document: globalThis.document, sessionStorage: globalThis.sessionStorage }
afterEach(() => Object.assign(globalThis, real))

test('a project the server refuses to show sends the tab to the list, which says so; a refused change, upload or invite moves without it; a refused page of an open project stays (D62)', async () => {
  const seen: string[] = []
  Object.assign(globalThis, {
    fetch: async () => new Response(null, { status: 403 }),
    location: { pathname: '/p/x/oversikt', replace: (to: string) => seen.push(to) },
    document: { title: '', body: { hidden: false } },
    sessionStorage: { setItem: (key: string) => seen.push(key) },
  })
  bindSession('tab', () => {})
  await api('/api/projects/x')
  await api('/b/x/manifest.json')
  await api('/api/projects/x', { method: 'DELETE' })
  await api('/api/projects/x/changes', { method: 'POST' })
  await api('/api/projects/x/uploads/u', undefined, '/nytt?avslutad')
  await api('/api/firms/f/members')
  await api('/b/x/pages/D1-1.webp', undefined, null)
  expect(seen).toEqual([REFUSED, '/projekt', REFUSED, '/projekt', '/projekt', '/projekt', '/nytt?avslutad', '/projekt'])
})
