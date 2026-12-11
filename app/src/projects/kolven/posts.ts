/**
 * Kolven calc: 80 posts in 12 moment plus options A and B (outside the total). Hours only.
 * Source: storyboard-and-content.md section 2 (final post table) and kolven-blueprint.md.
 * Norm codes and values are checked against the private Sektionsdata reference.
 */
import type { Post, Ref, Section } from '../../types/bundle'

export const sections: Section[] = [
  { k: '1', name: 'Projektering och handlingar', scope: 'Bygghandlingar, beräkningar, scheman och relationshandlingar' },
  { k: '2', name: 'Etablering, byggström, provisorier', scope: 'Byggström per etappyta, provisoriska matningar, Tanka' },
  { k: '3', name: 'Rivning och förarbeten', scope: 'Frånkoppling, demontering, håltagning' },
  { k: '4', name: 'Centraler och huvudledningar', scope: 'A1J, A1F, A1P, A1D, omkoppling av grupper' },
  { k: '5', name: 'Kanalisation', scope: 'Stegar, armaturskenor, golvboxar, rör' },
  { k: '6', name: 'Belysning', scope: 'Armaturer enligt Bilaga 1 och armaturledningar' },
  { k: '7', name: 'Belysningsstyrning', scope: 'DALI, Plejd, sensorer, förregling, programmering' },
  { k: '8', name: 'Nödljus', scope: 'Handstrålkastare och provning' },
  { k: '9', name: 'Kraft', scope: 'Verkstadsplatser, laddare, uttag, förberedande matningar' },
  { k: '10', name: 'Tele', scope: 'RWC-larm och uttag vid LB-aggregat' },
  { k: '11', name: 'Kontroll och garanti', scope: 'Provning, besiktning, driftgenomgång, servicebesök' },
  { k: '12', name: 'Ledning och tillägg', scope: 'Tillägg, arbetsledning, samordning, byggmöten' },
]

// Riktpris areas (client's bid form, sheet "Riktpris", row 3)
export const AREAS = [
  { id: 'platverkstad', label: 'Plåtverkstad' },
  { id: 'serviceverkstad', label: 'Serviceverkstad' },
  { id: 'forsaljning-volvo', label: 'Försäljning Volvo' },
  { id: 'forsaljning-nissan', label: 'Försäljning Nissan' },
  { id: 'forsaljning-begagnat', label: 'Försäljning begagnat' },
  { id: 'lager', label: 'Lager' },
  { id: 'plan2', label: 'Plan 2' },
] as const
type AreaId = (typeof AREAS)[number]['id']
type Area = Partial<Record<AreaId, number>>

const mix = (...parts: [Area, number][]): Area => {
  const o: Area = {}
  for (const [a, w] of parts) for (const [k, v] of Object.entries(a) as [AreaId, number][]) o[k] = Math.round(((o[k] ?? 0) + v * w) * 1000) / 1000
  return o
}
const SERV: Area = { serviceverkstad: 1 }
const PLAT: Area = { platverkstad: 1 }
const PLAN2: Area = { plan2: 1 }
const FORS: Area = { 'forsaljning-volvo': 0.5, 'forsaljning-nissan': 0.25, 'forsaljning-begagnat': 0.25 }
/** L1i by zone on E-63F-01-1100: plåtverkstad 315, serviceverkstad and verkstad norr 307, tvätt/rekond 144, lager 59 */
const L1I: Area = { platverkstad: 0.382, serviceverkstad: 0.372, 'forsaljning-volvo': 0.087, 'forsaljning-nissan': 0.044, 'forsaljning-begagnat': 0.044, lager: 0.071 }
const CENTRALS: Area = mix([SERV, 0.45], [FORS, 0.3], [PLAN2, 0.25])
/** Shared work (projektering, etablering, kontroll, tillägg): solved so that the El row per area matches the riktpris split. */
export const COMMON: Area = { platverkstad: 0.122, serviceverkstad: 0.243, 'forsaljning-volvo': 0.248, 'forsaljning-nissan': 0.126, 'forsaljning-begagnat': 0.122, lager: 0.071, plan2: 0.068 }

const F11 = 'e-63f-01-1100'
const F10 = 'e-63f-01-1110'
const F09 = 'e-63f-01-1090'
const K11 = 'e-63-01-1100'
const K10 = 'e-63-01-1110'
const C11 = 'e-61-01-1100'
const sym = (d: string, codes: string[], label?: string): Ref => ({ d, p: 1, sym: { codes }, ...(label ? { label } : {}) })

type P = Omit<Post, 'sec' | 'refs'> & { refs?: Ref[] }
const sec = (k: string, list: P[]): Post[] => list.map((p) => ({ ...p, sec: k, refs: p.refs ?? [], area: p.area ?? COMMON }))

