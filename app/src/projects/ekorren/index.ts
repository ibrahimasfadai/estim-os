// Kv. Ekorren – stambyte. 82 lägenheter i fyra etapper, kvarboende i övrig byggnad.
import type { AnbudField, ProjectBundle, Ref, Table } from '../../types/bundle'
import files from './gen/files.json'
import elOrd from './gen/el-ord.json'
import { DOCS } from './docs'
import { FLATS, LOKALER } from './register'
import { COUNTS, POSTS, SECTIONS } from './posts'
import { CHECKLIST, FLAGS, KRAV, PRODUCTS } from './content'
import { fmtH, fmtNum } from '../../lib/format'

// ---------------------------------------------------------------- default hours (no estimator changes)
/** Hours per post with the bundle defaults: q × t, % posts after the others in bundle order. */
function defaultHours() {
  const h: Record<string, number> = {}
  const sec: Record<string, number> = {}
  const put = (nr: string, s: string, v: number) => { h[nr] = v; sec[s] = (sec[s] ?? 0) + v }
  for (const p of POSTS) if (!p.pctOf) put(p.nr, p.sec, p.lvl === 'EXT' || p.outside || p.q == null ? 0 : (p.estimate?.q ?? p.q) * p.t)
  for (const p of POSTS) if (p.pctOf) {
    const base = (p.pctOf.secs ?? []).reduce((a, k) => a + (sec[k] ?? 0), 0) + (p.pctOf.posts ?? []).reduce((a, n) => a + (h[n] ?? 0), 0)
    put(p.nr, p.sec, base * p.t)
  }
  const total = Object.values(sec).reduce((a, v) => a + v, 0)
  return { h, sec, total }
}
const H = defaultHours()
export const TOTAL = H.total

// ---------------------------------------------------------------- etapper and bemanning
/** Site hours per flat: everything except projektering/dokumentation (9) and the lokaler (5). */
const perFlat = (H.total - (H.sec['9'] ?? 0) - (H.sec['5'] ?? 0)) / COUNTS.lgh
const HPW = 40
const ETAPPER = [
  { id: 'e1', label: 'Etapp 1', where: 'Ekorrgatan 38 och 38 A, del', period: 'v 10–25 2027', gross: 16, off: 'påsk, Kristi himmelsfärd, midsommar', net: 15, crew: 4 },
  { id: 'e2', label: 'Etapp 2', where: 'Ekorrgatan 38 och 38 A, del', period: 'v 26–42 2027', gross: 17, off: 'semester v 28–31', net: 13, crew: 6 },
  { id: 'e3', label: 'Etapp 3', where: 'Ekorrgatan 36', period: 'v 43 2027–v 7 2028', gross: 17, off: 'jul och nyår', net: 15, crew: 6 },
  { id: 'e4', label: 'Etapp 4', where: 'Ekorrgatan 34', period: 'v 8–24 2028', gross: 17, off: 'påsk, 1 maj, Kristi himmelsfärd', net: 16, crew: 6 },
].map((e) => {
  const n = FLATS.filter((f) => f.etapp.split('–')[0] === e.id.slice(1)).length
  const h = n * perFlat
  const w = (m: number) => h / (m * HPW)
  const ids = FLATS.filter((f) => f.etapp.split('–')[0] === e.id.slice(1)).map((f) => f.id)
  return { ...e, ids, lgh: n, h, w4: w(4), w5: w(5), w6: w(6), weeks: Math.ceil(w(e.crew)) }
})
const lokH = H.sec['5'] ?? 0
const LOK_WEEKS = Math.ceil(lokH / HPW)
const d1 = (n: number) => fmtNum(n, 1)

// ---------------------------------------------------------------- Mängdunderlag
const objRow = (id: string, label = 'Lägenhetsförteckning'): Ref => ({ d: 'obj', p: 1, rows: [id], label })
const planOf = (page: number) => (page === 8 ? 'A-plan vind' : `A-plan ${page - 1}`)

