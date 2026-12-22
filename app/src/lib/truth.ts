/**
 * What the app may claim. With the backend (VITE_ESTIM_API) the app shows a pipeline result to an estimator, and
 * nothing on screen may be false or invented. Without it the app shows the three compiled-in projects, every screen
 * as designed. Screens ask this module; they make no backend-or-not choice of their own.
 *
 * The pure functions take `live` so both cases can be tested; the app passes nothing and gets LIVE.
 */
import { API, privateSession } from '../projects'
import type {
  AnbudField, Flag, FlagKind, Krav, Meta, Post, Product, ProjectBundle, Ref, RuntimeLvl, Table,
} from '../types/bundle'
import type { CalcResult, PostCalc } from '../types/calc'
import type { Review } from '../types/review'
import { LV, type GlyphKind } from '../ui/level'
import type { FileCheck } from '../app/reading'
import type { Signoff } from '../state/store'
import { fmtNum, plural } from './format'

export const LIVE = !!API

/* ---------------------------------------------------------------- what exists */

export type Screen = 'home' | 'list' | 'group' | 'upload' | 'project'
/** With the backend Start, the project list, the projects and Nytt projekt exist; there is no group. Without it there
 * is nothing to read a tender with, so nothing is uploaded. */
export const screenShown = (s: Screen, live = LIVE) => (s === 'upload' ? live : !live || s !== 'group')

/** Project tabs a pipeline result has nothing true for: settings. */
const NO_LIVE_TAB = ['installningar']
export const tabShown = (tab: string, live = LIVE) => !live || !NO_LIVE_TAB.includes(tab)

export function shown(live: boolean) {
  return {
    saveStatus: live,
    /** The head of the designed offer on Anbud: today's date and the project facts. A tender's form prints neither. */
    formHead: !live,
  }
}
export const SHOW = shown(LIVE)

/** Where a post's time per unit comes from, in the reference design's words (map §8.2). */
export const tSource = () => 'estims schablon'
/** Nothing marks a pipeline result ready to send. */
export const statusOf = (meta: Pick<Meta, 'status'>, live = LIVE) => (live ? 'Under kalkyl' : meta.status)
/** A post of a private result whose quantity holds its download back until it is filled in (api/review.py, calculate:
 * missing): one that counts, not a percentage, and SM or with no quantity above zero, whole on a whole unit. */
const missingQty = (p: Pick<Post, 'outside' | 'lvl' | 'unit' | 'q'>) => !p.outside && p.lvl !== 'EXT' && p.unit !== '%'
  && (p.lvl === 'SM' || p.q == null || p.q <= 0 || (p.unit.trim().toLowerCase() === 'st' && p.q % 1 !== 0))
/** A project's next step in the list, and on Start after its name: what is left to complete before the tender, or,
 * with nothing open, D18 a's words on a private result and elsewhere a word that is not a finished calculation with
 * the backend. A private result leaves what Komplettera lists (D51 b): the quantities it was read without and the krav
 * without a post. A quantity filled in later still counts here, since the list has only the stored result. Any other
 * result leaves its missing documents, conflicts and krav without a post or with a question. A result with posts
 * estim could not count says that first: it is never complete. */
export function nextStep(b: Pick<ProjectBundle, 'flags' | 'krav' | 'posts'>, live = LIVE, priv = privateSession()) {
  const partial = hasCalc(b) ? partialText(b) : 'Läsningen stannade'
  if (partial) return { open: true, text: partial }
  const n = priv
    ? b.posts.filter(missingQty).length + b.krav.filter((k) => kravKey(k, live) === 'utan').length
    : b.flags.filter((f) => f.kind === 'saknas' || f.kind === 'motstrid').length + b.krav.filter((k) => kravOpen(k, live)).length
  return { open: n > 0, text: n ? `${n} att komplettera` : priv ? 'Komplett, redo att skicka' : live ? 'Inga öppna punkter' : 'Klart' }
}

/* ---------------------------------------------------------------- post facts */

