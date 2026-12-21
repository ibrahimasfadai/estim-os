// bun test src/app/me.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { backTo, unsaved, useMe } from './me'
import { bindSession } from '../projects'
import { useSync } from '../state/sync'

const SITE = 'http://127.0.0.1:8787'

test('after log-in the person goes back to the page they asked for', () => {
  expect(backTo('?till=%2Fp%2Fbrf-lonnen%2Fkrav%3Fsel%3Dk%3AK1', SITE)).toBe('/p/brf-lonnen/krav?sel=k:K1')
  expect(backTo('?till=/p/brf-lonnen%23K1', SITE)).toBe('/p/brf-lonnen#K1')
  expect(backTo(`?till=${encodeURIComponent(`${SITE}/projekt`)}`, SITE)).toBe('/projekt')
  expect(backTo('', SITE)).toBe('/')
})

test('a link to log in never sends the person to another site', () => {
  // a browser drops tab and newline from an address and reads \ as /, so each of these is another site
  expect(backTo('?till=/%09/evil.example', SITE)).toBe('/')
  const away = ['/\t/evil.example/x', '/\n/evil.example', '/\r/evil.example', '\t//evil.example', '\\\\evil.example',
    '/\\evil.example', '//evil.example', 'https://evil.example', 'javascript:alert(1)', 'http://127.0.0.1:1/', 'http://[', '']
  for (const to of away) expect(backTo(`?till=${encodeURIComponent(to)}`, SITE), JSON.stringify(to)).toBe('/')
})

test('log-out counts the changes a private session would lose, a quantity being typed included', async () => {
  expect(await unsaved()).toBe(0)
  bindSession('s1', () => {})
  expect(await unsaved()).toBe(0)
  useSync.setState({ outbox: [{ slug: 'brf-lonnen', by: 'someone-else', change: { id: 'c1' } }] as never })
  useMe.setState({ draft: { slug: 'brf-lonnen', run: 'r1', nr: '1.1', value: '12', revision: 'v1' } })
  expect(await unsaved()).toBe(2)
})
