/** Bilhallen Kv. Kolven: ombyggnad i drift, totalentreprenad med riktpris 50/50. 102 files, 80 posts in 12 moment. */
import type { FileEntry, ProjectBundle } from '../../types/bundle'
import { computeCalc } from '../../lib/calc'
import type { ProjState } from '../../state/store'
import filesJson from './gen/files.json'
import { docs } from './docs'
import { AREAS, posts, sections } from './posts'
import { checklist, flags, krav, questions, risks, terms } from './content'
import { tables } from './tables'
import { anbudSpec, fill, readingSpec } from './anbud'

const files = filesJson as FileEntry[]
const EMPTY: ProjState = { overrides: {}, settings: {}, reviewed: {}, pageReviewed: {}, accepted: {}, sent: {}, anbud: {}, checklist: {} }

const base = {
  meta: {
    id: 'kolven' as const,
    name: 'Bilhallen Kv. Kolven',
    client: 'Mälardalens Bil AB',
    kind: 'Ombyggnad i drift',
    place: 'Verkstadsvägen 4, Mälardalen',
    deadline: '2026-12-21',
    questionsDeadline: '2026-12-07',
    contract: 'Totalentreprenad, riktpris 50/50',
    role: 'Underentreprenör el',
    status: 'Under kalkyl',
    kpi: { label: 'filer', count: 102 },
    addedAt: '2026-12-07T08:40:00',
  },
  files,
  docs,
  sections,
  posts,
  settings: [
    { id: 'bem', label: 'Bemanning', items: [{ id: 'mont', label: 'Montörer', value: 4, unit: 'st', min: 1, max: 12, step: 1, help: 'Veckor = timmar delat med montörer × 40 h' }] },
  ],
  crew: { mont: 4, hoursPerWeek: 40 },
  questions,
  risks,
  terms,
  flags,
  krav,
  checklist: checklist(posts),
  tables,
  products: [],
  overview: {
    lead: 'Ombyggnad av bilhall med verkstäder och försäljning, ca 9 500 m² i 11 etappytor medan verksamheten pågår. Totalentreprenad med riktpris och 50/50-delning, el som underentreprenör.',
    scopeIn: [
      'Projektering till bygghandling, Febdok och belysningsberäkning · E-BSK s. 3–4',
      'Alla armaturer på plan 1 och 2 byts till LED, DALI och Plejd med all programmering · E-BSK s. 4, 17',
      'Nya centraler A1J, A1F och A1P, uppsäkring av A1D · E-BSK s. 13',
      'Golvboxar, rör i platta och kanalisation i försäljningsytorna · E-BSK s. 10–11',
      'Kraft till verkstadsplatser, 4 laddare 11 kW och förberedande matningar · E-BSK s. 6, 12',
      'Tillfällig matning till Tanka vid centralbyte · E-BSK s. 12, 22',
      'Provning, relationshandlingar och 4 servicebesök under garantin · E-BSK s. 24–28',
    ],
    scopeOut: [
      'Demontering av installationer som inte återanvänds, annan entreprenad · E-BSK s. 22',
      'Håltagning över 30 mm och spårning, BE · E-BSK s. 6, 10',
      'Elcentral i VPS-stationerna, BE · E-BSK s. 12',
      'Restaurang, Carspect och leveransverkstad · E-BSK s. 3',
      'Laddboxar och L6i levereras av verksamheten · E-BSK s. 12, Bilaga 1 s. 4',
      'Datanät och ny elservice är sidoentreprenader · AF s. 7',
    ],
  },
  reading: readingSpec(files),
  fill,
  copy: {
    statedLabel: 'Står i underlaget eller är räknat ur ritning',
    questionsDeadline: 'Sista dag för frågor: 7 dec 2026 (AFB.23)',
    risksSummary: 'Utöver kalkylen: +130 till +1 777 h',
    termsTitle: 'Villkor i AF',
    checklistTitle: 'Poster utan ritning',
    checklistSub: 'Det som inte syns på ritningen men ska med.',
    riktprisNote: 'Fördelningen per område är antagen: Definition av områden är en bild utan text.',
    centralNote: 'E-BSK s. 13 kräver kostnad per central.',
    legendSource: 'Armaturförteckning · Bilaga 1 s. 3',
    exportFormName: 'Anbudsformulär_Kolven.xlsx',
  },
  search: { suggest: ['Tanka', 'L1i', 'A1J', 'restaurang', 'vite', 'Plejd', 'nödbelysning', 'VPS'] },
}

// Riktpris helper: hours per area from the calc (posts carry area shares), projektering shown separately.
const calc = computeCalc({ ...base, anbud: { title: '', docTitle: '', recipient: '', sections: [], exports: [] } } as ProjectBundle, EMPTY)
const areaHours: Record<string, { h: number; proj: number }> = {}
for (const a of AREAS) areaHours[a.id] = { h: 0, proj: 0 }
for (const p of posts) {
  const c = calc.posts[p.nr]
  if (!c?.inTotal || !p.area) continue
  for (const [k, share] of Object.entries(p.area)) { areaHours[k].h += c.h * share; if (p.sec === '1') areaHours[k].proj += c.h * share }
}
// Round per area so the rows add up to the rounded total (largest remainder).
{
  const ids = AREAS.map((a) => a.id)
  const target = Math.round(ids.reduce((s, k) => s + areaHours[k].h, 0))
  const floor = ids.map((k) => Math.floor(areaHours[k].h))
  let rest = target - floor.reduce((s, v) => s + v, 0)
  const order = ids.map((k, i) => [i, areaHours[k].h - floor[i]] as const).sort((x, y) => y[1] - x[1])
  for (const [i] of order) { if (rest <= 0) break; floor[i]++; rest-- }
  ids.forEach((k, i) => { areaHours[k].h = floor[i] })
}
const opt = (nr: string) => { const p = posts.find((x) => x.nr === nr)!; return Math.round((p.q ?? 0) * p.t) }

const bundle: ProjectBundle = { ...base, anbud: anbudSpec(areaHours, opt('A'), opt('B')) }
export default bundle
