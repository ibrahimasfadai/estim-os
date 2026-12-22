/**
 * The fixed contract between the data bundles (src/projects/<id>) and the UI.
 * Changes here need the lead's sign-off: every agent builds against this file.
 *
 * Units: hours (h). Never kronor, except AF terms quoted verbatim (Quote.quote === true).
 * A value in quotes in a comment is an example from another project: eval/scorecard.py fails an answer that repeats one
 * its tender does not print. A list of the values a field takes is written without quotes.
 * Rects are percentages of the page or sheet: [x, y, w, h], origin top-left, 0–100.
 */

export type ProjectId = string

/** Confidence level of a post or quantity.
 * B = Bekräftad (stated in the documents), R = Räknad (counted from drawings or tables),
 * A = Antagen (assessed, not stated), SM = Saknar mängd (quantity missing, outside total),
 * SP = Förslag (proposal the estimator must accept), EXT = utanför timmar (not in hours).
 * Runtime only: I = Satt av dig (estimator override), SC = schablon chosen by estimator. */
export type Lvl = 'B' | 'R' | 'A' | 'SM' | 'SP' | 'EXT'
export type RuntimeLvl = Lvl | 'I' | 'SC'

export type Rect = [x: number, y: number, w: number, h: number]

/** A source reference. Write the quote as it appears in the document; refs.ts resolves it to
 * line boxes from public/b/<project>/lines/<doc>.json. A quote that does not resolve fails validation.
 * For drawings, use sym instead of q: the boxes of those symbol codes light up. */
export interface Ref {
  d: string            // doc id (pipeline/projects/<id>.json)
  p: number            // page, 1-based
  q?: string           // verbatim quote on that page (after anonymisation)
  line?: number        // first LinesFile entry of q, 1-based. Older results omit both bounds
  endLine?: number     // last entry of q, inclusive
  partialLabel?: boolean // a checked excerpt cuts through a longer drawing label and cannot identify a count
  r?: Rect[]           // explicit boxes, only when the page has no text layer
  sym?: { codes: string[]; preset?: string }  // drawing symbols to highlight
  rows?: string[]      // table row ids (xlsx docs)
  label?: string       // short chip text; the check step drops it, and the app names the doc and page
}

export interface Norm {
  /** Rendered as "Sektionsdata El · {code} {label} · {h} h" */
  code: string         // e.g. "E7214576" or "4.010"
  label: string        // e.g. "Armatur" or "WC/Dusch"
  h: number            // h per unit in Sektionsdata
}

export interface Post {
  nr: string           // the section key, a dot and the number of the post in its section
  sec: string          // section key
  name: string
  q: number | null     // quantity; null = missing (lvl SM)
  unit: string         // st, m, h, %, lgh ...
  t: number            // hours per unit (for unit % this is the rate, as a fraction of 1)
  lvl: Lvl
  norm?: Norm          // Sektionsdata basis
  add?: { h: number; label: string }   // added on top of the norm, e.g. {h:0.14,label:'infälld, DALI'}
  basis?: string       // required when lvl is 'A' and there is no norm: why this time/quantity
  quantityReason?: string // why the checker lowered a stated or counted quantity to an assumption
  ingar?: string       // what the post includes
  note?: string
  refs: Ref[]          // where the scope is stated
  qtyRefs?: Ref[]      // where the quantity comes from (if different)
  qFrom?: { doc: string; codes: string[] }  // quantity = number of symbol boxes with these codes
  formula?: { expr: string; label: string } // quantity from counts/settings, e.g. "lgh*2"
  estimate?: { q: number; lo: number; hi: number; basis: string }
  /** Percentage post (unit '%'): quantity = sum of hours of these sections/posts, computed in order. */
  pctOf?: { secs?: string[]; posts?: string[]; label: string }
  editableRate?: boolean   // the rate of a % post can be changed live in Moment
  outside?: boolean        // option or excluded: shown, never in the total
  option?: string          // option letter, e.g. "A"
  area?: Record<string, number>  // share of hours per anbud area id (0–1), Kolven riktpris split
  noDrawing?: boolean      // belongs in "Poster utan ritning"
}

export interface Section { k: string; name: string; scope?: string; group?: string }

export type PageStatus = 'read' | 'info' | 'image' | 'none'
/** The optional fields are counted by code (pipeline/check.py), never written by the model. A result made before
 * they existed has none of them. */
export interface PageInfo {
  status: PageStatus; summary: string
  lines?: number           // printed lines on the page: the entries of its lines file
  used?: number            // lines that at least one checked quote covers
  by?: { posts: number; krav: number; flags: number; other: number }  // checked quotes on the page, by what quotes them
  duplicateOf?: { d: string; p: number }  // same text as that earlier page, which counts for both
}

