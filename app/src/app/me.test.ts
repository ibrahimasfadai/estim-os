// bun test src/app/me.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { backTo } from './me'

test('after log-in the person goes back to a page of this site, and nowhere else', () => {
  expect(backTo('?till=%2Fp%2Fbrf-lonnen%2Fkrav%3Fsel%3Dk%3AK1')).toBe('/p/brf-lonnen/krav?sel=k:K1')
  for (const away of ['?till=https%3A%2F%2Fevil.example', '?till=%2F%2Fevil.example', '?till=%2F%5Cevil.example', '?till=javascript%3Aalert(1)', '?till=', ''])
    expect(backTo(away)).toBe('/')
})
