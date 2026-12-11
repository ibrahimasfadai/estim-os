// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import { KRAV_ST } from '../../Kallpanel/ContextCard'
import { KR_ST } from './kr-status'
import { KRAV_L } from './ov-read'

// A row that no post has to take is most often a contract term, and those can cost money.
test('Översikt and the source card name a row judged by itself as Leveranskrav does', () => {
  expect(KRAV_L.info).toBe(KR_ST.info.toLowerCase())
  expect(KRAV_ST.info).toBe(KR_ST.info)
})

test('Leveranskrav says such a row is judged by itself, not that it costs nothing', () => {
  expect(KR_ST.info).toBe('Bedöms för sig')
})
