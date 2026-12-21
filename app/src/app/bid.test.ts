// bun test src/app/bid.test.ts
// @ts-ignore bun:test types are not installed for the app tsconfig
import { afterEach, expect, test } from 'bun:test'
import { DIALOG, STATUS, TABS, amountOf, bidMeta, bidStatus, bidStep, inTab, kronor, markedAs, readingStep, saveBid, type Bid, type BidStatus } from './bid'
import { useReadings } from './readings'
import { fmtDate, parseDate } from '../lib/format'

const real = { fetch: globalThis.fetch, document: globalThis.document }
afterEach(() => { Object.assign(globalThis, real); useReadings.setState({ bids: {} }) })

/** What the estimator reads, with the app's non-breaking spaces as plain ones. */
const seen = (t: string | null) => t && t.replaceAll('\u00a0', ' ').replaceAll('\u202f', ' ')
const bid = (b: Partial<Bid> & Pick<Bid, 'status'>): Bid => ({ amount: null, day: null, reason: null, note: null, ...b })

test('a tender with no status set is Ny until its reading has a result, and Räknas after (D18)', () => {
  expect(STATUS[bidStatus(null, false)].word).toBe('Ny')
  expect(STATUS[bidStatus(undefined, true)].word).toBe('Räknas')
  expect(STATUS[bidStatus(bid({ status: 'new' }), true)].word).toBe('Ny')
  expect(STATUS[bidStatus(bid({ status: 'won' }), false)].word).toBe('Vunnen')
})

test('Nästa steg names the reading while there is no result, and nothing once it has finished', () => {
  expect(readingStep('queued')?.text).toBe('Läser')
  expect(readingStep('verifying')?.text).toBe('Läser')
  expect(readingStep('reading')?.text).toBe('Läser')
  expect(readingStep('cancelled')?.text).toBe('Läsningen är stoppad')
  expect(readingStep('failed')?.text).toBe('Läsningen stannade')
  expect(readingStep('down')?.text).toBe('Läsningen stannade')
  expect(readingStep('done')).toBeNull()
})

test('Nästa steg of a bid that is no longer live: waiting for word, else the reason, the note or the status', () => {
  expect(bidStep(bid({ status: 'submitted', amount: 7826738, day: '2026-12-21' }))?.text).toBe('Väntar besked')
  expect(bidStep(bid({ status: 'lost', reason: 'price', note: 'sex procent över' }))?.text).toBe('Pris')
  expect(bidStep(bid({ status: 'declined', note: 'Ingen kapacitet v. 2–8' }))?.text).toBe('Ingen kapacitet v. 2–8')
  expect(bidStep(bid({ status: 'lost' }))?.text).toBe('Förlorat')
  expect(bidStep(bid({ status: 'declined' }))?.text).toBe('Avstått')
  expect(bidStep(bid({ status: 'won', amount: 1, day: '2026-12-21' }))).toBeNull()
})

test('the line after the status pill gives the day and sum of a sent bid, the day of a won one, the reason of a lost one', () => {
  expect(seen(bidMeta(bid({ status: 'submitted', amount: 7826738, day: '2026-12-21' })))).toBe('Inskickat 21 dec 2026 · 7 826 738 kr')
  expect(bidMeta(bid({ status: 'submitted', day: '2026-12-21' }))).toBe('Inskickat 21 dec 2026')
  expect(bidMeta(bid({ status: 'won', amount: 5, day: '2026-12-01' }))).toBe('Vunnet 1 dec 2026')
  expect(bidMeta(bid({ status: 'declined', reason: 'capacity' }))).toBe('Ingen kapacitet')
  expect(bidMeta(bid({ status: 'calculating' }))).toBeNull()
  expect(bidMeta(null)).toBeNull()
})

test('each filter pill counts the statuses it holds, and Alla counts every row', () => {
  const rows: BidStatus[] = ['new', 'calculating', 'calculating', 'submitted', 'won', 'won', 'lost', 'declined']
  expect(Object.fromEntries(TABS.map((t) => [t.label, rows.filter((s) => inTab(t.key, s)).length])))
    .toEqual({ Alla: 8, Pågående: 3, Inskickade: 1, Vunna: 2, Arkiv: 2 })
})

test('Belopp is the typed sum in whole kronor, else a dash', () => {
  expect(kronor('7 826 738')).toBe(7826738)
  expect(kronor('3 310 000 kr')).toBe(3310000)
  expect(kronor('7\u00a0826\u00a0738')).toBe(7826738)
  expect(kronor('  ')).toBeNull()
  expect(kronor('999 999 999 999')).toBe(999999999999)
  // öre, another unit or a sum past the API's limit is refused rather than read as more kronor
  for (const wrong of ['7 826 738,50', '3 310 000,00 kr', '7.826.738', '1 000 000 000 000', '12 tkr', '-5'])
    expect(kronor(wrong)).toBeUndefined()
  expect(seen(amountOf(bid({ status: 'submitted', amount: kronor('7 826 738') })))).toBe('7 826 738 kr')
  expect(amountOf(bid({ status: 'calculating' }))).toBe('–')
  expect(amountOf(undefined)).toBe('–')
})

test('the dialog reads a date as the app writes it, and refuses one that is no day', () => {
  expect(parseDate(fmtDate('2026-12-21'))).toBe('2026-12-21')
  expect(parseDate(' 1 Mar 2027 ')).toBe('2027-03-01')
  expect(parseDate('')).toBeNull()
  for (const wrong of ['31 feb 2026', '21 december 2026', '2026-12-21', '21 dec', '1.5 dec 2026', '21 dec 26'])
    expect(parseDate(wrong)).toBeUndefined()
})

test('a status the API did not store leaves the one before standing and says so; one it stored stands with its line', async () => {
  const shown: string[] = []
  // toast() keeps one box for the whole run, so each toast is read as its text is set, never through the box.
  const element = () => ({ style: {}, dataset: {}, setAttribute() {}, replaceChildren() {}, append() {}, remove() {}, set textContent(text: string) { shown.push(text) } })
  Object.assign(globalThis, { document: { createElement: element, body: { appendChild() {} } } })
  const answer = (reply: () => Response) => { globalThis.fetch = (async () => reply()) as unknown as typeof fetch }
  const before = bid({ status: 'submitted', amount: 7826738, day: '2026-12-21' })
  useReadings.setState({ bids: { x: before } })
  const refusals = [() => Response.json({ error: 'refused' }, { status: 400 }), () => new Response(null, { status: 403 }), () => { throw new TypeError('offline') }, () => new Response('<html>')]
  for (const reply of refusals) {
    answer(reply)
    expect(await saveBid('x', bid({ status: 'calculating' }), markedAs('Brf Lönnen', 'calculating'))).toBe(false)
    expect(await saveBid('x', bid({ status: 'won', day: '2026-12-22' }), DIALOG.won.saved('Brf Lönnen'))).toBe(false)
  }
  expect({ bids: useReadings.getState().bids, shown }).toEqual({ bids: { x: before }, shown: Array(8).fill('Statusen är inte sparad.') })
  const won = bid({ status: 'won', day: '2026-12-22' })
  answer(() => Response.json(won))
  expect(await saveBid('x', won, DIALOG.won.saved('Brf Lönnen'))).toBe(true)
  expect({ bids: useReadings.getState().bids, shown: shown.at(-1) }).toEqual({ bids: { x: won }, shown: DIALOG.won.saved('Brf Lönnen') })
})
