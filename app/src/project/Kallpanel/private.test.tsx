// bun test src/project/Kallpanel/private.test.tsx
// On a private reading the estimator changes quantities alone, and only the cited pages are kept (api/review.py, cited).
// The screens are drawn to HTML with a project of the Ekorren demo, as a run this browser keeps and as a private reading.
// @ts-ignore bun:test types are not installed for the app tsconfig
import { expect, mock, test } from 'bun:test'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import type { ReactNode } from 'react'
import ekorren from '../../projects/ekorren'
import { computeCalc } from '../../lib/calc'
import { emptyProj } from '../../state/store'
import { stepPage } from '../../viewers/pageIndex'
import type { ProjectBundle, Ref } from '../../types/bundle'
import type { Cited, Review } from '../../types/review'
import { Ctx, type ProjectCtx } from '../context'
import { ContextCard } from './ContextCard'
import { Receipt } from '../tabs/parts/ul-pages'
import Underlag from '../tabs/Underlag'

// the drawing viewer reads the browser when it loads; no drawing is drawn here
mock.module('openseadragon', () => ({ default: {} }))
const { SourceViewer } = await import('./SourceViewer')

/** A private reading that cites pages 2 and 5 of El. */
const CITED = [2, 5]
const review = { role: 'editor', sources: CITED.map((p) => ({ d: 'el', p, q: '', line: 0, endLine: 0, name: '', boxes: [], ar: 1.414, ocr: false }) as Cited) } as unknown as Review

function draw(node: ReactNode, b: ProjectBundle, own: Partial<ProjectCtx> = {}) {
  const st = emptyProj()
  const ctx: ProjectCtx = {
    id: 'ekorren' as ProjectCtx['id'], b, m: { id: 'ekorren', docs: {} } as unknown as ProjectCtx['m'], files: null, st, calc: computeCalc(b, st), sym: {}, symCounts: {},
    doc: (d) => b.docs.find((x) => x.id === d), sel: null, select: () => {}, fold: () => {}, target: null, openRef: () => {},
    review: null, edits: 'all', correct: () => {}, reload: async () => {}, saved: async () => {}, ...own,
  }
  return renderToString(<MemoryRouter><Ctx.Provider value={ctx}>{node}</Ctx.Provider></MemoryRouter>)
}
/** The HTML of the element with this test id, up to the next one of its kind. */
const part = (html: string, id: string) => html.slice(html.indexOf(`data-testid="${id}"`), html.indexOf('data-testid="ul-page-', html.indexOf(`data-testid="${id}"`) + 1))

test('a post with no time offers a time estimate only where the time can be changed', () => {
  const p = ekorren.posts.find((x) => x.unit === 'st' && x.t > 0)!
  const b = { ...ekorren, posts: ekorren.posts.map((x) => (x.nr === p.nr ? { ...x, t: 0 } : x)) }
  const card = (own: Partial<ProjectCtx>) => draw(<ContextCard sel={`p:${p.nr}`} shown={null} onPulse={() => {}} sectionRefs={[]} />, b, own)
  expect(card({})).toContain('Lägg till tidsuppskattning')
  expect(card({ review, edits: 'quantity' })).not.toContain('Lägg till tidsuppskattning')
  expect(card({ review, edits: 'quantity' })).toContain('Ej beräknad')
})

test('on a private reading the arrows move between the cited pages, and on a kept run between all pages', () => {
  const at = (p: number, own: Partial<ProjectCtx>) => {
    const shown: Ref = { d: 'el', p }
    const html = draw(<SourceViewer shown={shown} refs={[]} mode="narrow" pulse={false} />, ekorren, own)
    return ['Föregående sida', 'Nästa sida'].map((name) => !new RegExp(`<button[^>]*disabled=""[^>]*aria-label="${name}"`).test(html))
  }
  expect(at(2, { review })).toEqual([false, true])
  expect(at(5, { review })).toEqual([true, false])
  expect(at(5, {})).toEqual([true, true])
  expect([stepPage(CITED, 33, 2, 1), stepPage(CITED, 33, 5, -1), stepPage(CITED, 33, 5, 1)]).toEqual([5, 2, null])
  expect([stepPage(null, 33, 5, 1), stepPage(null, 33, 1, -1)]).toEqual([6, null])
})

test('on a private reading a page row of Underlag opens only a cited page; the others show as text', () => {
  const el = ekorren.docs.find((d) => d.id === 'el')!
  const html = (own: Partial<ProjectCtx>) => draw(<Receipt b={ekorren} docs={[{ d: el, n: 0, h: 0, first: CITED[0] }]} at={null} setAt={() => {}} onOpen={() => {}} onKrav={() => {}} />, ekorren, own)
  const priv = html({ review, edits: 'quantity' })
  expect(part(priv, 'ul-page-el-2')).toContain('<button')
  expect(part(priv, 'ul-page-el-3')).not.toContain('<button')
  expect(part(priv, 'ul-page-el-3')).toContain('s. <!-- -->3')
  expect(part(html({}), 'ul-page-el-3')).toContain('<button')
})

test('on a private reading a document opens at a cited page, and one with none does not open', () => {
  const head = (html: string, d: string) => html.match(new RegExp(`<button[^>]*data-testid="ul-doc-${d}"[^>]*>`))?.[0] ?? ''
  const priv = draw(<Underlag />, ekorren, { review, edits: 'quantity' })
  expect(head(priv, 'el')).not.toContain('disabled')
  expect(head(priv, 'af')).toContain('disabled')
  expect(head(draw(<Underlag />, ekorren), 'af')).not.toContain('disabled')
})
