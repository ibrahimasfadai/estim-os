// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, test } from 'bun:test'
import type { ProjectBundle } from '../types/bundle'
import { sameName } from '../lib/format'
import { namedBundle } from './data'

test('a bundle arriving before the upload name does not make the slug the deletion confirmation', () => {
  const id = 'brf-lonnen-2'
  const saved = { meta: { id } } as ProjectBundle
  expect(namedBundle(saved).meta.name).toBe(id)
  expect(namedBundle(saved, '  ').meta.name).toBe(id)
  const display = namedBundle(saved, '  Brf Lönnen  ')
  expect(display.meta.name.toUpperCase()).toBe('BRF LÖNNEN')
  expect(sameName(id, display.meta.name)).toBe(false)
  expect(sameName('Brf Lönnen', display.meta.name)).toBe(true)
  expect(saved.meta.name).toBeUndefined()
  expect(namedBundle(display, 'Andra namnet')).toBe(display)
})
