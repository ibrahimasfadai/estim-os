/** Mängdunderlag for Kolven: symbol counts per E sheet (text layer, legend excluded) and the etappindelning. */
import type { Lvl, Ref, Table } from '../../types/bundle'

type Row = [code: string, desc: string, count: number, posts: string[], lvl?: Lvl, note?: string]
const SYM_COLS: Table['cols'] = [
  { k: 'code', label: 'Beteckning', w: 110 },
  { k: 'desc', label: 'Beskrivning' },
  { k: 'antal', label: 'Antal', num: true, w: 80 },
  { k: 'status', label: 'Status', w: 110 },
  { k: 'poster', label: 'Poster', w: 110 },
]
const STATUS: Record<string, string> = { R: 'Räknat ur ritning', SP: 'Förslag', B: 'Står i underlaget', A: 'Inte i underlaget' }

function symTable(id: string, doc: string, title: string, note: string, rows: Row[], extraRefs: (code: string) => Ref[] = () => []): Table {
  return {
    id, title, note, cols: SYM_COLS,
    rows: rows.map(([key, desc, count, posts, lvl = 'R', rnote]) => ({ codes: key.split('+'), desc, count, posts, lvl, rnote })).map(({ codes, desc, count, posts, lvl, rnote }) => ({
      id: codes[0],
      cells: { code: codes.join(', '), desc: rnote ? `${desc} · ${rnote}` : desc, antal: count, status: STATUS[lvl], poster: posts.length ? posts.join(', ') : 'Inte i kalkylen' },
      lvl, posts,
      refs: [{ d: doc, p: 1, sym: { codes } }, ...extraRefs(codes[0])],
    })),
  }
}

const BIL1: Record<string, Ref> = {
  L1i: { d: 'bil1', p: 3, q: 'Sky OP' }, L2p: { d: 'bil1', p: 3, q: 'Liteline IP65' }, L3k: { d: 'bil1', p: 3, q: 'Glamox S90-SPOT WH 3500' },
  L5i: { d: 'bil1', p: 4, q: 'Pleiad G4 205' }, L6i: { d: 'bil1', p: 4, q: 'Tillhandahålls av' }, L7t: { d: 'bil1', p: 5, q: 'A20-S420' },
  L15p: { d: 'bil1', p: 7, q: 'C80-PR1122' }, KS1: { d: 'bil1', p: 8, q: 'Kontaktskena DALI.' },
}
const legend = (code: string): Ref[] => { const r = BIL1[code] ?? BIL1[code.replace(/[a-z]$/, 'p')]; return r ? [r] : [] }

const K11_LEGEND: Record<string, Ref> = {
  US: { d: 'e-63-01-1100', p: 1, q: 'US= 2-VÄGSUTTAG OVAN UNDERTAK FÖR ANSL.' }, TM: { d: 'e-63-01-1100', p: 1, q: 'TM= 1-VÄGSUTTAG FÖR TVÄTTMASKIN 1200 ÖFG' },
  KM: { d: 'e-63-01-1100', p: 1, q: 'KM= 1-VÄGSUTTAG FÖR KAFFEMASKIN 1600 ÖFG' }, H: { d: 'e-63-01-1100', p: 1, q: '1-VÄGSUTTAG FÖR HÖGTALARE 2200 ÖFG' },
}
const kraft10Legend = (code: string): Ref[] => (K11_LEGEND[code] ? [K11_LEGEND[code]] : [])

