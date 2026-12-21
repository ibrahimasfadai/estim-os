/**
 * What the app may claim. With the backend (VITE_ESTIM_API) the app shows a pipeline result to an estimator, and
 * nothing on screen may be false or invented. Without it the app shows the three compiled-in projects, every screen
 * as designed. Screens ask this module; they make no backend-or-not choice of their own.
 *
 * The pure functions take `live` so both cases can be tested; the app passes nothing and gets LIVE.
 */
import { API } from '../projects'
import type {
  AnbudField, Flag, FlagKind, Krav, Manifest, Meta, Post, Product, ProjectBundle, QualityReview, Ref, ReviewReason, RuntimeLvl,
} from '../types/bundle'
import type { CalcResult, PostCalc, Seg } from '../types/calc'
import type { GlyphKind } from '../ui/level'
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
    search: !live,
    /** The systems in Integration: none is connected. With the backend the dialog keeps the Excel download. */
    connectors: !live,
    saveStatus: live,
    /** The head of the designed offer on Anbud: today's date and the project facts. A tender's form prints neither. */
    formHead: !live,
    /** Översikt's card on how to read a result. It names the marks of a quantity that only a pipeline result carries. */
    howTo: live,
  }
}
export const SHOW = shown(LIVE)

/** The header button that opens the Excel download. */
export const exportLabel = (live = LIVE) => (live ? 'Ladda ner' : 'Integration')
/** Where a post's time per unit comes from. A pipeline result carries the model's own estimate, not a standard time. */
export const tSource = (live = LIVE) => (live ? 'preliminär bedömning' : 'estims schablon')
/** Nothing marks a pipeline result ready to send. */
export const statusOf = (meta: Pick<Meta, 'status'>, live = LIVE) => (live ? 'Under kalkyl' : meta.status)
/** A project's next step in the list, and on Start after its name: what is left to complete before the tender
 * (missing documents, conflicts and krav without a post), or, with nothing open, a word that is not a finished
 * calculation with the backend. */
export function nextStep(b: Pick<ProjectBundle, 'flags' | 'krav'>, live = LIVE) {
  const n = b.flags.filter((f) => f.kind === 'saknas' || f.kind === 'motstrid').length + b.krav.filter((k) => kravOpen(k, live)).length
  return { open: n > 0, text: n ? `${n} att komplettera` : live ? 'Inga öppna punkter' : 'Klart' }
}

/* ---------------------------------------------------------------- post facts */

/** A post has a source when it carries a ref. Code verifies every ref before it reaches the app. */
export const hasSource = (p: Pick<Post, 'refs' | 'qtyRefs'>) => p.refs.length > 0 || (p.qtyRefs?.length ?? 0) > 0
/** In place of source chips, with the backend, for a post without a source; null shows the chips. */
export const noSourceText = (p: Pick<Post, 'refs' | 'qtyRefs'>, live = LIVE) => (live && !hasSource(p) ? 'Ingen källa, egen bedömning' : null)

export interface Origin { label: string; hint: string; glyph: GlyphKind }
const ORIGIN: Record<'B' | 'R' | 'A' | 'SM', Origin> = {
  B: { label: 'Mängd angiven', hint: 'Mängden står i underlaget', glyph: 'check' },
  R: { label: 'Mängd räknad', hint: 'Mängden är räknad ur ritning eller tabell', glyph: 'check-light' },
  A: { label: 'Mängd antagen', hint: 'Mängden är en bedömning, den står inte i underlaget', glyph: 'half' },
  SM: { label: 'Mängd okänd', hint: 'Mängden är okänd. Posten räknas inte i totalen.', glyph: 'x' },
}
/**
 * Where a quantity comes from, with the backend. q is the effective quantity; leave it out where there is none
 * (a table row). undefined keeps the level's own label: I, SC, SP and EXT, and without the backend.
 */