const T_LGH: Table = {
  id: 'lgh', title: 'Lägenheter',
  note: '82 lägenheter ur lägenhetsförteckningen. Typkoden är avläst på arkitektens plan för varje våning. Antal sovrum är antal rum minus vardagsrummet, halvrum räknas som sovrum. Brandvarnare: en per 60 m², avrundat uppåt per lägenhet.',
  cols: [
    { k: 'adr', label: 'Adress', w: 130 }, { k: 'nr', label: 'Lgh', w: 52 }, { k: 'plan', label: 'Plan', num: true, w: 44 },
    { k: 'typ', label: 'Typ', w: 120 }, { k: 'm2', label: 'm²', num: true, w: 48 }, { k: 'sov', label: 'Sovrum', num: true, w: 58 },
    { k: 'kok', label: 'Kök', num: true, w: 40 }, { k: 'bad', label: 'WC/dusch', num: true, w: 66 }, { k: 'wc', label: 'WC', num: true, w: 36 },
    { k: 'bv', label: 'Brandv.', num: true, w: 56 }, { k: 'kod', label: 'Typkod', w: 170 }, { k: 'etapp', label: 'Etapp', w: 52 },
  ],
  rows: FLATS.map((f) => ({
    id: f.id,
    cells: { adr: f.adr, nr: f.nr, plan: f.plan, typ: f.typ, m2: f.m2, sov: f.sov, kok: f.kok, bad: f.bad, wc: f.wc, bv: f.bv, kod: f.seen ? f.kod : 'EJ LGH på planen', etapp: f.etapp },
    lvl: f.seen ? 'R' : 'A',
    refs: [{ d: 'plan', p: f.page, r: [f.rect], label: planOf(f.page) }, objRow(f.id)],
    posts: ['2.1', '2.2', '2.3', '2.4', '2.5', '4.1'],
  })),
}

const T_LOK: Table = {
  id: 'lokaler', title: 'Lokaler',
  note: 'Nio lokaler i lägenhetsförteckningen. AF och el-beskrivningen säger 6. Två lokaler har nummer 2004 och en saknar nummer.',
  cols: [{ k: 'nr', label: 'Nr', w: 60 }, { k: 'adr', label: 'Adress', w: 220 }, { k: 'plan', label: 'Plan', w: 60 }, { k: 'm2', label: 'm²', num: true, w: 60 }],
  rows: LOKALER.map((l) => ({ id: l.id, cells: { nr: l.nr, adr: l.adr, plan: l.plan === 'NB' ? 'Bottenplan' : 'Källare', m2: l.m2 }, lvl: 'R', refs: [objRow(l.id)], posts: ['5.1', '5.2'] })),
}

const planRefs = (pick: (f: (typeof FLATS)[number]) => boolean): Ref[] =>
  [...new Set(FLATS.filter((f) => f.seen && pick(f)).map((f) => f.page))].sort((a, b) => a - b)
    .map((p) => ({ d: 'plan', p, r: FLATS.filter((f) => f.page === p && f.seen && pick(f)).map((f) => f.rect), label: planOf(p) }))