export const tables: Table[] = [
  symTable('sym-e63f-1100', 'e-63f-01-1100', 'Belysning plan 10 · E-63F-01-1100', 'Räknat ur ritningens text. Teckenförklaringen och rutnätets etiketter är inte med.', [
    ['L1i', 'Sky OP 595×595 infälld, DALI', 825, ['6.1']],
    ['L3k', 'Spotlight vit i skena', 290, ['6.3']],
    ['KS1', 'Kontaktskena DALI vit', 42, ['6.4']],
    ['L6i', 'Cube DS, levereras av verksamheten', 39, ['6.6']],
    ['L9s', 'Allfive på stege', 37, ['6.7']],
    ['L2p', 'Liteline IP65 pendel', 29, ['6.2']],
    ['L7t', 'Glamox A20 tak', 28, ['6.7']],
    ['L5i', 'Pleiad G4 downlight', 25, ['6.5']],
    ['L2s', 'Liteline IP65 på stege', 25, ['6.2']],
    ['L15p', 'Pendel kontor', 25, ['6.8']],
    ['L10t', 'Glamox D70 tak', 21, ['6.7']],
    ['L2v', 'Liteline IP65 vägg', 17, ['6.2']],
    ['L9t', 'Allfive tak', 14, ['6.7']],
    ['L8v', 'Aqua vägg med sensor', 12, ['6.7']],
    ['L9p', 'Allfive pendel', 12, ['6.7']],
    ['N1vN', 'Hänvisning vägg, pil nedåt', 9, ['B']],
    ['L12t', 'AllFive med sensor', 8, ['6.7']],
    ['L4k', 'Spotlight svart i skena', 8, ['6.3']],
    ['MB', 'Uttag för miljöbelysning', 4, ['6.11']],
    ['L7v', 'Glamox A20 vägg', 4, ['6.7']],
    ['N2vV', 'Hänvisning 40 m, pil vänster', 4, ['B']],
    ['N2vN', 'Hänvisning 40 m, pil nedåt', 4, ['B']],
    ['KS2', 'Kontaktskena DALI svart', 2, ['6.4']],
    ['L16t', 'EX-armatur', 1, ['6.9']],
    ['N1vV', 'Hänvisning vägg, pil vänster', 1, ['B']],
    ['N1tN', 'Hänvisning tak, pil nedåt', 1, ['B']],
  ], legend),
  symTable('sym-e63f-1110', 'e-63f-01-1110', 'Belysning plan 11 · E-63F-01-1110', 'Räknat ur ritningens text.', [
    ['L11t', 'Moon Slim, omklädning', 37, ['6.7']],
    ['L10t', 'Glamox D70 tak', 29, ['6.7']],
    ['L9p', 'Allfive pendel', 18, ['6.7']],
    ['L14s', 'Actor Ceiling, korridor', 15, ['6.9']],
    ['L3k', 'Spotlight i skena', 8, [], 'R', 'i restaurangen'],
    ['L7t', 'Glamox A20 tak', 7, ['6.7']],
    ['L8v', 'Aqua vägg med sensor', 7, ['6.7']],
    ['N1vN', 'Hänvisning vägg, pil nedåt', 7, ['B']],
    ['L12t', 'AllFive med sensor', 4, ['6.7']],
    ['L17v', 'Heatwall, bastu', 2, ['6.9']],
    ['L13t', 'AllFive, UC och elrum', 2, ['6.7']],
    ['L7v', 'Glamox A20 vägg', 2, ['6.7']],
    ['MB', 'Uttag för miljöbelysning', 2, ['6.11']],
  ], legend),
  symTable('sym-e63f-1090', 'e-63f-01-1090', 'Belysning plan 09 · E-63F-01-1090', 'Räknat ur ritningens text.', [
    ['L13t', 'AllFive, UC och elrum', 5, ['6.7']],
    ['L12t', 'AllFive med sensor', 2, ['6.7']],
    ['L7t', 'Glamox A20 tak', 2, ['6.7']],
    ['L7v', 'Glamox A20 vägg', 2, ['6.7']],
  ], legend),
  symTable('sym-e63-1100', 'e-63-01-1100', 'Kraft plan 10 · E-63-01-1100', 'Räknat ur ritningens text. VPS x2 räknas som två platser.', [
    ['EL', 'Uttag på elrulle 2900 ÖFG', 25, ['9.6']],
    ['GB', '1-vägsuttag i golvbox', 19, ['9.7']],
    ['F', 'Uttag', 16, ['9.7']],
    ['S', 'Uttag', 15, ['9.7']],
    ['VPS+VPS x2', 'Verkstadsplats, 9 enkla och 6 dubbla, 21 platser', 15, ['9.3'], 'SP'],
    ['TV', 'Uttag TV', 6, ['9.7']],
    ['DA', 'Dörrautomatik', 5, ['9.9']],
    ['US', '2-vägsuttag ovan undertak', 5, ['9.7']],
    ['EV', 'Anslutningspunkt för elbilsladdare 11 kW', 4, ['9.1']],
    ['P', 'Portautomatik', 4, ['9.9']],
    ['TM', 'Uttag för tvättmaskin 1200 ÖFG', 2, ['9.8']],
    ['KM', 'Uttag för kaffemaskin 1600 ÖFG', 2, ['9.8']],
    ['R', 'Ridåvärmare', 2, ['9.10']],
    ['TL', 'Truckladdare', 2, ['9.10']],
    ['EX', 'EX-uttag', 2, ['9.10']],
    ['GB1', '2-vägsuttag i golvbox', 2, ['9.7']],
    ['H', 'Uttag för högtalare 2200 ÖFG', 1, ['9.8']],
  ], kraft10Legend),
  symTable('sym-e63-1110', 'e-63-01-1110', 'Kraft plan 11 · E-63-01-1110', 'Räknat ur ritningens text.', [
    ['M', 'Pentry', 8, ['9.8']],
    ['K', 'Pentry', 2, ['9.8']],
    ['S', 'Uttag', 3, ['9.7']],
    ['DM', 'Diskmaskin', 2, ['9.8']],
    ['T', 'Pentry', 2, ['9.8']],
    ['KM', 'Pentry', 1, ['9.8']],
    ['TV', 'Uttag TV', 1, ['9.7']],
  ]),
  symTable('sym-e61-1100', 'e-61-01-1100', 'Kanalisation plan 10 · E-61-01-1100', 'Räknat ur ritningens text.', [
    ['10', 'Pos 10: 2 st tomrör Ø20 för data till VPS', 39, ['5.7']],
    ['D', 'Dosa för nätverksuttag, 300 ÖFG', 24, ['5.9']],
    ['3', 'Pos 3: 1 st rör Ø20 dikt bjälklag för annan entreprenad', 17, ['5.9']],
    ['11', 'Pos 11: dosa 800 ÖFG för nätverksuttag', 8, ['5.9']],
    ['9', 'Pos 9: 3 st rör Ø20, 1 för kraft och 2 för annan entreprenad', 4, ['5.9']],
    ['GB2', 'Golvbox Robust 8902', 13, ['5.5']],
    ['GB3', 'Golvbox Robust 8808 med ingjutningsblock', 4, ['5.5']],
    ['GB1', 'Golvbox S500 12-fack', 1, ['5.5']],
    ['US', 'Uttagsstav', 5, ['5.8']],
    ['TV', 'Dosa TV', 5, ['5.9']],
    ['AS 70', 'Armaturskena AS 70, UK 5 000–5 100 ÖFG', 16, ['5.3']],
    ['TS 200', 'Trådstege TS 200, varav 4 vertikala', 8, ['5.1', '5.2']],
    ['KS 200+KS 400+KS 600', 'Kabelstege KS 200/400/600', 4, ['5.1', '5.2']],
  ]),
  {
    id: 'etapper', title: 'Etappindelning', note: 'Ur utkastet till etappindelning. Perioderna är avlästa ur månadsbladen.',
    cols: [{ k: 'yta', label: 'Etappyta', w: 110 }, { k: 'period', label: 'Period', w: 200 }, { k: 'sidor', label: 'Visas på sida' }, { k: 'poster', label: 'Poster', w: 160 }],
    rows: ([
      ['R1', 'juli', '2'], ['F1', 'augusti–oktober', '3–5'], ['V1', 'augusti–september', '3–4'], ['R2', 'september', '4'], ['F3', 'september', '4'],
      ['L1', 'september–oktober', '4–5'], ['V2', 'oktober–november', '5–6'], ['V3', 'oktober–november', '5–6'], ['P1', 'november–december', '6–7'],
      ['P2', 'november', '6'], ['F2', 'november–januari', '6–8'],
    ] as [string, string, string][]).map(([yta, period, sidor]) => ({
      id: yta, cells: { yta, period, sidor, poster: '2.3, 2.5, 3.1' }, lvl: 'R' as Lvl, posts: ['2.3', '2.5', '3.1'],
      refs: [{ d: 'etapp', p: +sidor.split('–')[0], label: `Etappindelning s. ${sidor.split('–')[0]}` }],
    })),
  },
]