export function origin(lvl: RuntimeLvl, q?: number | null, live = LIVE): Origin | undefined {
  if (!live || lvl === 'EXT') return undefined
  if (q === null || lvl === 'SM') return ORIGIN.SM
  return lvl === 'B' || lvl === 'R' || lvl === 'A' ? ORIGIN[lvl] : undefined
}
/** A sum can come from several lines of prose. A disputed total can itself appear in the documents. */
export function calculationHint(lvl: RuntimeLvl, review?: QualityReview, nr?: string) {
  const checks = review?.calculations
  if (!checks || !(nr ? checks[nr] : Object.keys(checks).length)) return
  if (lvl === 'A') return 'Mängden är en bedömning. Kontrollera om underlaget styrker den.'
  if (lvl === 'R') {
    if (!nr) return 'Mängden är räknad från ritningar, tabeller eller angivna delmängder.'
    return checks[nr].status === 'supported' ? 'Mängden är summan av angivna delmängder i underlaget.' : 'Kontrollera delmängderna mot underlaget.'
  }
}
/** Översikt's card of the largest assumed posts. */
export const assumedTitle = (live = LIVE) => (live ? 'Antagna mängder' : 'Inte i underlaget')
/** Hours segments by level, as origin labels. */
export const segOrigin = (k: Seg, live = LIVE) => origin(k === 'S' ? 'SM' : k, undefined, live)

/** With the backend: the quantity is unknown, so the post shows "Okänd" and no hours. Without it: always false. */
export const unknownQty = (c: Pick<PostCalc, 'q' | 'lvl'>, live = LIVE) => live && (c.q == null || c.lvl === 'SM')
export const UNKNOWN = 'Okänd'
/** With the backend: every post of the moment that could count has an unknown quantity, so the moment shows "–", not "0 h". */
export function sectionUnknown(ps: Pick<Post, 'nr' | 'outside' | 'lvl'>[], calc: CalcResult, live = LIVE): boolean {
  const own = ps.filter((p) => !p.outside && p.lvl !== 'EXT')
  return live && own.length > 0 && own.every((p) => !!calc.posts[p.nr] && unknownQty(calc.posts[p.nr], live))
}
/** The label over a post's source chips. Without the backend the design's own word. */
export const sourceLabel = (live = LIVE) => (live ? 'Källa' : 'Leveranskravet')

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

const REASONS: Record<ReviewReason, string> = {
  unassigned: 'Kravet saknar både kalkylpost och motiverat undantag.',
  purchase: 'Postens inköp behöver kontrolleras. Arbetstid kan redan ingå.',
  outside: 'Posten ligger utanför totalen. Kontrollera om den ska ingå.',
  missing: 'Mängden är okänd. Timmar för posten saknas i totalen.',
  zero: 'Mängden eller enhetstiden är noll.',
  base: 'Underlaget för procentpåslaget är ofullständigt.',
}

/** Reading-time finding only. A link to a post does not prove that the linked work has been priced. */
export function reviewReason(review: QualityReview | undefined, k: Krav): string | null {
  if (!review || !Object.hasOwn(review.unresolved, k.id)) return null
  const reason = review.unresolved[k.id]
  if (reason === 'purchase' && k.posts?.some((nr) => review.missingMaterials[nr]?.includes(k.id))) {
    return 'Materialkravet saknar en styrkt koppling till en inköpsrad med mängd.'
  }
  return REASONS[reason]
}

/**
 * How a requirement reads, one answer for the Leveranskrav tab, its filter, Översikt and the Källpanel.
 * With the backend: a row of work or material without a linked post is "utan" whatever the model said; a question
 * with linked posts is a question. A row of another kind is never "utan": no post has to take it. The check step
 * (pipeline/check.py take) gives such a row 'kalkyl' only with a post and never 'fraga'.
 * Without it every 'fraga' reads "Utan post", as designed.
 */
export type KravKey = 'utan' | 'fraga' | 'kalkyl' | 'info' | 'ej'
export function kravKey(k: Pick<Krav, 'status' | 'posts' | 'cat'>, live = LIVE): KravKey {
  if (!live) return k.status === 'fraga' ? 'utan' : k.status
  if (k.status !== 'fraga' && k.status !== 'kalkyl') return k.status
  if (k.posts?.length) return k.status
  return needsLine(k) ? 'utan' : 'info'
}
/** What 'info' reads on every screen. The check step gives it to a row without a post of a kind that no post has to
 * take, most of them contract terms: insurance, penalties, payment, time. It says nothing of what such a row costs. */
export const INFO_LABEL = 'Bedöms för sig'
/** The status of a requirement the reading set aside: it has a reason (why) that no post of the calculation takes it. */
export const SET_ASIDE = 'Inte i kalkylen'
/** Krav still open before the tender: without a post, or a question to the client. */
export const kravOpen = (k: Pick<Krav, 'status' | 'posts' | 'cat'>, live = LIVE) => { const s = kravKey(k, live); return s === 'utan' || s === 'fraga' }

