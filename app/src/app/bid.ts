// A tender's bid status in private mode, as the API keeps it (api/schema.sql, bid_status), and what the list, the
// project header and the sidebar say of it: the statuses of map §Shared vocabulary, §3, §7.2 and §7.3, and for a
// tender being read decision D18's words, which put the reading under Nästa steg and the bid status in the status place.
import { API, api } from '../projects'
import { pending, type Phase } from './reading'
import { useReadings } from './readings'
import { toast } from '../export/download'
import { fmtDate, fmtNum, parseDate } from '../lib/format'

export type BidStatus = 'new' | 'calculating' | 'submitted' | 'won' | 'lost' | 'declined'
/** The status set on a tender. Ny and Räknas have nothing more. The others may have an amount in whole kronor and a day
 * (ISO), which a lost or declined bid keeps from the bid before, else today's day (map §3, §7.3). Only a lost or declined
 * bid has a reason. */
export interface Bid { status: BidStatus; amount: number | null; day: string | null; reason: string | null; note: string | null }
/** A dot and the words beside it. */
export interface Step { text: string; color: string }

/** Each status's word, its line in the status menu and its dot, in the menu's order. Ny's dot is a ring. */
export const STATUS: Record<BidStatus, { word: string; sub: string; color: string; ring?: true }> = {
  new: { word: 'Ny', sub: 'Underlaget har kommit in', color: '#B4B4B4', ring: true },
  calculating: { word: 'Räknas', sub: 'Kalkylen pågår', color: '#D6BFA0' },
  submitted: { word: 'Inskickad', sub: 'Anbudet är lämnat', color: '#8FA3B8' },
  won: { word: 'Vunnen', sub: 'Blir order', color: '#5E8A70' },
  lost: { word: 'Förlorad', sub: 'Någon annan fick jobbet', color: '#D39484' },
  declined: { word: 'Avstått', sub: 'Vi lämnar inget anbud', color: '#B4B4B4' },
}
export const STATUSES = Object.keys(STATUS) as BidStatus[]

/** The list's filter pills, each with the statuses it holds; Alla holds every project. */
export const TABS: { key: string; label: string; holds: BidStatus[] | null }[] = [
  { key: 'all', label: 'Alla', holds: null },
  { key: 'live', label: 'Pågående', holds: ['new', 'calculating'] },
  { key: 'sent', label: 'Inskickade', holds: ['submitted'] },
  { key: 'won', label: 'Vunna', holds: ['won'] },
  { key: 'archive', label: 'Arkiv', holds: ['lost', 'declined'] },
]
export const inTab = (key: string, s: BidStatus) => !!TABS.find((t) => t.key === key)?.holds?.includes(s) || key === 'all'

/** Why a bid was lost or declined: the reason as the API keeps it, and its chip. */
export const REASONS: Record<'lost' | 'declined', Record<string, string>> = {
  lost: { price: 'Pris', time: 'Tid', solution: 'Teknisk lösning', relation: 'Relation', unknown: 'Okänt' },
  declined: { capacity: 'Ingen kapacitet', kind: 'Fel typ av jobb', deadline: 'För kort tid', terms: 'Risk i villkoren' },
}

export type Asked = 'submitted' | 'won' | 'lost' | 'declined'
/** The status dialog of each status the menu asks about first (map §7.3). The Inskickad and Vunnen dialogs have no line
 * under the title: map §7.3's name the group overview and Hantverksdata, which this product has neither of. */
export const DIALOG: Record<Asked, { title: string; sub?: string; sum?: string; why?: string; note: string; save: string; saved: (name: string) => string }> = {
  submitted: { title: 'Markera som inskickat', sum: 'Anbudssumma', note: 'T.ex. förbehåll eller vem ni pratat med', save: 'Spara som inskickat', saved: (n) => `${n} är markerat som inskickat.` },
  won: { title: 'Markera som vunnet', sum: 'Ordervärde', note: 'T.ex. vad som avgjorde', save: 'Spara som vunnet', saved: (n) => `${n} är markerat som vunnet.` },
  lost: { title: 'Markera som förlorat', sub: 'Ett kort varför gör nästa kalkyl bättre.', why: 'Varför förlorade ni?', note: 'T.ex. vinnande pris om ni vet det', save: 'Spara', saved: (n) => `${n} är arkiverat som förlorat.` },
  declined: { title: 'Avstå från att lämna anbud', sub: 'Förfrågan flyttas till arkivet och går att öppna igen.', why: 'Varför avstår ni?', note: 'T.ex. vem som bör tillfrågas nästa gång', save: 'Avstå', saved: (n) => `${n} är arkiverat. Ni lämnar inget anbud.` },
}
export const asked = (s: BidStatus): s is Asked => s in DIALOG
/** The toast after Ny or Räknas is picked in the menu. */
export const markedAs = (name: string, s: 'new' | 'calculating') => `${name} är markerat som ${STATUS[s].word.toLowerCase()}.`

/** The status standing on a tender: the one set, else Ny until its reading has a result and Räknas after (D18). */
export const bidStatus = (bid: Bid | null | undefined, result: boolean): BidStatus => bid?.status ?? (result ? 'calculating' : 'new')
export const live = (s: BidStatus) => s === 'new' || s === 'calculating'

const ROSE = '#D39484'
const NOT_OPENED: Step = { text: 'Ej öppnat', color: ROSE }
/** What a tender whose files are not all sent asks for next (D28 a, D31 a): under Nästa steg, on Start and in the
 * sidebar. */