/** A post has a source when it carries a ref. Code verifies every ref before it reaches the app. */
export const hasSource = (p: Pick<Post, 'refs' | 'qtyRefs'>) => p.refs.length > 0 || (p.qtyRefs?.length ?? 0) > 0
/** In place of source chips, for a post without a source; null shows the chips. */
export const noSourceText = (p: Pick<Post, 'refs' | 'qtyRefs'>) => (hasSource(p) ? null : 'Ingen källa kopplad')
/** A post's basis as text, or null. A post that rests on a row of the 'shared' table has only that row's id there
 * (pipeline/integrated.py), and the row's page is among the post's chips. */
export function basisText(p: Pick<Post, 'basis'>, tables: Pick<Table, 'id' | 'rows'>[]): string | null {
  if (!p.basis) return null
  return tables.find((t) => t.id === 'shared')?.rows.some((r) => r.id === p.basis) ? null : p.basis
}

export type Origin = Pick<(typeof LV)[RuntimeLvl], 'label' | 'hint' | 'glyph'>
/**
 * Where a quantity comes from, with the backend, in the reference design's words for B, R, A and SM (ui/level.ts). q is the
 * effective quantity; leave it out where there is none (a table row). A quantity that is not known reads as SM.
 * colleague: someone else made the post's last correction (byColleague). undefined keeps the level's own label: SP and
 * EXT, and every level without the backend.
 */
export function origin(lvl: RuntimeLvl, q?: number | null, live = LIVE, colleague = false): Origin | undefined {
  if (!live || lvl === 'EXT') return undefined
  if (lvl === 'I' || lvl === 'SC') return colleague ? { ...LV[lvl], label: 'Satt av en kollega', hint: 'Ändrad av en kollega' } : LV[lvl]
  if (q === null || lvl === 'SM') return LV.SM
  return lvl === 'B' || lvl === 'R' || lvl === 'A' ? LV[lvl] : undefined
}
/** On a private reading: the post's last correction was made by someone other than the person logged in. */
export function byColleague(review: Pick<Review, 'history'> | null | undefined, nr: string, me: string | undefined): boolean {
  const last = review?.history.findLast((e) => e.nr === nr)
  return !!last && last.who !== me
}

/** With the backend: the quantity is unknown, so the post shows no quantity and no hours. Without it: always false. */
export const unknownQty = (c: Pick<PostCalc, 'q' | 'lvl'>, live = LIVE) => live && (c.q == null || c.lvl === 'SM')
/** Whether any post counts in the total. Without one there is no calculation to show or to download. */
export const hasCalc = (b: Pick<ProjectBundle, 'posts'>) => b.posts.some((p) => !p.outside && p.lvl !== 'EXT')
/** A post estim could not count: only such a post has no unit. The tender may well give its quantity. */
export const uncountedPost = (p: Pick<Post, 'unit'>) => !p.unit
/** "4 poster utanför kalkylen", options too, for a result with posts estim could not count. Empty for any other. */
export const partialText = (b: Pick<ProjectBundle, 'posts'>) =>
  b.posts.some(uncountedPost) ? `${plural(b.posts.filter((p) => p.outside || uncountedPost(p)).length, 'post', 'poster')} utanför kalkylen` : ''
/** With the backend: every post of the moment that could count has an unknown quantity, or estim could not count the
 * moment, so it shows "–", not "0 h". */
export function sectionUnknown(ps: Pick<Post, 'nr' | 'outside' | 'lvl' | 'unit'>[], calc: CalcResult, live = LIVE): boolean {
  const own = ps.filter((p) => !p.outside && (p.lvl !== 'EXT' || uncountedPost(p)))
  return live && own.length > 0 && own.every((p) => !!calc.posts[p.nr] && unknownQty(calc.posts[p.nr], live))
}
/** The label over a post's source chips. */
export const sourceLabel = () => 'Leveranskravet'

/* ---------------------------------------------------------------- requirements */

/**
 * The kinds the reading gives a row of the requirement list (pipeline/read.py BATCH). A line of the calculation must
 * take a row of work or material; the other kinds are judged by themselves. A kind not in the table, as in a result
 * made before the kinds, counts as one a line must take, so a row without a line is never hidden.
 */
