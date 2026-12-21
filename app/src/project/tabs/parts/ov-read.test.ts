// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { KR_ST } from './kr-status'

// A row that no post has to take is most often a contract term, and those can cost money.
test('Leveranskrav says such a row has no post of its own, not that it costs nothing', () => {
  expect(KR_ST.info).toBe('Ingen egen post')
})
