// bun test injects describe/test/expect as globals; declared here so the app tsconfig (no bun types) stays clean.
declare const test: (name: string, fn: () => void) => void
declare const expect: (v: unknown) => { toBe(x: unknown): void }
import { sameName } from './format'

test('a project name is matched as a keyboard types it, and nothing else passes', () => {
  expect(sameName('Brf Lönnen - Laddplatser', 'Brf Lönnen — Laddplatser')).toBe(true)
  expect(sameName('  Brf  Lönnen ', 'Brf Lönnen')).toBe(true)
  expect(sameName('brf lönnen', 'Brf Lönnen')).toBe(false)
  expect(sameName('Brf Lönne', 'Brf Lönnen')).toBe(false)
  expect(sameName('Brf Lonnen', 'Brf Lönnen')).toBe(false)
  expect(sameName('', '')).toBe(false)
})
