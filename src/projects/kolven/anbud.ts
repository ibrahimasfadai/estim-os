/**
 * Kolven anbud: the client's own xlsx form (sheets "Anbudsformulär" and "Riktpris") plus cost per central,
 * which E-BSK s. 13 asks for. Hours are filled in; every price and the sender fields are typed by the estimator.
 */
import type { AnbudField, AnbudSpec, FileEntry, FillField, ReadingSpec } from '../../types/bundle'
import { AREAS, PER_CENTRAL } from './posts'

const ROLES: [id: string, label: string, rate: boolean][] = [
  ['ombud', 'Ombud', true],
  ['projektchef', 'Projektchef/arbetschef (nyckelperson)', true],
  ['projekteringsledare', 'Projekteringsledare (nyckelperson)', true],
  ['platschef', 'Produktionschef/platschef (nyckelperson)', true],
  ['installationssamordnare', 'Installationssamordnare (nyckelperson)', true],
  ['basp', 'BAS-P', false],
  ['basu', 'BAS-U', false],
  ['ovrigt1', 'Övrigt', true],
  ['ovrigt2', 'Övrigt', true],
]

export function anbudSpec(areaHours: Record<string, { h: number; proj: number }>, optA: number, optB: number): AnbudSpec {
  const formSrc = { d: 'form', p: 1, label: 'Anbudsformulär' }
  const riktpris: AnbudField[] = AREAS.map((a) => ({
    id: `rp-${a.id}`, label: `El · ${a.label}`, kind: 'price', unit: 'kr', hours: Math.round(areaHours[a.id]?.h ?? 0),
    help: `varav projektering ${Math.round(areaHours[a.id]?.proj ?? 0)} h`, src: formSrc,
  }))
  return {
    title: 'Anbud',
    docTitle: 'Anbud el · Bilhallen Kv. Kolven',
    recipient: 'Mälardalens Bil AB',
    sections: [
      {
        id: 'form', title: 'Anbudsformulär', intro: 'Beställarens flik Anbudsformulär, rad för rad. Båda flikarna ska fyllas i enligt AFB.31.',
        fields: [
          { id: 'foretag', label: 'Företagsnamn', kind: 'text', src: formSrc },
          { id: 'orgnr', label: 'Organisationsnummer', kind: 'text', src: formSrc },
          { id: 'kontakt', label: 'Kontaktperson under anbudstid', kind: 'text', src: formSrc },
          { id: 'kontakt-tel', label: 'Telefon', kind: 'text' },
          { id: 'kontakt-epost', label: 'E-post', kind: 'text' },
          { id: 'riktpris', label: 'Riktpris', kind: 'readonly', value: 'Summan av El-raderna under Riktpris', unit: 'kr', help: 'Räknas från fliken Riktpris' },
          { id: 'opt-a', label: 'Optioner i elhandling · A, matning apparatskåp AS01/AS02', kind: 'price', unit: 'kr', hours: optA, help: 'Exkl. arvode', src: { d: 'bsk', p: 5, q: 'strömförsörjning av apparatskåp tillhörande VVS på' } },
          { id: 'opt-b', label: 'Optioner i elhandling · B, hänvisningsarmaturer N1/N2', kind: 'price', unit: 'kr', hours: optB, help: 'Exkl. arvode', src: { d: 'bsk', p: 5, q: 'kostnad för hänvisningsarmaturer redovisas' } },
          { id: 'opt-kyla', label: 'Option: Kylanläggning enl. Rör', kind: 'readonly', value: 'Ingår ej i el' },
          { id: 'opt-elkyla', label: 'Option: El till kylanläggning enl. el', kind: 'readonly', value: 'Underlag saknas · fråga 5' },
          { id: 'opt-flakt', label: 'Option: Fläktluftsvärmare försäljning enl. rör', kind: 'readonly', value: 'Ingår ej i el' },
          { id: 'arvode-ue', label: 'Entreprenörsarvode UE enl. AFD.611', kind: 'pct', unit: '%' },
          { id: 'arvode-mat', label: 'Entreprenörsarvode material och varor enl. AFD.611', kind: 'pct', unit: '%' },
          { id: 'arvode-till', label: 'Entreprenörsarvode tillhandahållet material och varor enl. AFD.611', kind: 'pct', unit: '%' },
        ],
        lines: ['Utkast PIP-tidplan: projektering, inköp, produktion', 'CV inkl. referenspersoner för offererade nyckelpersoner', 'Utkast APD', 'Utkast huvudtidplan'],
      },
      {
        id: 'org', title: 'Organisation', intro: 'Fliken Anbudsformulär, rad 28–46. Namn och timpris per roll, exkl. arvode.',
        fields: ROLES.flatMap(([id, label, rate]): AnbudField[] => [
          { id: `org-${id}-namn`, label: `${label} · namn`, kind: 'text' },
          ...(rate ? [{ id: `org-${id}-kr`, label: `${label} · kr/tim`, kind: 'price' as const, unit: 'kr/tim' }] : []),
        ]),
      },
      {
        id: 'riktpris', title: 'Riktpris', intro: 'Fliken Riktpris, raden El per område. El-projekteringen ingår i El-raden. Timmarna är fördelade ur kalkylen efter rumsnamnen, eftersom Definition av områden är en bild.',
        fields: [
          ...riktpris,
          { id: 'rp-risk', label: 'Risker och möjligheter', kind: 'price', unit: 'kr', help: 'Se Risker: +130 till +1 777 h utöver kalkylen' },
        ],
      },
      {
        id: 'central', title: 'Kostnad per central', intro: 'Formuläret saknar rader för centraler. Redovisas som bilaga enligt E-BSK s. 13.',
        quote: { text: 'I anbud ska kostnad för respektive central redovisas separat.', ref: { d: 'bsk', p: 13, q: 'I anbud ska kostnad för respektive central redovisas separat.' } },
        fields: PER_CENTRAL.map((c) => ({ id: `central-${c.id}`, label: c.label, kind: 'price' as const, unit: 'kr', hours: c.hours, help: c.note })),
      },
    ],
    exports: ['xlsx-form', 'pdf', 'xlsx-calc', 'docx-questions'],
  }
}