export const KRAV_KIND: Record<string, { label: string; line: boolean }> = {
  arbete: { label: 'Arbete', line: true },
  material: { label: 'Material', line: true },
  villkor: { label: 'Villkor', line: false },
  huvudentreprenör: { label: 'Huvudentreprenörens åtagande', line: false },
  annans: { label: 'Annans åtagande', line: false },
  produktdata: { label: 'Produktdata', line: false },
  ritningsnot: { label: 'Ritningsnot', line: false },
}
const kindOf = (k: Pick<Krav, 'cat'>) => (Object.hasOwn(KRAV_KIND, k.cat) ? KRAV_KIND[k.cat] : undefined)
/** A line of the calculation must take this row: it is work or material. */
export const needsLine = (k: Pick<Krav, 'cat'>) => kindOf(k)?.line ?? true
/** The row's kind as the screen names it. */
export const kindLabel = (k: Pick<Krav, 'cat'>) => kindOf(k)?.label ?? k.cat


/**
 * How a requirement reads, one answer for the Leveranskrav tab, its filter, Översikt and the Källpanel.
 * With the backend: a row of work or material without a linked post is "utan" whatever the model said; a question
 * with linked posts is a question. A row of another kind is never "utan": no post has to take it. The check step
 * (pipeline/check.py take) gives such a row 'kalkyl' only with a post and never 'fraga'.
 * Without it every 'fraga' reads as 'utan', as designed.
 */
export type KravKey = 'utan' | 'fraga' | 'kalkyl' | 'info' | 'ej'
export function kravKey(k: Pick<Krav, 'status' | 'posts' | 'cat'>, live = LIVE): KravKey {
  if (!live) return k.status === 'fraga' ? 'utan' : k.status
  if (k.status !== 'fraga' && k.status !== 'kalkyl') return k.status
  if (k.posts?.length) return k.status
  return needsLine(k) ? 'utan' : 'info'
}
/** The status of a requirement the reading set aside: it has a reason (why) that no post of the calculation takes it. */
export const SET_ASIDE = 'Inte i kalkylen'
/** Krav still open before the tender: without a post, or a question to the client. */
export const kravOpen = (k: Pick<Krav, 'status' | 'posts' | 'cat'>, live = LIVE) => { const s = kravKey(k, live); return s === 'utan' || s === 'fraga' }

/** The estimator's sign-offs, counted over the rows on the list: never a share of the tender. */
export interface SignCount { rows: number; signed: number; wrong: number }
export function signCount(krav: Pick<Krav, 'id'>[], signoff: Record<string, Signoff> = {}): SignCount {
  const s = krav.map((k) => signoff[k.id]).filter((v) => v != null)
  return { rows: krav.length, signed: s.length, wrong: s.filter((v) => !v.ok).length }
}
/** "Signerade 3 av 12 rader · 1 stämmer inte". */
export const signText = (c: SignCount) => `Signerade ${fmtNum(c.signed)} av ${plural(c.rows, 'rad', 'rader')}${c.wrong ? ` · ${fmtNum(c.wrong)} stämmer inte` : ''}`

/* ---------------------------------------------------------------- Anbud */

/** What a flag kind is called wherever a flag is shown. */
export const FLAG_KIND: Record<FlagKind, [label: string, glyph: GlyphKind]> = { saknas: ['Saknas i underlaget', 'x'], motstrid: ['Går isär', 'half'], notering: ['Notering', 'ring'] }

/**
 * Anbud's two lists, decided by typed fields alone and never by the text: what is missing or disagrees is asked of
 * the client. The estimator handles internal checks and disputed counts. A note is written into the offer as a
 * reservation, and a requirement that reads as a question (kravKey) is asked too.
 */
export type AnbudList = 'fragor' | 'forbehall'
const FLAG_LIST: Record<FlagKind, AnbudList> = { saknas: 'fragor', motstrid: 'fragor', notering: 'forbehall' }
/** `n` is the item's number in its list, from 1, the one numbering of `Fråga {n}` and `Risk {n}` (map §10, §16). */
export interface AnbudItem { sel: string; label: string; glyph: GlyphKind; title: string; desc?: string; refs: Ref[]; n: number }

/** The checker assigns checkbox IDs to questions that have a source but no input cell. */
export function formQuestions(flags: Flag[]): AnbudItem[] {
  return flags.filter((f) => f.internal && f.id.startsWith('checkbox-')).map((f, i) => ({
    sel: `f:${f.id}`, label: 'Internt', glyph: 'ring', title: f.title, desc: f.desc, refs: f.refs, n: i + 1,
  }))
}