export const UPLOAD_STEP: Step = { text: 'Ladda upp underlaget', color: 'var(--faint)' }
/** D18's words for a reading, under Nästa steg, on Start and in the sidebar: Läser through every queue, check and
 * reading step, the pause of its card while it waits for its bill (D37 b), else how it stopped. A finished one reads
 * Ej öppnat until this browser `opened` it, then nothing here: its result's step is resultStep's. */
export function readingStep(phase: Phase, opened: boolean): Step | null {
  if (pending(phase)) return { text: 'Läser', color: 'var(--faint)' }
  if (phase === 'done') return opened ? null : NOT_OPENED
  if (phase === 'paused') return { text: 'Läsningen är pausad', color: 'var(--faint)' }
  return { text: phase === 'cancelled' ? 'Läsningen är stoppad' : 'Läsningen stannade', color: ROSE }
}

/** Nästa steg of a tender with a result (D18, map §3): Ej öppnat until this browser `opened` it, then what the result
 * leaves to complete, `next`, once it has loaded. */
export const resultStep = (next: { open: boolean; text: string } | undefined, opened: boolean): Step | null =>
  !opened ? NOT_OPENED : next ? { text: next.text, color: next.open ? ROSE : '#5E8A70' } : null

/** Nästa steg of a bid that is no longer live (map §3): a submitted one waits for word, a lost or declined one names its
 * reason, else its note, else its status. A won one has none: map §3's step there is Hantverksdata. */
export function bidStep(bid: Bid): Step | null {
  if (bid.status === 'submitted') return { text: 'Väntar besked', color: STATUS.submitted.color }
  if (bid.status !== 'lost' && bid.status !== 'declined') return null
  const reason = bid.reason ? REASONS[bid.status][bid.reason] : undefined
  return { text: reason || bid.note || (bid.status === 'lost' ? 'Förlorat' : 'Avstått'), color: '#E4E3DF' }
}

/** The line after the status pill (map §7.1): when and for how much a bid was submitted, when it was won, or why it was
 * lost or declined; null when the bid says none of that. */
export function bidMeta(bid: Bid | null | undefined): string | null {
  if (!bid) return null
  if (bid.status === 'submitted' && bid.day) return `Inskickat ${fmtDate(bid.day)}${bid.amount === null ? '' : ` · ${fmtNum(bid.amount)} kr`}`
  if (bid.status === 'won' && bid.day) return `Vunnet ${fmtDate(bid.day)}`
  if ((bid.status === 'lost' || bid.status === 'declined') && bid.reason) return REASONS[bid.status][bid.reason] ?? null
  return null
}

/** Belopp in the list: the amount the bid keeps, else none. */
export const amountOf = (bid: Bid | null | undefined) => (bid?.amount == null ? '–' : `${fmtNum(bid.amount)} kr`)

/** The whole kronor the estimator typed, digits and spaces with or without kr after them: null for nothing, undefined
 * for anything else, öre and amounts past the API's limit included. */
export function kronor(typed: string): number | null | undefined {
  const text = typed.trim()
  const chars = [...(text.toLowerCase().endsWith('kr') ? text.slice(0, -2) : text)]
  if (!chars.every((c) => (c >= '0' && c <= '9') || c.trim() === '')) return undefined
  const digits = chars.filter((c) => c >= '0' && c <= '9').join('')
  if (!digits) return null
  return Number(digits) <= 999_999_999_999 ? Number(digits) : undefined
}

/** What a status dialog holds, as typed. */
export interface Held { sum: string; day: string; reason: string | null; note: string }
/** What the dialog of status `s` opens with (map §7.3): the standing bid's sum, day, note and a reason of its kind, else
 * no sum and `today` (an ISO day). */
export function held(s: Asked, bid: Bid | null, today: string): Held {
  const reasons: Record<string, string> = DIALOG[s].why ? REASONS[s as 'lost' | 'declined'] : {}
  return { sum: bid?.amount == null ? '' : fmtNum(bid.amount), day: fmtDate(bid?.day ?? today), reason: bid?.reason && bid.reason in reasons ? bid.reason : null, note: bid?.note ?? '' }
}
/** The bid the dialog of status `s` saves, or undefined while its sum or day is not one. Every status saves the sum and
 * day (map §3): a lost or declined bid, whose dialog shows neither, keeps what it opened with. */
export function dialogBid(s: Asked, h: Held): Bid | undefined {
  const amount = kronor(h.sum), day = parseDate(h.day)
  if (amount === undefined || day === undefined) return undefined
  return { status: s, amount, day, reason: DIALOG[s].why ? h.reason : null, note: h.note.trim() || null }
}

/** Set a tender's bid status (POST /api/projects/<slug>/status). It stands once the API stored it, and the toast says
 * `said`. When the API did not store it, the status before stands and the toast says so. Whether it was stored. */
export async function saveBid(id: string, bid: Bid, said: string): Promise<boolean> {
  const r = await api(`${API}/api/projects/${encodeURIComponent(id)}/status`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(bid),
  }).catch(() => null)
  const stored = r?.ok ? ((await r.json().catch(() => null)) as Bid | null) : null
  if (stored) useReadings.setState((s) => ({ bids: { ...s.bids, [id]: stored } }))
  toast(stored ? said : 'Statusen är inte sparad.')
  return !!stored
}