export const posts: Post[] = [
  ...sec('1', [
    { nr: '1.1', name: 'Bygghandlingar kraft, belysning, kanalisation, tele plan 09–11', q: 9, unit: 'ritn', t: 28, lvl: 'A', basis: '9 A0+-blad, ca 28 h per blad. Systemhandlingarna från elkonsulten finns som grund.', ingar: 'Bygghandlingar enligt SIS Bygghandling, Magicad/IFC',
      refs: [{ d: 'bsk', p: 3, q: 'I entreprenaden ingår att projektera och utföra kompletta' }, { d: 'bsk', p: 26, q: 'Bygghandlingar enligt SIS Bygghandling' }, { d: 'hf', p: 1, q: 'Kraft källarplan plan 09' }, { d: 'e-63-01-1090', p: 1, q: '1-PLANER 1:100 A0+' }] },
    { nr: '1.2', name: 'Belysningsberäkning, Febdok, selektivitet', q: 1, unit: 'st', t: 80, lvl: 'A', basis: 'Luxkrav per rumstyp i E-BSK s. 18–19 och dimensionering i Febdok för hela anläggningen.',
      refs: [{ d: 'bsk', p: 4, q: 'ska utföras i Febdok eller' }, { d: 'bsk', p: 18, q: 'Belysningen programmeras till 1000lux vid verkstadsplatserna' }] },
    { nr: '1.3', name: 'Enlinjescheman och centralritningar A1F, A1J, A1P', q: 3, unit: 'st', t: 12, lvl: 'B', basis: '12 h per central. Preliminärt schema för A1J finns i Bilaga 2.', area: CENTRALS,
      refs: [{ d: 'bsk', p: 26, q: 'Enlinjescheman och montageritningar över nya eller ombyggda' }, { d: 'bsk', p: 13, q: 'A1F (Kundmottagning)' }, { d: 'bil2', p: 1, q: 'ENLINJESCHEMA' }] },
    { nr: '1.4', name: 'Inventering befintliga gruppcentraler', q: 20, unit: 'h', t: 1, lvl: 'B', basis: 'Står i underlaget: 20 timmar.', noDrawing: true,
      refs: [{ d: 'bsk', p: 13, q: '20 timmar för inventering av samtliga' }] },
    { nr: '1.5', name: 'Projekteringsmöten, programmeringsunderlag DALI/Plejd', q: 1, unit: 'st', t: 52, lvl: 'A', basis: 'Antaget 12 möten × 3 h, plus 16 h programmeringsunderlag för larmzoner och Plejd.', noDrawing: true,
      refs: [{ d: 'af', p: 16, q: 'att kalla till och leda projekteringsmöten' }, { d: 'bsk', p: 17, q: 'Upprättande av programmeringsunderlag' }] },
    { nr: '1.6', name: 'Relationshandlingar, DoU, gruppförteckningar sv/eng', q: 1, unit: 'st', t: 84, lvl: 'A', basis: 'Relationsritningar 60 h och drift- och underhållsinstruktioner 24 h.', noDrawing: true,
      refs: [{ d: 'bsk', p: 27, q: 'Gruppförteckningar ska vara på svenska och engelska' }, { d: 'bsk', p: 27, q: 'Huvudledningsschema ska uppdateras.' }, { d: 'af', p: 15, q: 'Drift- & skötselinstruktioner' }, { d: 'af', p: 15, q: 'Relationsritningar' }] },
  ]),
  ...sec('2', [
    { nr: '2.1', name: 'Etablering och avetablering, delad bod', q: 1, unit: 'st', t: 24, lvl: 'A', basis: 'Bod delas med sidoentreprenörer, inget utrymme i byggnaden.', noDrawing: true,
      refs: [{ d: 'af', p: 23, q: 'Utrymmet kommer delas med sidoentreprenader.' }, { d: 'af', p: 23, q: 'Finns inte utrymme inom byggnad som kan tillhandahållas.' }] },
    { nr: '2.2', name: 'Byggcentraler', q: 4, unit: 'st', t: 6, lvl: 'A', basis: 'Antaget 4 byggcentraler à 6 h. El tas ur befintlig anläggning i mån av effekt.', noDrawing: true,
      refs: [{ d: 'af', p: 23, q: 'Entreprenören svarar för in- och urkoppling samt tillfälliga anordningar.' }, { d: 'af', p: 23, q: 'Entreprenören tillhandahålls el och vatten i mån av' }] },
    { nr: '2.3', name: 'Flytt av byggström och byggbelysning mellan etappytor', q: 11, unit: 'st', t: 5, lvl: 'R', basis: '5 h per flytt. 11 etappytor i etappindelningen: P1–P2, F1–F3, V1–V3, L1, R1–R2.', noDrawing: true,
      refs: [{ d: 'af', p: 8, q: 'Projektet kommer delas upp i etapper då verksamhet kommer' }, { d: 'etapp', p: 1, q: 'P1' }, { d: 'etapp', p: 2, q: 'R1' }, { d: 'etapp', p: 4, q: 'R2' }] },
    { nr: '2.4', name: 'Tillfällig matning Tanka-stationen vid centralbyte', q: 1, unit: 'st', t: 16, lvl: 'B', basis: 'Antaget två omkopplingar à 8 h, i samråd med beställaren.', ingar: 'Provisorisk matning, omkoppling tillbaka, samråd med beställaren', noDrawing: true,
      refs: [{ d: 'bsk', p: 12, q: 'Vid skifte av centraler ska matningen till Tanka stationen förläggas om' }, { d: 'bsk', p: 22, q: 'I EE ingår att under ombyggnation ombesörja en tillfällig anslutning' }] },
    { nr: '2.5', name: 'Provisoriska matningar, verksamhet i drift', q: 11, unit: 'st', t: 6, lvl: 'R', basis: '6 h per etappyta för att hålla verksamheten igång.', noDrawing: true,
      refs: [{ d: 'af', p: 8, q: 'verksamhet kommer pågå i byggnaden under hela projektet' }, { d: 'af', p: 25, q: 'förhindra avbrott i mediaförsörjning' }] },
    { nr: '2.6', name: 'Inbrotts- och brandlarm i drift', q: 1, unit: 'st', t: 16, lvl: 'A', basis: 'Omkopplingar och provisorier så att larmen fungerar under byggtiden.', noDrawing: true,
      refs: [{ d: 'af', p: 24, q: 'befintliga inbrottslarm och brandlarm fungerar under' }] },
  ]),
  ...sec('3', [
    { nr: '3.1', name: 'Frånkoppling, spänningslöst, märkning per etappyta', q: 11, unit: 'st', t: 4, lvl: 'R', basis: '4 h per etappyta.', noDrawing: true,
      refs: [{ d: 'bsk', p: 22, q: 'spänningslös samt märka på eventuella installationer som ska vara kvar' }] },
    { nr: '3.2', name: 'Demontering befintliga armaturer', q: 196, unit: 'st', t: 0.25, lvl: 'A', basis: 'Antal ur miljöinventeringen, som bara omfattar verkstadsdelen. Demontering anges ingå i annan entreprenad (E-BSK s. 22) men EE byter armaturerna (s. 16).',
      refs: [{ d: 'bsk', p: 16, q: 'byta ut befintliga armaturer till nya' }, { d: 'bsk', p: 22, q: 'Installationer som ej ska återanvändas ska demonteras i sin helhet' }], qtyRefs: [{ d: 'miljo', p: 5, q: '196 st' }] },
    { nr: '3.3', name: 'Farligt avfall, 392 lysrör', q: 1, unit: 'st', t: 8, lvl: 'B', basis: 'Sortering och avlämning av 392 lysrör, 8 h.', noDrawing: true,
      refs: [{ d: 'miljo', p: 5, q: '392 st' }, { d: 'af', p: 12, q: 'bortforsling av eget farligt avfall' }] },
    { nr: '3.4', name: 'Håltagning ≤ 30 mm inkl. brandtätning', q: 120, unit: 'st', t: 0.4, lvl: 'A', basis: 'Bedömt 120 genomföringar i brandcellsgränser och bjälklag, 0,4 h st.', noDrawing: true,
      refs: [{ d: 'bsk', p: 6, q: 'Håltagning upp till 30mm samt brandtätning' }] },
    { nr: '3.5', name: 'Utsättning håltagning > 30 mm, spårning', q: 1, unit: 'st', t: 16, lvl: 'A', basis: 'Utsättning åt BE och underlag för spårning i platta.', noDrawing: true,
      refs: [{ d: 'bsk', p: 6, q: 'I EE ingår utsättning av håltagningar vilka överskrider 30mm' }, { d: 'bsk', p: 10, q: 'underlag som redogör för omfattning av spårning i platta' }] },
  ]),
  ...sec('4', [
    { nr: '4.1', name: 'Ny central A1J Serviceverkstad, ny nisch, 2 fält', q: 1, unit: 'st', t: 24, lvl: 'B', norm: { code: '17.019', label: 'Central 12x3p, 21x1p', h: 10.28 }, add: { h: 13.72, label: 'två fält, ny nisch' }, area: SERV,
      refs: [{ d: 'bsk', p: 12, q: 'upprättas en ny nisch för ny central A1J' }, { d: 'bsk', p: 13, q: 'A1J (Serviceverkstad)' }, { d: 'bil2', p: 4, label: 'Bilaga 2 s. 4 · Centralredovisning A1J' }] },
    { nr: '4.2', name: 'Ny central A1F Kundmottagning', q: 1, unit: 'st', t: 10.28, lvl: 'B', norm: { code: '17.019', label: 'Central 12x3p, 21x1p', h: 10.28 }, area: FORS,
      refs: [{ d: 'bsk', p: 13, q: 'A1F (Kundmottagning)' }, { d: 'bsk', p: 13, q: 'I anbud ska kostnad för respektive central redovisas separat.' }] },
    { nr: '4.3', name: 'Ny central A1P Passage plan 2', q: 1, unit: 'st', t: 10.28, lvl: 'B', norm: { code: '17.019', label: 'Central 12x3p, 21x1p', h: 10.28 }, area: PLAN2,
      refs: [{ d: 'bsk', p: 13, q: 'A1P (Passage plan 2)' }] },
    { nr: '4.4', name: 'Omkoppling grupper till nya centraler', q: 85, unit: 'gr', t: 0.5, lvl: 'A', basis: 'Antaget ca 40 grupper i A1J, 25 i A1F och 20 i A1P, 0,5 h per grupp.', area: CENTRALS,
      refs: [{ d: 'bsk', p: 12, q: 'I anbud ingår omläggning av befintliga grupper som måste förlängas och flyttas' }] },
    { nr: '4.5', name: 'Förlängning och flytt av befintliga grupper', q: 30, unit: 'st', t: 1, lvl: 'A', basis: 'Bedömt 30 grupper som når fel nisch efter centralbytet.', area: CENTRALS,
      refs: [{ d: 'bsk', p: 12, q: 'I anbud ingår omläggning av befintliga grupper som måste förlängas och flyttas' }] },
    { nr: '4.6', name: 'A1D uppsäkring 50 → 63 A', q: 1, unit: 'st', t: 6, lvl: 'B', basis: 'Byte av säkringar och avslutning av huvudledning, 6 h.',
      refs: [{ d: 'bsk', p: 13, q: 'Central A1D och dess huvudledning bör säkras upp från 50A till 63A' }] },
    { nr: '4.7', name: 'Huvudledningar FXQJ 4x25/16, EXQJ 4x10/10 inkl. avslutning', q: 50, unit: 'm', t: 0.33, lvl: 'A', basis: 'Längd mätt mellan elrum och nya centraler på planerna, ca 50 m. Avslutningar ingår i h/m.',
      refs: [{ d: 'bsk', p: 14, q: 'I entreprenaden ska huvudledningar till nya gruppcentraler ingå.' }, { d: 'e-63-01-1090', p: 1, q: 'FXQJ 4x25/16 CU' }, { d: K10, p: 1, q: 'EXQJ 4X10/10' }] },
    { nr: '4.8', name: 'Fasadskyltar: grupper A1A, astro-ur, H-0-A', q: 3, unit: 'st', t: 6.33, lvl: 'R', basis: '3 matningar på ritningen, grupper i A1A, astronomiskt ur och kontaktorer.', area: FORS,
      refs: [{ d: 'bsk', p: 16, q: 'Nya grupper för fasadskyltar ska anslutas till A1A.' }, { d: K11, p: 1, q: 'TILL FASADSKYLTSBELYSNING' }] },
    { nr: '4.9', name: 'PE-skena, märkning, översiktsschema per central', q: 3, unit: 'st', t: 7.93, lvl: 'B', norm: { code: '9.108', label: 'Potentialutjämning mindre anl.', h: 3.93 }, add: { h: 4, label: 'märkning, översiktsschema' }, area: CENTRALS,
      refs: [{ d: 'bsk', p: 20, q: 'Vid respektive elcentral monteras en potentialutjämningsskena' }, { d: 'bsk', p: 22, q: 'Översiktsschema upprättas för varje ingående anläggning med ny central' }] },
  ]),
  ...sec('5', [
    { nr: '5.1', name: 'Kabelstege KS 200/400/600, TS 200', q: 300, unit: 'm', t: 0.48, lvl: 'A', norm: { code: '9.006', label: 'Kabelstege väggkonsol', h: 0.48 }, basis: 'Stegarna är ritade men längden står inte i text. Uppmätt ca 300 m på planen.', area: { platverkstad: 0.35, serviceverkstad: 0.4, lager: 0.1, 'forsaljning-volvo': 0.075, 'forsaljning-nissan': 0.0375, 'forsaljning-begagnat': 0.0375 },
      refs: [{ d: 'bsk', p: 11, q: 'Horisontal kanalisation utförs i huvudsak med kabelstegar' }, { d: C11, p: 1, q: 'KS 400' }, { d: C11, p: 1, q: 'TS 200' }] },
    { nr: '5.2', name: 'Vertikal stege', q: 25, unit: 'm', t: 0.9, lvl: 'A', norm: { code: '9.005', label: 'Kabelstege vertikal', h: 0.9 }, basis: '5 vertikala stråk. Ritningen anger UK 2800–4000 ÖFG för KS 600 och UK 2300–3800 ÖFG för TS 200. 5 m per stråk är antaget.', area: { platverkstad: 0.5, serviceverkstad: 0.5 },
      refs: [{ d: C11, p: 1, q: 'VERTIKAL KS 600' }, { d: C11, p: 1, q: 'UK= 2800 TILL 4000 ÖFG' }, { d: C11, p: 1, q: 'VERTIKAL TS 200' }, { d: C11, p: 1, q: 'UK= 2300 TILL 3800 ÖFG' }] },
    { nr: '5.3', name: 'Armaturskena AS 70, 16 sträckor', q: 320, unit: 'm', t: 0.2, lvl: 'A', basis: '16 sträckor AS 70 på ritningen, antaget ca 20 m per sträcka.', area: { platverkstad: 0.5, serviceverkstad: 0.5 },
      refs: [{ d: C11, p: 1, q: 'AS 70' }, { d: C11, p: 1, q: 'AS=ARMATURSKENA MÅTT ENLIGT RITNING' }] },
    { nr: '5.4', name: 'Vitlackerad kabelränna, försäljning', q: 120, unit: 'm', t: 0.5, lvl: 'A', basis: 'Bedömt 120 m där undertak saknas i försäljningsytorna.', area: FORS,
      refs: [{ d: 'bsk', p: 11, q: 'utförs kanalisation i huvudsak som vitlackerad kabelränna' }] },
    { nr: '5.5', name: 'Golvboxar GB1/GB2/GB3 inkl. ingjutning', q: 18, unit: 'st', t: 2.5, lvl: 'R', basis: '2,5 h per golvbox inklusive ingjutningsdetaljer.', area: FORS, qFrom: { doc: C11, codes: ['GB1', 'GB2', 'GB3'] },
      refs: [{ d: 'bsk', p: 10, q: 'I entreprenaden ska golvboxar redovisade på ritningar ingå' }, sym(C11, ['GB1', 'GB2', 'GB3'])] },
    { nr: '5.6', name: 'Rör i platta till golvboxar', q: 300, unit: 'm', t: 0.105, lvl: 'A', norm: { code: 'E1402580', label: 'Flexrör 16', h: 0.105 }, basis: 'Ca 17 m rör per golvbox.', area: FORS,
      refs: [{ d: 'bsk', p: 11, q: 'ska installationsrör förläggas i platta till golvboxar' }, { d: C11, p: 1, q: '2ST RÖR Ø25MM MELLAN GOLVBOXAR' }] },
    { nr: '5.7', name: 'Tomrör 2×Ø20 data till VPS (pos 10)', q: 39, unit: 'st', t: 0.8, lvl: 'R', basis: '0,8 h per position 10 på planen.', area: SERV, qFrom: { doc: C11, codes: ['10'] },
      refs: [{ d: C11, p: 1, q: '2 ST TOMRÖR Ø20 FÖR DATA TILL VPS ENLIGT' }, { d: C11, p: 1, q: 'DETALJ E-60-6-01' }] },
    { nr: '5.8', name: 'Uttagsstavar US', q: 5, unit: 'st', t: 3.34, lvl: 'R', norm: { code: '9.093', label: 'Uttagsstav', h: 3.34 }, area: PLAN2, qFrom: { doc: C11, codes: ['US'] },
      refs: [{ d: 'bsk', p: 11, q: 'Kanaler avser fönsterbänkskanaler samt uttagsstavar.' }, sym(C11, ['US'])] },
    { nr: '5.9', name: 'Dosor D/TV, rör för annan entreprenad (pos 3/9/11)', q: 58, unit: 'st', t: 0.55, lvl: 'R', qFrom: { doc: C11, codes: ['D', 'TV', '3', '9', '11'] }, basis: 'Snitt av dosa (Sektionsdata E1438249, 0,62 h) och rör utan dosa för annan entreprenad.',
      refs: [{ d: C11, p: 1, q: 'DOSA MONT. 300mm ÖFG FÖR NÄTVERKSUTTAG. 2ST RÖR' }, sym(C11, ['D', 'TV', '3', '9', '11'])] },
  ]),
  ...sec('6', [
    { nr: '6.1', name: 'L1i Sky OP 600×600 infälld DALI', q: 825, unit: 'st', t: 0.55, lvl: 'R', norm: { code: 'E7214576', label: 'Armatur', h: 0.41 }, add: { h: 0.14, label: 'infälld, DALI' }, area: L1I,
      ingar: 'Armatur i rasterundertak, säkerhetswire, DALI-anslutning. Lift över 3,5 m ligger i 12.3.', qFrom: { doc: F11, codes: ['L1i'] },
      refs: [sym(F11, ['L1i']), { d: 'bil1', p: 3, q: 'Sky OP' }, { d: 'bsk', p: 16, q: 'I Verkstadsytor ska belysning monteras infällt i undertak.' }] },
    { nr: '6.2', name: 'L2p/s/v Liteline IP65', q: 71, unit: 'st', t: 0.5, lvl: 'R', norm: { code: 'E7215547', label: 'Liteline', h: 0.41 }, add: { h: 0.09, label: 'pendel 4500 ÖFG' }, area: { serviceverkstad: 0.6, platverkstad: 0.2, lager: 0.2 }, qFrom: { doc: F11, codes: ['L2p', 'L2s', 'L2v'] },
      refs: [sym(F11, ['L2p', 'L2s', 'L2v']), { d: 'bil1', p: 3, q: 'Liteline IP65' }] },
    { nr: '6.3', name: 'L3k/L4k spotlight i skena, utan restaurang', q: 298, unit: 'st', t: 0.2, lvl: 'R', basis: '0,2 h för snäppfäste och riktning. De 8 L3k i restaurangen på plan 11 är inte medräknade.', area: FORS, qFrom: { doc: F11, codes: ['L3k', 'L4k'] },
      refs: [sym(F11, ['L3k', 'L4k']), { d: 'bil1', p: 3, q: 'Glamox S90-SPOT WH 3500' }, { d: 'bsk', p: 16, q: 'riktbara spotlights i kontaktskenor' }] },
    { nr: '6.4', name: 'Kontaktskena KS1/KS2 DALI, 44 skenor', q: 260, unit: 'm', t: 0.35, lvl: 'A', basis: '44 skenor på ritningen. Längden står inte i text, uppmätt ca 260 m.', area: FORS,
      refs: [{ d: 'bil1', p: 8, q: 'Kontaktskena DALI.' }], qtyRefs: [sym(F11, ['KS1', 'KS2'])] },
    { nr: '6.5', name: 'L5i Pleiad G4 downlight DALI', q: 25, unit: 'st', t: 0.32, lvl: 'R', norm: { code: '7173190402', label: 'Pleiad G4', h: 0.21 }, add: { h: 0.11, label: 'montageskiva' }, area: PLAN2, qFrom: { doc: F11, codes: ['L5i'] },
      refs: [sym(F11, ['L5i']), { d: 'bil1', p: 4, q: 'Pleiad G4 205' }] },
    { nr: '6.6', name: 'L6i Cube DS, levereras av verksamheten', q: 39, unit: 'st', t: 0.3, lvl: 'R', basis: 'Montage och inkoppling, armaturen tillhandahålls. 0,3 h st.', area: FORS, qFrom: { doc: F11, codes: ['L6i'] },
      refs: [sym(F11, ['L6i']), { d: 'bil1', p: 4, q: 'Tillhandahålls av' }] },
    { nr: '6.7', name: 'L7–L13 trapphus, WC, lager, pentry, omklädning, förråd', q: 253, unit: 'st', t: 0.41, lvl: 'R', norm: { code: 'E7214576', label: 'Armatur', h: 0.41 }, area: { plan2: 0.35, lager: 0.2, serviceverkstad: 0.2, platverkstad: 0.1, 'forsaljning-volvo': 0.075, 'forsaljning-nissan': 0.0375, 'forsaljning-begagnat': 0.0375 },
      note: 'Räknat på tre blad: plan 10 136, plan 11 106, plan 09 11.',
      refs: [{ d: 'bil1', p: 5, q: 'A20-S420' }],
      qtyRefs: [sym(F11, ['L7t', 'L7v', 'L8v', 'L9t', 'L9s', 'L9p', 'L10t', 'L12t'], 'E-63F-01-1100'), sym(F10, ['L7t', 'L7v', 'L8v', 'L9p', 'L10t', 'L11t', 'L12t', 'L13t'], 'E-63F-01-1110'), sym(F09, ['L7t', 'L7v', 'L12t', 'L13t'], 'E-63F-01-1090')] },
    { nr: '6.8', name: 'L15p pendel kontor', q: 25, unit: 'st', t: 0.8, lvl: 'R', norm: { code: '7116676402', label: 'Pendel Itza Beta', h: 0.8 }, area: PLAN2, qFrom: { doc: F11, codes: ['L15p'] },
      refs: [sym(F11, ['L15p']), { d: 'bil1', p: 7, q: 'C80-PR1122' }] },
    { nr: '6.9', name: 'L14s, L16t EX, L17v bastu', q: 18, unit: 'st', t: 0.61, lvl: 'R', basis: 'Snitt av korridorarmatur, EX-armatur och bastuarmatur.', area: PLAN2,
      refs: [{ d: 'bil1', p: 7, q: 'Actor Ceiling' }, { d: 'bil1', p: 8, q: 'Heatwall' }],
      qtyRefs: [sym(F10, ['L14s', 'L17v'], 'E-63F-01-1110'), sym(F11, ['L16t'], 'E-63F-01-1100')] },
    { nr: '6.10', name: 'Armaturledningar EQLQ 3G1,5/5G1,5', q: 5700, unit: 'm', t: 0.045, lvl: 'A', norm: { code: 'E0461301', label: 'EQLQ 3G1,5', h: 0.045 }, area: { platverkstad: 0.3, serviceverkstad: 0.3, 'forsaljning-volvo': 0.1, 'forsaljning-nissan': 0.05, 'forsaljning-begagnat': 0.05, lager: 0.08, plan2: 0.12 },
      basis: 'L1i i rader 3 m per armatur (2 475 m), skenmatningar 44 × 15 m (660 m), övriga 431 armaturer 6 m per armatur (2 586 m).',
      refs: [{ d: 'bsk', p: 14, q: 'Gruppledningar ska vara mantlade och skärmade, av typ EQLQ.' }, { d: F11, p: 1, q: 'LEDNINGAR 3G1,5.' }] },
    { nr: '6.11', name: 'Miljöbelysning MB via relä', q: 6, unit: 'st', t: 0.8, lvl: 'R', basis: '2-vägsuttag med reläenhet, 0,8 h st.', area: FORS,
      refs: [{ d: 'bsk', p: 18, q: 'Uttag för miljöbelysning programmeras till on/off via inbrottslarm via reläenhet.' }],
      qtyRefs: [sym(F11, ['MB'], 'E-63F-01-1100'), sym(F10, ['MB'], 'E-63F-01-1110')] },
  ]),
  ...sec('7', [
    { nr: '7.1', name: 'DALI- och närvarosensorer', q: 20, unit: 'st', t: 0.22, lvl: 'R', norm: { code: 'E1301390', label: 'Närvarosensor', h: 0.22 }, area: { lager: 0.5, serviceverkstad: 0.5 },
      note: 'Sensorernas beteckningar är siffror och bokstäver som också används för annat. Antalet är ett förslag att granska på ritningen.',
      refs: [{ d: F11, p: 1, q: 'DALI-NÄRVAROSENSOR E1300234 ELLER' }, { d: 'bsk', p: 18, q: 'via närvarosensor' }] },
    { nr: '7.2', name: 'Återfjädrande strömställare', q: 40, unit: 'st', t: 0.53, lvl: 'A', norm: { code: '15.027', label: 'Vipptryckknapp', h: 0.53 }, basis: 'Bedömt 40 tryckknappar för manuell ljusreglering enligt rumsfunktionerna.',
      refs: [{ d: 'bsk', p: 17, q: 'utförs detta med återfjädrande' }] },
    { nr: '7.3', name: 'Plejd försäljning inkl. DAL-01', q: 1, unit: 'st', t: 32, lvl: 'B', basis: 'Zonindelning, DAL-01 och driftsättning, 32 h.', area: FORS,
      refs: [{ d: 'bsk', p: 17, q: 'installeras ett övergripande Plejd-system' }, { d: 'bsk', p: 17, q: 'Plejd DAL-01 används för att styra belysningsprodukter' }] },
    { nr: '7.4', name: 'Förregling mot inbrottslarm, nattlås', q: 8, unit: 'zon', t: 3, lvl: 'A', basis: 'Bedömt 8 larmzoner à 3 h.', area: { platverkstad: 0.3, serviceverkstad: 0.3, 'forsaljning-volvo': 0.15, 'forsaljning-nissan': 0.075, 'forsaljning-begagnat': 0.075, lager: 0.1 },
      refs: [{ d: 'bsk', p: 17, q: 'På plan 1 ska belysningen förreglas över inbrottslarm.' }, { d: 'bsk', p: 17, q: 'Dörrar avsedda för utrymning ska förses med nattlås.' }] },
    { nr: '7.5', name: 'Adressering och programmering DALI/Plejd', q: 1554, unit: 'st', t: 0.05, lvl: 'A', basis: 'Alla 1 554 armaturer i kalkylen, 0,05 h per adress.', noDrawing: true,
      refs: [{ d: 'bsk', p: 17, q: 'I entreprenaden ska all programmering av belysningssystem ingå.' }] },
    { nr: '7.6', name: 'Doslock plan 2', q: 30, unit: 'st', t: 0.1, lvl: 'A', basis: 'Bedömt 30 strömställarlägen som utgår på plan 2.', area: PLAN2,
      refs: [{ d: 'bsk', p: 16, q: 'Befintliga strömställarlägen som demonteras ska täckas med doslock.' }] },
  ]),
  ...sec('8', [
    { nr: '8.1', name: 'Handstrålkastare med nöddrift, elrum', q: 1, unit: 'st', t: 0.15, lvl: 'B', norm: { code: 'E7300081', label: 'Handlampa nöddrift', h: 0.15 },
      refs: [{ d: 'bsk', p: 19, q: 'Elrum förses med nödbelysning i form av handstrålkastare.' }] },
    { nr: '8.2', name: 'Provning nödbelysning skarpt läge 1 h', q: 1, unit: 'st', t: 4, lvl: 'B', basis: 'En timmes prov plus förberedelse och protokoll.', noDrawing: true,
      refs: [{ d: 'bsk', p: 25, q: 'Utrymnings- och nödbelysning ska provas i skarpt läge i en timme' }] },
  ]),
  ...sec('9', [
    { nr: '9.1', name: 'Matning elbilsladdare 11 kW inkl. brytare', q: 4, unit: 'st', t: 5, lvl: 'B', basis: 'Grupp, kabel och säkerhetsbrytare per laddpunkt. Laddboxen levereras av verksamheten.', area: { 'forsaljning-volvo': 0.5, 'forsaljning-begagnat': 0.5 }, qFrom: { doc: K11, codes: ['EV'] },
      refs: [{ d: 'bsk', p: 12, q: 'strömförsörjning av 4st elbilsladdare 11kW ingå' }, sym(K11, ['EV'])] },
    { nr: '9.2', name: 'VPS-centraler 32 A, matning och avslutning', q: 8, unit: 'st', t: 4, lvl: 'R', basis: 'VPS-1 till VPS-8 på huvudledningsschemat, 4 h per central.', area: SERV,
      refs: [{ d: 'bsk', p: 12, q: 'centralerna säkras 32A' }, { d: 'e-63-8-01', p: 1, q: 'VPS-8' }] },
    { nr: '9.3', name: 'Verkstadsplatser: billyft och uttag', q: 21, unit: 'st', t: 1.5, lvl: 'R', basis: '9 enkla och 6 dubbla VPS-platser på kraftplanen, 1,5 h per plats.', area: SERV,
      refs: [{ d: 'bsk', p: 12, q: 'ingår att ansluta billyft och uttag tillhörande respektive verkstadsplats' }, { d: 'e-60-4-01', p: 1, q: 'UPPSTÄLLNING VPS' }, { d: K11, p: 1, q: 'VPS x2' }] },
    { nr: '9.4', name: 'Manöverpanel lyft 5G2,5', q: 5, unit: 'st', t: 2, lvl: 'R', basis: '5 manöverpaneler på ritningen, 2 h st.', area: SERV,
      refs: [{ d: K11, p: 1, q: 'MANÖVERPANEL LYFT 5G2,5' }] },
    { nr: '9.5', name: 'CEE 16 A 3-fas i VPS-inredning', q: 16, unit: 'st', t: 1.1, lvl: 'R', norm: { code: '13.157', label: 'CEE 16A utanpål.', h: 1.1 }, area: SERV,
      note: 'Siffran 1 vid VPS-platserna, 16 st. Tre 1:or vid sluss 158B är troligen 1-vägsuttag. Antalet är ett förslag att granska.',
      refs: [{ d: K11, p: 1, q: 'UTTAG CEE 3-FAS 16A MONTERAS 1500 ÖFG' }] },
    { nr: '9.6', name: 'Uttag på elrulle 2900 ÖFG', q: 25, unit: 'st', t: 0.81, lvl: 'R', norm: { code: '15.143', label: 'Uttag 2-vägs, utanpål.', h: 0.81 }, area: { serviceverkstad: 0.5, platverkstad: 0.5 }, qFrom: { doc: K11, codes: ['EL'] },
      refs: [sym(K11, ['EL']), { d: K11, p: 1, q: 'PLACERAS 2900ÖFG.' }] },
    { nr: '9.7', name: 'Uttag i golvbox och övriga uttag (GB, S, F, TV, US)', q: 67, unit: 'st', t: 0.68, lvl: 'R', norm: { code: '13.150', label: 'Uttag 2-vägs kapslat', h: 0.68 }, area: { 'forsaljning-volvo': 0.3, 'forsaljning-nissan': 0.15, 'forsaljning-begagnat': 0.15, plan2: 0.2, serviceverkstad: 0.2 },
      note: 'Plan 10: 63, plan 11: 4.',
      refs: [{ d: 'bsk', p: 15, q: 'Placering och antal kompletterande uttag enligt prickade ritningar.' }],
      qtyRefs: [sym(K11, ['GB', 'GB1', 'S', 'F', 'TV', 'US'], 'E-63-01-1100'), sym(K10, ['S', 'TV'], 'E-63-01-1110')] },
    { nr: '9.8', name: 'Pentry M, K, KM, DM, TM, T, H', q: 20, unit: 'st', t: 0.8, lvl: 'R', norm: { code: '13.128', label: 'Uttag 1-vägs, +1,0', h: 0.8 }, area: PLAN2,
      note: 'Plan 10: 5, plan 11: 15.',
      refs: [{ d: 'bsk', p: 12, q: 'På plan 2 ska ett nytt pentry installeras.' }],
      qtyRefs: [sym(K10, ['M', 'K', 'KM', 'DM', 'T'], 'E-63-01-1110'), sym(K11, ['KM', 'TM', 'H'], 'E-63-01-1100')] },
    { nr: '9.9', name: 'Dörr- och portautomatik DA, P', q: 9, unit: 'st', t: 2.5, lvl: 'R', basis: 'Matning och inkoppling, 2,5 h st. Brandsäker kabel till dörrar i utrymningsväg.', area: { 'forsaljning-volvo': 0.2, 'forsaljning-nissan': 0.1, 'forsaljning-begagnat': 0.1, serviceverkstad: 0.3, platverkstad: 0.3 }, qFrom: { doc: K11, codes: ['DA', 'P'] },
      refs: [sym(K11, ['DA', 'P']), { d: 'bsk', p: 12, q: 'Dörrar/skjutdörrar i utrymningsvägar utrustade med öppningsautomatik ska' }, { d: 'bsk', p: 6, q: 'Strömförsörjning och inkoppling till automatiska dörröppnare.' }] },
    { nr: '9.10', name: 'Ridåvärmare, truckladdare, EX-uttag', q: 6, unit: 'st', t: 2, lvl: 'R', basis: '2 h per anslutning. EX-utförande fastställs i detaljprojekteringen.', area: { lager: 0.4, platverkstad: 0.3, serviceverkstad: 0.3 }, qFrom: { doc: K11, codes: ['R', 'TL', 'EX'] },
      refs: [sym(K11, ['R', 'TL', 'EX']), { d: 'bsk', p: 12, q: 'I EX-klassade utrymmen ska apparater i erforderlig EX-klass monteras' }] },
    { nr: '9.11', name: 'Förberedande matningar (avgasrullar, fläktar, SÖE, nät, brandlarm, passage)', q: 12, unit: 'st', t: 2.5, lvl: 'A', basis: 'Antaget 12 matningar för typerna i listan i E-BSK, 2,5 h st.',
      refs: [{ d: 'bsk', p: 6, q: 'Följande förberedande installationer för andra entreprenörer ingår i EE.' }, { d: K11, p: 1, q: 'KRAFT 1x10A TILL BRANDLARMSCENTRAL' }] },
    { nr: '9.12', name: 'Gruppledningar kraft EQLQ', q: 3000, unit: 'm', t: 0.045, lvl: 'A', norm: { code: 'E0461351', label: 'EQLQ 5G2,5', h: 0.045 }, basis: 'Ca 15 m per kraftanslutning och uttagsgrupp.', area: { serviceverkstad: 0.35, platverkstad: 0.25, 'forsaljning-volvo': 0.1, 'forsaljning-nissan': 0.05, 'forsaljning-begagnat': 0.05, lager: 0.05, plan2: 0.15 },
      refs: [{ d: 'bsk', p: 14, q: 'Gruppledningar ska vara mantlade och skärmade, av typ EQLQ.' }] },
  ]),
  ...sec('10', [
    { nr: '10.1', name: 'RWC-larm komplett', q: 2, unit: 'st', t: 4, lvl: 'R', basis: 'Två RWC på teleplanen, 4 h per larm.',
      refs: [{ d: 'bsk', p: 20, q: 'I respektive RWC ska ett RWC-larm installeras.' }, { d: 'e-64-01-1100', p: 1, q: 'LARMDON RWC-LARM 2300 ÖFG' }] },
    { nr: '10.2', name: 'RJ45 vid LB-aggregat, högtalarstyrning', q: 4, unit: 'st', t: 1.24, lvl: 'B', norm: { code: '16.006', label: 'Datauttag kat 6', h: 0.65 }, add: { h: 0.59, label: 'ledning, högtalarstyrning' }, area: PLAT,
      refs: [{ d: 'bsk', p: 20, q: 'uttag intill respektive LB-aggregat' }, { d: 'bsk', p: 20, q: 'vid aktiverat brandlarm stängas av' }] },
  ]),
  ...sec('11', [
    { nr: '11.1', name: 'Egenkontroll, isolations- och funktionsprovning', q: 1, unit: 'st', t: 110, lvl: 'A', basis: 'Provningar enligt E-BSK s. 25 för hela anläggningen.', noDrawing: true,
      refs: [{ d: 'bsk', p: 24, q: 'Samtliga system ska provas.' }, { d: 'bsk', p: 25, q: 'Funktionsprovning av samtliga utbytta system och ledningsnät ska utföras.' }] },
    { nr: '11.2', name: 'Samordnad provning', q: 1, unit: 'st', t: 16, lvl: 'A', basis: 'Medverkan i beställarens samordnade provning.', noDrawing: true,
      refs: [{ d: 'af', p: 15, q: 'Beställaren kommer leda samordnad provning' }] },
    { nr: '11.3', name: 'Besiktningar per etapp och slutbesiktning', q: 6, unit: 'st', t: 6, lvl: 'A', basis: 'Antaget fem förbesiktningar och en slutbesiktning, 6 h var.', noDrawing: true,
      refs: [{ d: 'af', p: 21, q: 'PAB genomförs som för-, efter- och' }] },
    { nr: '11.4', name: 'Anmälan till nätägaren', q: 1, unit: 'st', t: 4, lvl: 'A', basis: 'Antaget: installationsmedgivande och färdiganmälan. Befintlig servis 400 A behålls.', noDrawing: true,
      refs: [{ d: 'bsk', p: 8, q: 'Befintlig servis om 400A nyttjas.' }] },
    { nr: '11.5', name: 'Driftgenomgång', q: 1, unit: 'st', t: 4, lvl: 'B', basis: 'Står i underlaget: 4 timmar.', noDrawing: true,
      refs: [{ d: 'bsk', p: 28, q: 'Tidsåtgången för genomgång beräknas till 4 timmar.' }] },
    { nr: '11.6', name: 'Servicebesök under garantitiden (4:e med termografering)', q: 4, unit: 'st', t: 8, lvl: 'B', basis: '4 besök enligt underlaget, bedömt 8 h per besök.', noDrawing: true,
      refs: [{ d: 'bsk', p: 28, q: 'göra 4 servicebesök' }, { d: 'bsk', p: 28, q: 'Vid fjärde servicebesöket ska fördelningscentral värmefotograferas' }] },
  ]),
  ...sec('12', [
    { nr: '12.1', name: 'Ombyggnadstillägg 10 % på moment 4–10', q: null, unit: '%', t: 0.1, lvl: 'A', pctOf: { secs: ['4', '5', '6', '7', '8', '9', '10'], label: 'moment 4–10' }, editableRate: true,
      basis: 'Sektionsdata avser nyproduktion. Befintliga tak, väggar och kanalisation ger längre montagetid.',
      refs: [{ d: 'bsk', p: 3, q: 'Ombyggnation av befintlig bilhall' }, { d: 'bsk', p: 16, q: 'De nya armaturerna ska göra så liten åverkan på befintliga tak/undertak som möjligt.' }] },
    { nr: '12.2', name: 'Tillägg pågående verksamhet, 11 etappytor, 8 % på 2–10', q: null, unit: '%', t: 0.08, lvl: 'A', pctOf: { secs: ['2', '3', '4', '5', '6', '7', '8', '9', '10'], label: 'moment 2–10' }, editableRate: true,
      basis: 'Verksamheten pågår under hela projektet. Avspärrning, omflyttning och avbrott i 11 etappytor.',
      refs: [{ d: 'af', p: 8, q: 'verksamhet kommer pågå i byggnaden under hela projektet' }, { d: 'af', p: 11, q: 'samråda med Beställaren om tidpunkter' }] },
    { nr: '12.3', name: 'Höjdtillägg, lift över 3,5 m, 20 % på verkstadsposter', q: null, unit: '%', t: 0.2, lvl: 'A', pctOf: { posts: ['5.1', '5.2', '5.3', '6.1', '6.2', '4.8'], label: 'poster 5.1–5.3, 6.1, 6.2, 4.8' }, editableRate: true,
      basis: 'Armaturskenor på 5 100 mm och pendlar till 4 500 mm. Arbete från lift.',
      refs: [{ d: C11, p: 1, q: 'UK= 5100 ÖFG' }, { d: 'bil1', p: 3, q: 'Pendlas till 4500 ÖFG.' }] },
    { nr: '12.4', name: 'Arbetsledning 10 %', q: null, unit: '%', t: 0.1, lvl: 'A', pctOf: { secs: ['2', '3', '4', '5', '6', '7', '8', '9', '10'], posts: ['12.1', '12.2', '12.3'], label: 'moment 2–10 och tilläggen 12.1–12.3' }, editableRate: true,
      basis: 'Ca 9,5 h per vecka under 34 veckor med 11 etapper och 12 sidoentreprenörer.', noDrawing: true,
      refs: [{ d: 'af', p: 16, q: 'Platschef/Produktionschef eller motsvarande' }, { d: 'af', p: 7, q: 'Sidoentreprenörer ska tidsamordnas av Entreprenören.' }] },
    { nr: '12.5', name: 'Samordning sidoentreprenörer, utan ersättning', q: 12, unit: 'st', t: 4, lvl: 'B', basis: '12 sidoentreprenader i AF, 4 h var.', noDrawing: true,
      refs: [{ d: 'af', p: 7, q: 'överta samordningsansvar utan ersättning' }] },
    { nr: '12.6', name: 'Byggmöten varannan vecka', q: 17, unit: 'st', t: 2, lvl: 'A', basis: '17 möten under ca 34 veckor, juni–januari enligt utkast till etapptidplan. 2 h var.', noDrawing: true,
      refs: [{ d: 'af', p: 16, q: 'Byggmöten kommer att hållas varannan vecka' }, { d: 'etapp', p: 2, q: 'Juni Juli Augusti September Oktober November December Januari' }] },
  ]),
  // Options: shown, never in the total (E-BSK s. 5)
  { nr: 'A', sec: '4', name: 'Option A · Matning apparatskåp AS01/AS02 på entresolen', q: 1, unit: 'st', t: 42, lvl: 'A', outside: true, option: 'A', area: PLAT,
    basis: '2//FXQJ 4x35/16: 160 m × 0,15 h, 4 avslutningar × 3 h och 2 grupper × 3 h.',
    refs: [{ d: 'bsk', p: 5, q: 'strömförsörjning av apparatskåp tillhörande VVS på' }, { d: 'bsk', p: 13, q: 'Aggregaten för LB02, LB03 och LB05 ska matas från nya apparatskåp' }, { d: K10, p: 1, q: 'FXQJ 4x35/16 CU' }] },
  { nr: 'B', sec: '8', name: 'Option B · Hänvisningsarmaturer N1/N2', q: 1, unit: 'st', t: 27, lvl: 'A', outside: true, option: 'B',
    basis: '26 armaturer × 0,6 h och 260 m ledning × 0,045 h.',
    refs: [{ d: 'bsk', p: 5, q: 'kostnad för hänvisningsarmaturer redovisas' }, { d: 'bil1', p: 9, q: 'N2v Kamic 7,5W LED' }],
    qtyRefs: [sym(F11, ['N1vN', 'N1vV', 'N1tN', 'N2vV', 'N2vN'], 'E-63F-01-1100'), sym(F10, ['N1vN'], 'E-63F-01-1110')] },
]

/** Hours per central for the anbud (E-BSK s. 13 asks for cost per central). */
export const PER_CENTRAL = [
  { id: 'a1j', label: 'A1J Serviceverkstad', hours: 67, note: '4.1, 40 omkopplade grupper, scheman och PE-skena' },
  { id: 'a1f', label: 'A1F Kundmottagning', hours: 41, note: '4.2, 25 omkopplade grupper, scheman och PE-skena' },
  { id: 'a1p', label: 'A1P Passage plan 2', hours: 33, note: '4.3, 20 omkopplade grupper, scheman och PE-skena' },
  { id: 'a1d', label: 'A1D uppsäkring 50 → 63 A', hours: 13, note: '4.6 och huvudledning' },
]