export interface Doc {
  id: string
  name: string
  short: string
  group: string            // EL, AF, A, Övriga ...
  type: string             // Teknisk beskrivning el, Ritning, Anbudsformulär ...
  file: string             // file name as shown (anonymised)
  kind: 'pdf' | 'xlsx' | 'docx'
  view: 'page' | 'deepzoom' | 'table'
  relevant: boolean        // false = another discipline, nothing points here expected (still openable)
  pages: PageInfo[]        // length must equal the pipeline page count
  sheet?: { code: string; title: string; scale?: string; size?: string }  // drawings
}

export interface FileEntry {
  name: string             // anonymised file name as in the drop folder
  folder?: string          // sub folder, e.g. "EL", "A", "Övriga handlingar"
  pages: number
  doc?: string             // doc id when it opens in the app
}

export type FlagKind = 'saknas' | 'motstrid' | 'notering'
export interface Flag {
  id: string; kind: FlagKind; title: string; desc: string
  refs: Ref[]              // for 'motstrid' give both sides
  posts: string[]
  internal?: boolean      // set only by the checker for work the estimator needs to verify
}

export interface Krav {
  id: string; text: string; cat: string
  status: 'kalkyl' | 'fraga' | 'info' | 'ej'
  refs: Ref[]; posts?: string[]
  why?: string             // set aside: why no post of the calculation takes it
}

export interface CheckItem {
  id: string; label: string
  state: 'med' | 'saknas' | 'ingarej' | 'utanfor'
  posts?: string[]; note?: string; refs?: Ref[]
}

/** Generic table for Mängdunderlag (flat register, symbol counts per sheet, schedules). */
export interface Table {
  id: string; title: string; note?: string
  cols: { k: string; label: string; num?: boolean; w?: number }[]
  rows: { id: string; cells: Record<string, string | number>; lvl?: Lvl; quantityReason?: string; refs?: Ref[]; posts?: string[] }[]
}

/** One article the electrician buys: a row of the purchase list (Inköpslista). Work is never a product. */
export interface Product {
  id: string; code: string; name: string; maker?: string; data?: string
  /** The E-nummer as the documents print it, e.g. "24 803 65", when they print one for this article; a quote in refs
   * prints it. An article with two E-nummer (a luminaire and its pendant set) is two products. Code keeps it only
   * when the digits are in a checked quote of refs. */
  enr?: string
  q: number | null         // how many to buy, in unit; null = unknown
  unit: string             // st, m ...
  lvl: 'B' | 'R' | 'A' | 'SM'  // where the count comes from, as a post's lvl
  quantityReason?: string
  img?: string; refs: Ref[]; posts: string[]
}

export interface Setting {
  id: string; label: string; value: number; unit?: string
  min?: number; max?: number; step?: number; help?: string
}
export interface SettingGroup { id: string; label: string; items: Setting[] }

export interface FillField { k: string; label: string; value: string; src?: Ref; srcLabel?: string }

export interface ReadingSpec {
  /** Rows shown during the reading animation; weight = pages. Group rows fold many files. */
  rows: { label: string; pages: number; group?: boolean }[]
  steps: string[]          // "Hittar projektuppgifter", "Bygger kalkylen · 80 poster i 12 moment", ...
  summary: string[]        // short lines after reading
}

export type AnbudFieldKind = 'price' | 'text' | 'number' | 'pct' | 'readonly'
export interface AnbudField {
  id: string; label: string; kind: AnbudFieldKind
  value?: string           // prefilled readonly value (hours, weeks), never a price
  hours?: number           // hours shown beside a price field
  unit?: string; help?: string
  cell?: string            // answer destination, including original sheet index for a workbook
  src?: Ref                // printed label or row heading, independent of the destination
  columnSrc?: Ref          // printed column heading when several cells share the row
  valueSrc?: Ref           // where the tender states value; a pipeline result fills a field only with one
}
export interface AnbudSection {
  id: string; title: string; intro?: string
  fields?: AnbudField[]
  lines?: string[]         // plain text lines (Ingår / Ingår ej, villkor)
  quote?: { text: string; ref: Ref }  // e.g. grant note, quoted
}
export interface AnbudSpec {
  title: string            // Anbud or Offert
  docTitle: string         // title on the exported document
  recipient: string        // anonymised client
  sections: AnbudSection[]
  exports: ('xlsx-form' | 'xlsx-calc')[]
}