/**
 * Beside the count of the requirement list, until a later change removes it on purpose: what the list does not
 * promise. Measured since contract terms got a request of their own: 63 and 64 of 67 on the tender audited for it,
 * 84 of 96 on a second.
 */
export const KRAV_LIST_NOTE = 'Listan har det som läsningen hittade i underlaget. Av avtalsvillkoren saknas ungefär vart tionde i listan.'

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
export interface AnbudItem { sel: string; label: string; glyph: GlyphKind; title: string; desc?: string; refs: Ref[]; posts: string[] }

/** Keep workbook questions and local corrections ahead of long lists of individual tally observations. */
export function internalChecks(flags: Flag[]) {
  const priority = (f: Flag) => {
    if (f.id.startsWith('form-review-')) return 0
    if (f.id.startsWith('review-')) return 1
    return f.id.startsWith('tally-') ? 3 : 2
  }
  return flags.filter((f) => f.internal).sort((a, b) => priority(a) - priority(b))
}

/** The checker assigns checkbox IDs to questions that have a source but no input cell. */
export function formQuestions(flags: Flag[]): AnbudItem[] {
  return flags.filter((f) => f.internal && f.id.startsWith('checkbox-')).map((f) => ({
    sel: `f:${f.id}`, label: 'Internt', glyph: 'ring', title: f.title, desc: f.desc, refs: f.refs, posts: f.posts,
  }))
}

/** The conflict pipeline/check.py adds where code's count of a line differs from the reading's, `count-<nr>`: the
 * estimator settles it on the drawing, so the client is not asked. */
const isCountFlag = (f: Pick<Flag, 'id'>) => f.id.startsWith('count-')