const T_RUM: Table = {
  id: 'rum', title: 'Rum per typ',
  note: 'Antalen som typrummen och tilläggen räknas på.',
  cols: [{ k: 'what', label: 'Mängd', w: 200 }, { k: 'n', label: 'Antal', num: true, w: 70 }, { k: 'src', label: 'Underlag', w: 330 }, { k: 'post', label: 'Post', w: 70 }],
  rows: [
    { id: 'kok', cells: { what: 'Kök och kokvrå', n: COUNTS.kok, src: 'En per lägenhet, lgh 1702 på Ekorrgatan 34 har två (K14 och K16)', post: '2.1' }, lvl: 'R', refs: planRefs((f) => f.kok > 1), posts: ['2.1', '3.1'] },
    { id: 'bad', cells: { what: 'WC/dusch', n: COUNTS.bad, src: 'Badrumstyp B i typkoden. Fem lägenheter har två badrum', post: '2.2' }, lvl: 'R', refs: planRefs((f) => f.bad > 1), posts: ['2.2', '3.2'] },
    { id: 'sov', cells: { what: 'Sovrum och halvrum', n: COUNTS.sov, src: 'Antal rum i lägenhetsförteckningen minus vardagsrum', post: '2.3' }, lvl: 'R', refs: [{ d: 'obj', p: 1, label: 'Lägenhetsförteckning' }], posts: ['2.3'] },
    { id: 'vard', cells: { what: 'Vardagsrum', n: COUNTS.lgh, src: 'Ett per lägenhet', post: '2.4' }, lvl: 'R', refs: [{ d: 'obj', p: 1, label: 'Lägenhetsförteckning' }], posts: ['2.4'] },
    { id: 'hall', cells: { what: 'Hall', n: COUNTS.lgh, src: 'En per lägenhet', post: '2.5' }, lvl: 'R', refs: [{ d: 'obj', p: 1, label: 'Lägenhetsförteckning' }], posts: ['2.5'] },
    { id: 'wc', cells: { what: 'Separat WC', n: COUNTS.wc, src: 'WC-typ W1 eller W2 i typkoden', post: '3.3' }, lvl: 'R', refs: planRefs((f) => f.wc > 0), posts: ['3.3'] },
    { id: 'tri', cells: { what: 'Trinettkök', n: COUNTS.tri, src: 'Typkod T1, lägenheter med +U på plan 5 och 6', post: '3.4' }, lvl: 'R', refs: planRefs((f) => f.tri > 0), posts: ['3.4'] },
    { id: 'bv', cells: { what: 'Brandvarnare', n: COUNTS.bv, src: 'En per 60 m² enligt el-beskrivningen, avrundat uppåt per lägenhet. Ytor ur lägenhetsförteckningen.', post: '4.1' }, lvl: 'R', refs: [{ d: 'el', p: 15, q: 'en brandvarnare per 60m2.' }, { d: 'obj', p: 1, rows: FLATS.map((f) => f.id), label: 'Lägenhetsförteckning, ytor' }], posts: ['4.1'] },
  ],
}

const T_ETAPP: Table = {
  id: 'etapper', title: 'Etapper och bemanning',
  note: `Tidsplanen förskjuten till 2027–2028. ${d1(perFlat)} h per lägenhet på plats inklusive andel av allmänna delar, ${HPW} h per montör och vecka. Elarbetet ryms i ungefär tre fjärdedelar av etappens fönster, resten är rivning och bygg före och efter el.`,
  cols: [
    { k: 'etapp', label: 'Etapp', w: 70 }, { k: 'period', label: 'Period', w: 140 }, { k: 'lgh', label: 'Lgh', num: true, w: 44 },
    { k: 'h', label: 'Timmar', num: true, w: 66 }, { k: 'fonster', label: 'Fönster', w: 230 },
    { k: 'w4', label: '4 mont', num: true, w: 58 }, { k: 'w5', label: '5 mont', num: true, w: 58 }, { k: 'w6', label: '6 mont', num: true, w: 58 },
    { k: 'anbud', label: 'Anbud', w: 110 },
  ],
  rows: [
    ...ETAPPER.map((e) => ({
      id: e.id,
      cells: { etapp: e.label, period: e.period, lgh: e.lgh, h: fmtH(e.h), fonster: `${e.net} av ${e.gross} v, ${e.off}`, w4: d1(e.w4), w5: d1(e.w5), w6: d1(e.w6), anbud: `${e.weeks} v · ${e.crew} mont` },
      lvl: 'R' as const, refs: [{ d: 'tid', p: 1, label: 'Tidsplan etapper' }, { d: 'obj', p: 1, rows: e.ids, label: 'Lägenhetsförteckning' }],
    })),
    { id: 'lok', cells: { etapp: 'Lokaler', period: 'parallellt', lgh: 0, h: fmtH(lokH), fonster: 'deltid saknas i tidsplanen', w4: '', w5: '', w6: '', anbud: `${LOK_WEEKS} v · 1 mont` }, lvl: 'A' as const,
      refs: [{ d: 'af', p: 17, q: 'Ska redovisas per etapp, lokal och garage.' }], posts: ['5.1', '5.2', '5.3'] },
  ],
}