/** The conflict pipeline/check.py adds where code's count of a line differs from the reading's, `count-<nr>`: the
 * estimator settles it on the drawing, so the client is not asked. */
const isCountFlag = (f: Pick<Flag, 'id'>) => f.id.startsWith('count-')

export function anbudLists(b: Pick<ProjectBundle, 'flags' | 'krav'>, live = LIVE): Record<AnbudList, AnbudItem[]> {
  const out: Record<AnbudList, AnbudItem[]> = { fragor: [], forbehall: [] }
  for (const f of b.flags.filter((x) => !x.internal && !isCountFlag(x))) {
    const list = FLAG_LIST[f.kind]
    // a note for the offer is a risk wherever it shows (map §16, §19, §20)
    const [label, glyph] = list === 'forbehall' ? ['Risk', 'x' as const] : FLAG_KIND[f.kind]
    out[list].push({ sel: `f:${f.id}`, label, glyph, title: f.title, desc: f.desc, refs: f.refs, n: out[list].length + 1 })
  }
  for (const k of b.krav) if (kravKey(k, live) === 'fraga') out.fragor.push({ sel: `k:${k.id}`, label: 'Leveranskrav', glyph: 'half', title: k.text, refs: k.refs, n: out.fragor.length + 1 })
  return out
}

/**
 * Who fills a field of the tender form, with the backend. The pipeline fills a field (kind readonly, its value and
 * valueSrc) only with an answer whose quote it checked, and never a price or a percentage; every other field is the
 * estimator's.
 * Without the backend the form is as designed and says nothing about who fills it.
 */
export type FieldFill = 'tender' | 'you'
export const FIELD_FILL: Record<FieldFill, string> = { tender: 'Ifyllt ur underlaget', you: 'Du fyller i' }
export const fieldFill = (f: Pick<AnbudField, 'kind'>, live = LIVE): FieldFill | null => (live ? (f.kind === 'readonly' ? 'tender' : 'you') : null)

/* ---------------------------------------------------------------- Inköpslista */

/** A product that only options take: every post it names is outside the total. */
export const optionOnly = (p: Pick<Product, 'posts'>, posts: Pick<Post, 'nr' | 'outside'>[]) =>
  p.posts.length > 0 && p.posts.every((nr) => posts.find((x) => x.nr === nr)?.outside === true)

/* ---------------------------------------------------------------- headline numbers */

/** The files of the result's file check that were not read; none without one. */
export const unreadFiles = (files: FileCheck[] | null) => (files ?? []).filter((f) => f.kind === 'unread')

/** Posts the hours total leaves out for want of a quantity (not options, not EXT). Without the backend: the SM
 * posts, as calc.missing has always listed them. */
export function unknownPosts(b: Pick<ProjectBundle, 'posts'>, calc: CalcResult, live = LIVE): string[] {
  if (!live) return calc.missing
  return b.posts.filter((p) => !p.outside && p.lvl !== 'EXT' && calc.posts[p.nr] && unknownQty(calc.posts[p.nr], live)).map((p) => p.nr)
}
/** Översikt's flag for the posts the hours total leaves out, in the design's words (map §8.2): "1 post saknar
 * mängd". */
export const unknownText = (n: number) => `${plural(n, 'post saknar', 'poster saknar')} mängd`
/** In the Excel with the backend: what the total leaves out. null when nothing is left out, or without it. */
export function leftOutNote(b: Pick<ProjectBundle, 'posts'>, calc: CalcResult, live = LIVE): string | null {
  if (!live) return null
  const n = unknownPosts(b, calc, live).length
  return n ? `utan ${plural(n, 'post', 'poster')} med okänd mängd` : null
}
/** The posts whose hours count in the total and rest on an assumed quantity (level A), in bundle order: the hours
 * the bar shows as assumed. A quantity the estimator set is level I; a time alone leaves the level. */
export const assumedPosts = (b: Pick<ProjectBundle, 'posts'>, calc: CalcResult) =>
  b.posts.filter((p) => { const c = calc.posts[p.nr]; return !!c && c.inTotal && c.lvl === 'A' && c.h > 0 }).map((p) => p.nr)