export const fill: FillField[] = [
  { k: 'name', label: 'Projekt', value: 'Bilhallen Kv. Kolven', src: { d: 'af', p: 1, q: 'Ombyggnad Bilhallen Kolven' }, srcLabel: 'AF s. 1 · Ombyggnad Bilhallen Kolven' },
  { k: 'kund', label: 'Beställare', value: 'Mälardalens Bil AB', src: { d: 'af', p: 1, q: 'Mälardalens Bil AB' }, srcLabel: 'AF s. 1 · Beställare' },
  { k: 'addr', label: 'Adress', value: 'Verkstadsvägen 4, Mälardalen', src: { d: 'af', p: 3, q: 'Adress: Verkstadsvägen 4' }, srcLabel: 'AF s. 3 · AFA 22 Objektets läge' },
  { k: 'date', label: 'Sista anbudsdag', value: '2026-12-21', src: { d: 'af', p: 5, q: 'Anbud ska vara Beställaren tillhanda senast 2026-12-21.' }, srcLabel: 'AF s. 5 · AFB.32 Anbudstidens utgång' },
  { k: 'qdate', label: 'Sista dag för frågor', value: '2026-12-07', src: { d: 'af', p: 5, q: '10 arbetsdagar före angiven sista dag för inlämnande av' }, srcLabel: 'AF s. 5 · AFB.23, 10 arbetsdagar före anbudsdagen' },
  { k: 'roll', label: 'Er roll', value: 'Underentreprenör el', src: { d: 'af', p: 4, q: 'Totalentreprenad' }, srcLabel: 'Bedömt: AF upphandlar en totalentreprenör' },
  { k: 'form', label: 'Entreprenadform', value: 'Totalentreprenad, riktpris 50/50', src: { d: 'af', p: 4, q: 'enligt självkostnadsprincipen med riktpris.' }, srcLabel: 'AF s. 4 · AFB.13–14' },
]

export function readingSpec(files: FileEntry[]): ReadingSpec {
  const main = files.filter((f) => f.folder !== 'A')
  const a = files.filter((f) => f.folder === 'A')
  const aPages = a.reduce((s, f) => s + f.pages, 0)
  return {
    rows: [
      ...main.map((f) => ({ label: f.name, pages: f.pages })),
      { label: `A-ritningar · ${a.length} filer`, pages: aPages, group: true },
    ],
    steps: ['Hittar projektuppgifter', 'Bygger kalkylen · 80 poster i 12 moment', 'Kopplar posterna till källorna'],
    summary: [
      `${files.length} filer · ${files.filter((f) => !f.name.endsWith('.xlsx')).reduce((s, f) => s + f.pages, 0)} sidor och 1 Excel`,
      `EL ${files.filter((f) => f.folder === 'EL').length} · AF 1 · Övriga ${files.filter((f) => f.folder === 'Övriga handlingar').length} · A ${a.length}`,
      '825 L1i räknade på E-63F-01-1100',
      '6 handlingar saknas · 11 uppgifter går isär',
      '12 frågor till beställaren, sista dag 7 dec',
    ],
  }
}