// ---------------------------------------------------------------- Anbud
const weekFields: AnbudField[] = [
  ...ETAPPER.map((e) => ({ id: `veckor-${e.id}`, label: `${e.label} · ${e.where}`, kind: 'readonly' as const, value: `${e.weeks} veckor`, hours: Math.round(e.h),
    help: `${e.crew} montörer, ${e.period}, ${e.off}`, src: { d: 'form', p: 1, q: 'Färdigställande tid, antal produktionsveckor' } })),
  { id: 'veckor-lok', label: 'Lokaler', kind: 'readonly', value: `${LOK_WEEKS} veckor`, hours: Math.round(lokH), help: '1 montör, parallellt med etapperna', src: { d: 'form', p: 1, q: 'Färdigställande tid, antal produktionsveckor' } },
]

const bundle: ProjectBundle = {
  elOrd,
  counts: COUNTS,
  kravSrc: 'ur el-beskrivningen',
  kravNotRead: ['Administrativa föreskrifter', 'Rambeskrivning bygg och VVS'],
  brands: [
    { match: 'vägguttag|bänkuttag|städuttag', name: 'ELKO eller Schneider', ref: { d: 'el', p: 26 }, eq: { d: 'el', p: 6, q: 'I beskrivningen angivna fabrikat gäller. Önskas likvärdigt materiel' } },
    { match: 'dimmer|strömställ', name: 'ELKO eller Schneider', ref: { d: 'el', p: 25 }, eq: { d: 'el', p: 6, q: 'I beskrivningen angivna fabrikat gäller. Önskas likvärdigt materiel' } },
  ],
  brandEq: { d: 'af', p: 7 },
  meta: {
    id: 'ekorren',
    name: 'Kv. Ekorren – stambyte',
    client: 'Fastighetsbolaget',
    kind: 'Stambyte, kvarboende',
    place: 'Stockholm',
    deadline: '2026-12-18',
    contract: 'Totalentreprenad ABT 06, fast pris',
    role: 'Underentreprenör el',
    status: 'Under kalkyl',
    kpi: { label: 'lägenheter', count: 82 },
    addedAt: '2026-12-03T10:15:00',
  },
  files,
  docs: DOCS,
  unrendered: [{ label: 'Originalritningar 1979–82', files: 566, note: 'skannade, utan text' }],
  sections: SECTIONS,
  posts: POSTS,
  settings: [
    { id: 'bem', label: 'Bemanning', items: [{ id: 'mont', label: 'Montörer', value: 6, min: 2, max: 10, step: 1, unit: 'st', help: '40 h per montör och vecka' }] },
    { id: 'mangd', label: 'Mängder', items: [{ id: 'lok', label: 'Antal lokaler', value: 9, min: 6, max: 9, step: 1, unit: 'st', help: 'Lägenhetsförteckningen har 9, AF och el-beskrivningen 6' }] },
  ],
  crew: { mont: 6, hoursPerWeek: HPW },
  flags: FLAGS,
  krav: KRAV,
  checklist: CHECKLIST,
  tables: [T_RUM, T_LGH, T_ETAPP, T_LOK],
  products: PRODUCTS,
  overview: {
    lead: '82 lägenheter i fyra etapper med kvarboende i övrig byggnad. Rummen är räknade per typrum i Sektionsdata El, antalen kommer ur lägenhetsförteckningen och arkitektens typkoder.',
    scopeIn: [
      'Rivning av all befintlig el och ny installation i 82 lägenheter',
      'Nya lägenhetscentraler, mätarplatser och huvudledningar 3x20A',
      'Golvvärme, handdukstork och badrumsskåp i alla badrum',
      'Centraler och huvudledningar till lokalerna',
      'Belysning i trapphus, källare, tvättstugor och garage',
      'Ny serviscentral och fastighetscentraler med 30 % reserv',
      'Ledningar för 8 laddplatser i garaget',
      'All håltagning och brandtätning för el',
      'Byggström och provisorier per etapp',
      'Bygghandlingar, provning, relationshandlingar och utbildning',
    ],
    scopeOut: [
      'Tele och kabel-TV behålls och skyddas',
      'Servisledningen läggs av nätägaren',
      'Timer på handdukstork är en option',
      'Avisering till boende och flytt sköts av totalentreprenören',
      'Mediacentral ingår inte, befintligt system behålls',
    ],
  },
  reading: {
    rows: [
      { label: 'Rambeskrivning el- och telesystem.pdf', pages: 33 },
      { label: 'Administrativa Föreskrifter Ekorren 2025-10-06.pdf', pages: 28 },
      { label: 'Rambeskrivning Ekorren 250918.pdf', pages: 17 },
      { label: 'Armaturspecifikation.pdf', pages: 3 },
      { label: 'Typrumsbeskrivning Hyresgästval 2025-10-06.pdf', pages: 5 },
      { label: '241209 ARK Ekorren 7 22 Översiktsplan typer per plan.pdf', pages: 8 },
      { label: '241209 ARK Ekorren 7 22 Kök Bad.pdf', pages: 41 },
      { label: 'K-Utlåtande håltagningar i bjälklag.pdf', pages: 1 },
      { label: 'Anbudsformulär Ekorren 250918.pdf', pages: 2 },
      { label: 'Offerterbjudande Ekorren 22 & 7 (1).pdf', pages: 2 },
      { label: 'Specifikation lägeheter och lokaler..xlsx', pages: 1 },
      { label: 'Tidsplan etapper Avisering.xlsx', pages: 1 },
      { label: 'Originalritningar 1979–82 · 566 filer', pages: 566, group: true },
    ],
    steps: ['Packar upp underlaget', 'Läser varje dokument', 'Hittar projektuppgifter', `Bygger kalkylen · ${POSTS.length} poster i ${SECTIONS.length} moment`, 'Kopplar posterna till underlaget'],
    summary: [
      `82 lägenheter i fyra etapper, ${COUNTS.kok} kök, ${COUNTS.bad} badrum och ${COUNTS.wc} separata WC ur A-planerna`,
      '1 handling saknas: brandskyddsbeskrivning',
      `${FLAGS.filter((f) => f.kind === 'motstrid').length} uppgifter går isär mellan dokumenten`,
    ],
  },
  fill: [
    { k: 'name', label: 'Projekt', value: 'Kv. Ekorren – stambyte', src: { d: 'af', p: 7, q: 'ANBUD Ekorren 7 & 22' }, srcLabel: 'AF s. 7 · anbudets märkning' },
    { k: 'client', label: 'Beställare', value: 'Fastighetsbolaget', src: { d: 'af', p: 3, q: 'Beställare' }, srcLabel: 'AF s. 3 · AFA.12 Beställare' },
    { k: 'addr', label: 'Adress', value: 'Ekorrgatan 34–38 och Hasselgatan 27, Stockholm', src: { d: 'el', p: 3, q: 'belägna på Ekorrgatan 34–38 och Hasselgatan 27 i Stockholm.' }, srcLabel: 'El s. 3 · orientering' },
    { k: 'contact', label: 'Frågor under anbudstiden', value: 'Projektledningen, per e-post', src: { d: 'af', p: 6, q: 'Frågor ska ställas till Projektledningen per mail.' }, srcLabel: 'AF s. 6 · AFB.35' },
    { k: 'deadline', label: 'Sista anbudsdag', value: '18 dec 2026', src: { d: 'af', p: 7, q: 'Anbud ska vara beställaren tillhanda senast' }, srcLabel: 'AF s. 7 · AFB.42' },
    { k: 'questions', label: 'Sista dag för frågor', value: '11 dec 2026', src: { d: 'af', p: 6, q: 'Sista dagen för frågor är' }, srcLabel: 'AF s. 6 · AFB.35' },
    { k: 'contract', label: 'Entreprenadform', value: 'Totalentreprenad ABT 06, fast pris', src: { d: 'af', p: 5, q: 'Fast pris utan indexering.' }, srcLabel: 'AF s. 5 · AFA.4 och AFA.5' },
    { k: 'role', label: 'Roll', value: 'Underentreprenör el', src: { d: 'af', p: 5, q: 'Totalentreprenad' }, srcLabel: 'Bedömt: AF upphandlar en totalentreprenör' },
  ],
  anbud: {
    title: 'Anbud',
    docTitle: 'Anbud el · Stambyte Ekorren 7 & 22',
    recipient: 'Fastighetsbolaget',
    sections: [
      { id: 'anbud', title: 'Anbud',
        quote: { text: 'Anbudet ska avse komplett pris för stambyte, badrumsfönster och lägenhetsrenoveringar enligt förfrågningsunderlag.', ref: { d: 'form', p: 1, q: 'Anbudet ska avse komplett pris för stambyte, badrumsfönster och' } },
        fields: [{ id: 'pris', label: 'Stambyte med lägenhetsrenovering', kind: 'price', unit: 'kr', help: 'Ert pris för el-delen', src: { d: 'form', p: 1, q: 'Stambyte med lägenhetsrenovering' } }] },
      { id: 'veckor', title: 'Antal produktionsveckor per etapp',
        intro: 'Veckorna kommer ur bemanningen mot varje etapps fönster i tidsplanen.',
        fields: weekFields },
      { id: 'apris', title: 'Á-prislista och påslag',
        intro: 'Reglerposter mot beställaren vid behov.',
        fields: [
          { id: 'elektriker', label: 'Elektriker', kind: 'price', unit: 'kr/tim', src: { d: 'form', p: 1, q: 'Elektriker' } },
          { id: 'pas8a', label: 'Påslag på kostnader enligt punkt 8a i ABT 06 kap 6 § 9', kind: 'pct', unit: '%', src: { d: 'form', p: 1, q: 'Påslag i procent på kostnader enligt punkt 8a i ABT' } },
          { id: 'pas8b', label: 'Påslag på kostnader enligt punkt 8b i ABT 06 kap 6 § 9', kind: 'pct', unit: '%', src: { d: 'form', p: 1, q: 'Påslag i procent på kostnader enligt punkt 8b i ABT' } },
        ],
        lines: ['Övriga yrkesgrupper i á-prislistan lämnas av respektive entreprenör.'] },
      { id: 'omfattning', title: 'Omfattning',
        lines: [
          'Ingår: rivning och ny elinstallation i 82 lägenheter, lokalernas centraler och huvudledningar, allmänna utrymmen, garage, servis- och fastighetscentraler, provisorier, håltagning och brandtätning, projektering, provning och dokumentation.',
          'Ingår inte: servisledning från nätägaren, tele och kabel-TV som behålls, timer på handdukstork.',
          'Förbehåll: befintlig kanalisation i rum och hall antas kunna nyttjas.',
        ] },
      { id: 'villkor', title: 'Villkor',
        lines: ['Fast pris utan indexering (AFA.5).', 'Anbudet gäller 60 dagar efter anbudstidens utgång (AFB.43).'],
        quote: { text: 'Vite per lägenhet med 3 500 kr för varje påbörjad vecka, detta vite jämkas ej.', ref: { d: 'af', p: 18, q: 'Vite per lägenhet med 3 500 kr för varje påbörjad vecka, detta vite jämkas ej.' } } },
      { id: 'avsandare', title: 'Anbudsgivare',
        fields: [
          { id: 'foretag', label: 'Företag', kind: 'text' },
          { id: 'orgnr', label: 'Organisationsnummer', kind: 'text' },
          { id: 'kontakt', label: 'Kontaktperson', kind: 'text' },
          { id: 'telefon', label: 'Telefon', kind: 'text' },
          { id: 'epost', label: 'E-post', kind: 'text' },
        ] },
    ],
    exports: ['xlsx-calc'],
  },
  copy: {
    anbSub: 'Stambyte med lägenhetsrenovering · Ekorrgatan 34–38, Stockholm',
    kravTitle: 'ska-krav i el-beskrivningen',
    exportPdf: 'Anbud (PDF)',
    projectLine: '82 lägenheter · 4 etapper · kvarboende',
    perFlat: `${fmtH(H.total / COUNTS.lgh)} h per lgh`,
    flatsNote: `${fmtH((H.sec['1'] + H.sec['2'] + H.sec['3'] + H.sec['4']) / COUNTS.lgh)} h per lgh i lägenheterna`,
    perRumRest: 'Fastighet, servis, provisorier och dokumentation',
    etappLead: 'Veckor per etapp mot bemanning. Semestern ligger i etapp 2.',
  },
  search: { suggest: ['handdukstork', 'kanalisation', 'brandvarnare', 'håltagning', 'lokaler', 'golvvärme', 'tvättstuga', 'laddplatser', 'garanti', 'etapp'] },
}

export default bundle