export function anbudLists(b: Pick<ProjectBundle, 'flags' | 'krav'>, live = LIVE): Record<AnbudList, AnbudItem[]> {
  const out: Record<AnbudList, AnbudItem[]> = { fragor: [], forbehall: [] }
  for (const f of b.flags.filter((x) => !x.internal && !isCountFlag(x))) {
    const [label, glyph] = FLAG_KIND[f.kind]
    out[FLAG_LIST[f.kind]].push({ sel: `f:${f.id}`, label, glyph, title: f.title, desc: f.desc, refs: f.refs, posts: f.posts })
  }
  for (const k of b.krav) if (kravKey(k, live) === 'fraga') out.fragor.push({ sel: `k:${k.id}`, label: 'Leveranskrav', glyph: 'half', title: k.text, refs: k.refs, posts: k.posts ?? [] })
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

/* ---------------------------------------------------------------- the reading receipt */

/** A page the pipeline read from its picture (the manifest's `ocr`): a quote from it shows Tesseract's reading, not
 * the print, and the check compared the quote with that reading, so a character can be wrong. Said under such a
 * quote wherever it is shown with its source, and on the page's row in Underlag when the page has text. null for a page
 * that prints its text. */
export const machineRead = (m: Pick<Manifest, 'docs'>, d: string, p: number): string | null =>
  m.docs[d]?.ocr?.includes(p) ? 'Sidan är en bild och texten är maskinläst, så ett tecken kan vara fel.' : null

/**
 * Underlag lists page by page what each page gave only on a result where code counted every page: each carries its
 * line count or names the page it duplicates. A result made before shows the document table and claims nothing
 * about coverage.
 */
export const hasCoverage = (b: Pick<ProjectBundle, 'docs'>) =>
  b.docs.length > 0 && b.docs.every((d) => d.pages.every((p) => p.lines != null || p.duplicateOf != null))

/* ---------------------------------------------------------------- headline numbers */

/** The files of the result's file check that were not read; none without one. */
export const unreadFiles = (files: FileCheck[] | null) => (files ?? []).filter((f) => f.kind === 'unread')
/** "DWG" for "Ritningar/Plan.dwg"; empty for a name without an extension. */
const extension = (name: string) => {
  const base = name.slice(name.lastIndexOf('/') + 1)
  return base.includes('.') ? base.slice(base.lastIndexOf('.') + 1).toUpperCase() : ''
}

export interface ReadFacts { read: number; noText: number; unreadFiles: number; unreadKinds: string }
/** Pages read and pages without text (status 'none') of the documents, and the files not read: those of the file
 * check, and the result's own groups (unrendered). */
export function readFacts(b: Pick<ProjectBundle, 'docs' | 'unrendered'>, files: FileCheck[] | null): ReadFacts {
  const pages = b.docs.flatMap((d) => d.pages)
  const noText = pages.filter((p) => p.status === 'none').length
  const unread = unreadFiles(files), groups = b.unrendered ?? []
  return {
    read: pages.length - noText, noText,
    unreadFiles: unread.length + groups.reduce((a, u) => a + u.files, 0),
    unreadKinds: [...new Set([...unread.map((f) => extension(f.name)), ...groups.map((u) => u.label)].filter(Boolean))].join(', '),
  }
}
export interface ReadHeadline { n: number; unit: string; noText: string | null; unread: string | null }
/** Översikt's reading headline with the backend; null keeps the card's own. */
export function readHeadline(b: Pick<ProjectBundle, 'docs' | 'unrendered'>, files: FileCheck[] | null, live = LIVE): ReadHeadline | null {
  if (!live) return null
  const f = readFacts(b, files)
  const m = f.unreadFiles
  return {
    n: f.read,
    unit: f.read === 1 ? 'sida läst' : 'sidor lästa',
    noText: f.noText ? `${plural(f.noText, 'sida', 'sidor')} utan text` : null,
    unread: m ? `${plural(m, 'fil inte läst', 'filer inte lästa')}${f.unreadKinds ? ` (${f.unreadKinds})` : ''}` : null,
  }
}

/** Posts the hours total leaves out for want of a quantity (not options, not EXT). Without the backend: the SM
 * posts, as calc.missing has always listed them. */
export function unknownPosts(b: Pick<ProjectBundle, 'posts'>, calc: CalcResult, live = LIVE): string[] {
  if (!live) return calc.missing
  return b.posts.filter((p) => !p.outside && p.lvl !== 'EXT' && calc.posts[p.nr] && unknownQty(calc.posts[p.nr], live)).map((p) => p.nr)
}
/** "1 post med okänd mängd". */
export const unknownText = (n: number, live = LIVE) => (live ? `${plural(n, 'post', 'poster')} med okänd mängd` : `${plural(n, 'post saknar', 'poster saknar')} mängd`)
/** Beside every hours total with the backend: what it leaves out. null when nothing is left out, or without it. */
export function leftOutNote(b: Pick<ProjectBundle, 'posts'>, calc: CalcResult, live = LIVE): string | null {
  if (!live) return null
  const n = unknownPosts(b, calc, live).length
  return n ? `utan ${unknownText(n, live)}` : null
}
/** Beside the hours total with the backend, when files were not read: the total has nothing that is only in them. */
export function unreadNote(files: FileCheck[] | null, live = LIVE): string | null {
  const unread = live ? unreadFiles(files) : []
  if (!unread.length) return null
  const drawings = unread.every((f) => f.reason === 'dwg')
  return `utan ${drawings ? plural(unread.length, 'ritning', 'ritningar') : plural(unread.length, 'fil', 'filer')} som inte kunde läsas`
}
/** The posts whose hours count in the total and rest on an assumed quantity (level A), in bundle order: the hours
 * the bar shows as assumed. A quantity the estimator set is level I; a time alone leaves the level. */
export const assumedPosts = (b: Pick<ProjectBundle, 'posts'>, calc: CalcResult) =>
  b.posts.filter((p) => { const c = calc.posts[p.nr]; return !!c && c.inTotal && c.lvl === 'A' && c.h > 0 }).map((p) => p.nr)
/** Share of the total's hours on assumed quantities, in whole percent and at least 1; null when none. */
export function assumedPct(b: Pick<ProjectBundle, 'posts'>, calc: CalcResult): number | null {
  const a = assumedPosts(b, calc).reduce((s, nr) => s + calc.posts[nr].h, 0)
  return a > 0 && calc.total > 0 ? Math.max(1, Math.round((a / calc.total) * 100)) : null
}
/** Beside the hours total with the backend, when hours rest on assumed quantities: "79 % av timmarna bygger på antagna
 * mängder · 20 poster". null when none do, or without it. */
export function assumedNote(b: Pick<ProjectBundle, 'posts' | 'qualityReview'>, calc: CalcResult, live = LIVE): string | null {
  const pct = live ? assumedPct(b, calc) : null
  if (b.qualityReview && pct != null) return `${fmtNum(pct)} % av timmarna ligger på ${plural(assumedPosts(b, calc).length, 'post', 'poster')} med antagen mängd eller procentsats`
  return pct == null ? null : `${fmtNum(pct)} % av timmarna bygger på antagna mängder · ${plural(assumedPosts(b, calc).length, 'post', 'poster')}`
}