export interface Meta {
  id: ProjectId
  name: string             // the project's name, as the tender writes it
  client: string           // the client, as the tender names it
  kind: string             // the kind of work, as the tender states it, or "" when it does not
  place?: string
  deadline: string         // ISO date, anbud/offert due
  contract: string         // the form of contract, as the tender states it, or "" when it does not
  role: string             // the electrician's role in the contract, as the tender states it, or "" when it does not
  status: string           // set by code (pipeline/check.py), never by the model
  kpi: { label: string; count: number }  // e.g. {label:'lägenheter', count:82}
  addedAt: string          // ISO datetime shown as "läst"
}

export interface ProjectBundle {
  meta: Meta
  files: FileEntry[]
  docs: Doc[]
  unrendered?: { label: string; files: number; note: string }[]
  sections: Section[]
  posts: Post[]
  settings: SettingGroup[]
  crew: { mont: number; hoursPerWeek: number }
  flags: Flag[]
  krav: Krav[]
  checklist: CheckItem[]
  tables: Table[]          // Mängdunderlag and schedules
  products: Product[]
  overview: { scopeIn: string[]; scopeOut: string[]; lead: string }
  reading: ReadingSpec
  fill: FillField[]
  anbud: AnbudSpec
  copy: Record<string, string>
  search: { suggest: string[] }
  /** Generated by scripts/el-ord.ts: el words on pages of other disciplines, { [doc]: { [page]: words } }. */
  elOrd?: Record<string, Record<string, string[]>>
  /** Room and flat counts the quantities are built from ({ lgh, kok, bad, wc, sov, bv }); used to check krav against the calc. */
  counts?: Record<string, number>
  /** Where the krav were read: "ur el-beskrivningen", "i beskrivningen". */
  kravSrc?: string
  /** Documents not yet read for krav, by name. */
  kravNotRead?: string[]
}

/** Generated by the pipeline: public/b/<id>/manifest.json */
export interface Manifest {
  id: ProjectId
  docs: Record<string, {
    pages: number
    ar: number[]           // height / width per page
    lines: boolean         // public/b/<id>/lines/<doc>.json exists
    dzi?: string           // "tiles/<doc>.dzi" (deepzoom docs)
    sym?: string           // "sym/<doc>.json"
    table?: string         // "tables/<doc>.json"
    px?: [number, number]  // full image size in px (deepzoom)
    ocr?: number[]         // pages (from 1) whose text the pipeline read from the picture
  }>
}

/** public/b/<id>/lines/<doc>.json: one array per page of [x, y, w, h, text] in %. */
export type LinesFile = [number, number, number, number, string][][]

/** public/b/<id>/sym/<doc>.json */
export interface SymFile {
  legend: { code: string; label: string; count: number; color?: string; src?: Ref }[]
  /** [x, y, w, h, legendIndex, status] status 0 = Räknad, 1 = Förslag */
  boxes: [number, number, number, number, number, 0 | 1][]
  presets: { id: string; label: string; rect: Rect }[]
}

/** public/b/<id>/tables/<doc>.json */
export interface TableFile { sheets: { name: string; cols: string[]; rows: (string | number | null)[][] }[] }

// End of reader prompt. The quality pass adds these optional fields.
export interface Krav {
  rowContext?: Ref // wider table excerpt, separate from the model's evidence
}

export interface Product {
  materialIds?: string[] // material requirements covered by this purchase, when recorded
  estimate?: Post['estimate']
}

export interface ProjectBundle {
  qualityReview?: QualityReview
  /** What estim could not count, as the total, the Excel file and the export dialog say it. Only when something is
   * missing. The posts of a missing section are outside the total, with no unit. */
  uncounted?: string
}

export type ReviewReason = 'unassigned' | 'purchase' | 'outside' | 'missing' | 'zero' | 'base'
export interface QualityReview {
  /** Frozen at delivery. An edit or sign-off changes neither the original warning nor its evidence. */
  unresolved: Record<string, ReviewReason>
  missingMaterials: Record<string, string[]>
  calculations?: Record<string, QuantityCalculation>
  unresolvedTallies: number
  undocumentedAssumptions: number
  assumedPurchases: number
}

/** Reading-time check from pipeline/calculations.py. A null total leaves the parts uncombined. */
export interface QuantityCalculation {
  status: 'supported' | 'open'
  code: string
  reason: string
  proposed: number | null
  unit: string
  total: number | null
  delta: number | null    // proposed minus total, independent of any check counts
  parts: {
    index: number
    row?: string          // exact counts row, independent of index
    role: 'add' | 'check' | 'other' | 'open'
    action: string; item: string; spec: string; location: string
    what: string; n: number | null; unit: string
  }[]
}
