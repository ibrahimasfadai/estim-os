/**
 * The client's own Excel form, filled in (exceljs, lazy-loaded).
 * Kolven: reproduces the client's sheets "Anbudsformulär" and "Riktpris" (kolven-blueprint §6) with the
 * typed prices in their cells and an hours column. The client's dummy figures are never carried over;
 * the client's own SUM formulas stay, so Excel adds up what the estimator typed.
 * Other projects: one sheet that follows the form's sections.
 * Last sheet "Timmar": every field with its hours.
 */
import ExcelJS from 'exceljs'
import type { ProjectBundle } from '../types/bundle'
import { parseTyped, type AnbudDocModel, type ModelField } from './model'
import { styleHeader, titleRows } from './xlsx-calc'

const INK = 'FF17162B', MUTED = 'FF5F5E6B', INPUT = 'FFFFFDF4', LINE = 'FFBDBCB8'
const KR = '#,##0', HOURS = '#,##0" h"'
const thin = { style: 'thin' as const, color: { argb: LINE } }

type F = ModelField & { sec: string }
const allFields = (m: AnbudDocModel): F[] => m.sections.flatMap((s) => s.fields.map((f) => ({ ...f, sec: s.title })))

function setValue(cell: ExcelJS.Cell, f: F | undefined) {
  cell.border = { top: thin, left: thin, bottom: thin, right: thin }
  cell.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: INPUT } }
  if (!f || !f.value) return
  if (f.kind === 'price' || f.kind === 'number') {
    const n = parseTyped(f.value)
    if (Number.isFinite(n)) { cell.value = n; cell.numFmt = KR; return }
  }
  if (f.kind === 'pct') {
    const n = parseTyped(f.value)
    if (Number.isFinite(n)) { cell.value = n / 100; cell.numFmt = '0.0%'; return }
  }
  cell.value = f.value
}
function setHours(cell: ExcelJS.Cell, f: F | undefined) {
  if (f?.hours == null) return
  cell.value = Math.round(f.hours)
  cell.numFmt = HOURS
  cell.font = { color: { argb: MUTED } }
}

/** Find a field by label (or id) pattern; optionally only among a kind set. Each field is used once. */
function finder(fields: F[]) {
  const used = new Set<string>()
  return (re: RegExp, kinds?: ModelField['kind'][], not?: RegExp): F | undefined => {
    const f = fields.find((x) => !used.has(x.id) && (re.test(x.label) || re.test(x.id)) && (!kinds || kinds.includes(x.kind)) && !(not && not.test(x.label)))
    if (f) used.add(f.id)
    return f
  }
}

const AREAS: { col: string; label: string; re: RegExp }[] = [
  { col: 'F', label: 'Plåtverkstad', re: /plåt/i },
  { col: 'H', label: 'Serviceverkstad', re: /service/i },
  { col: 'J', label: 'Försäljning nybil A', re: /nybil\s*a\b|nybil-a|volvo/i },
  { col: 'L', label: 'Försäljning nybil B', re: /nybil\s*b\b|nybil-b|nissan/i },
  { col: 'N', label: 'Försäljning begagnat', re: /begagn/i },
  { col: 'P', label: 'Lager', re: /lager/i },
  { col: 'R', label: 'Plan 2', re: /plan\s*2|plan2/i },
]

function kolven(wb: ExcelJS.Workbook, m: AnbudDocModel, fields: F[]) {
  // Area prices come from the riktpris section when there is one, so e.g. a central on "plan 2" never lands there.
  const rpSec = fields.filter((f) => /riktpris|områden?\b/i.test(f.sec) && f.kind === 'price')
  const areaPool = (rpSec.length ? rpSec : fields).filter((f) => f.kind === 'price' && AREAS.some((x) => x.re.test(f.label) || x.re.test(f.id)))
  const findArea = finder(areaPool)
  const areaField = new Map(AREAS.map((x) => [x.col, findArea(x.re, ['price'])]))
  const find = finder(fields.filter((f) => !areaPool.includes(f)))
  // ---- Anbudsformulär
  const a = wb.addWorksheet('Anbudsformulär', { pageSetup: { paperSize: 9, orientation: 'portrait', fitToPage: true, fitToWidth: 1, fitToHeight: 0 } })
  a.columns = [{ width: 52 }, { width: 1 }, { width: 24 }, { width: 1 }, { width: 12.5 }, { width: 1.7 }, { width: 26.5 }, { width: 2 }, { width: 12 }]
  a.mergeCells('A1:F1')
  a.getCell('A1').value = `Anbudsformulär ${m.project.name}`
  a.getCell('A1').font = { bold: true, size: 14, color: { argb: INK } }
  a.getCell('I1').value = 'Timmar'
  a.getCell('I1').font = { bold: true, color: { argb: MUTED } }
  const label = (r: number, t: string, bold = false) => { const c = a.getCell(`A${r}`); c.value = t; c.font = { bold, color: { argb: INK } } }
  const unit = (addr: string, t: string) => { const c = a.getCell(addr); c.value = t; c.font = { color: { argb: MUTED } } }

  label(2, 'Företagsnamn:'); setValue(a.getCell('C2'), find(/företag/i, ['text']))
  label(4, 'Organisationnr:'); setValue(a.getCell('C4'), find(/org/i, ['text', 'number']))
  label(6, 'Kontaktperson under anbudstid')
  setValue(a.getCell('C6'), find(/kontaktperson|kontakt/i, ['text'], /tel|e-post|mejl/i))
  setValue(a.getCell('E6'), find(/tel/i, ['text', 'number']))
  setValue(a.getCell('G6'), find(/e-post|epost|mejl/i, ['text']))

  label(8, 'Riktpris')
  a.getCell('C8').value = { formula: 'Riktpris!C41' }
  a.getCell('C8').numFmt = KR
  a.getCell('C8').border = { top: thin, left: thin, bottom: thin, right: thin }
  unit('E8', 'kr')
  const rpHours = areaPool.reduce((t, f) => t + (f.hours ?? 0), 0)
  if (rpHours) { a.getCell('I8').value = Math.round(rpHours); a.getCell('I8').numFmt = HOURS; a.getCell('I8').font = { color: { argb: MUTED } } }

  // "Optioner i elhandling" may come as several options (A, B): row 10 and the free row 11 under it.
  const elOpts = [find(/optioner i elhandling|elhandling/i), find(/optioner i elhandling|elhandling/i)].filter(Boolean) as F[]
  ;(elOpts.length ? elOpts : [undefined]).forEach((f, i) => {
    const row = 10 + i
    label(row, f ? `Option: ${f.label}` : 'Option: Optioner i elhandling')
    setValue(a.getCell(`C${row}`), f)
    unit(`E${row}`, 'kr'); unit(`G${row}`, 'Exkl. arvode')
    setHours(a.getCell(`I${row}`), f)
  })
  const options: [number, string, RegExp][] = [
    [12, 'Option: Kylanläggning enl. Rör', /kylanläggning enl\.? rör|kyla enl\.? rör|kylanläggning(?!.*\bel\b)/i],
    [14, 'Option: El till kylanläggning enl. el', /el till kyl/i],
    [16, 'Option: Fläktluftsvärmare försäljning enl. rör', /fläktluft/i],
  ]
  for (const [r, t, re] of options) {
    label(r, t)
    const f = find(re)
    setValue(a.getCell(`C${r}`), f)
    unit(`E${r}`, 'kr'); unit(`G${r}`, 'Exkl. arvode')
    setHours(a.getCell(`I${r}`), f)
  }
  label(18, 'Entreprenörsarvode UE enl. AFD.611'); setValue(a.getCell('C18'), find(/arvode.*\bUE\b|\bUE\b/i, ['pct', 'number'])); unit('E18', '%')
  label(20, 'Entreprenörsarvode material & varor enl. AFD.611'); setValue(a.getCell('C20'), find(/material/i, ['pct', 'number'], /tillhandah/i)); unit('E20', '%')
  label(22, 'Entreprenörsarvode tillhandhållet material & varor enl. AFD.611'); setValue(a.getCell('C22'), find(/tillhandah/i, ['pct', 'number'])); unit('E22', '%')
  label(24, 'Anställd Träarbetare/snickare enl. AFD.611'); setValue(a.getCell('C24'), find(/träarbetare|snickare/i)); unit('E24', 'kr/tim')
  label(26, 'Utkast PIP-tidplan')
  a.mergeCells('A28:F28'); label(28, 'Organisation', true)
  const roles: [number, string, RegExp, boolean][] = [
    [30, 'Ombud', /ombud/i, true],
    [32, 'Projektchef/Arbetschef eller motsvarande (nyckelperson)', /projektchef|arbetschef/i, true],
    [34, 'Projekteringsledare eller motsvarande (nyckelperson)', /projekteringsledare/i, true],
    [36, 'Produktionsschef/platschef eller motsvarande (nyckelperson)', /produktionschef|platschef/i, true],
    [38, 'Installationssamordnare eller motsvarande (nyckelperson)', /installationssamordnare/i, true],
    [40, 'Bas-P', /bas-?p\b/i, false],
    [42, 'Bas-U', /bas-?u\b/i, false],
    [44, 'Övrigt', /övrig/i, true],
    [46, 'Övrigt', /övrig/i, true],
  ]
  for (const [r, t, re, rate] of roles) {
    label(r, t)
    setValue(a.getCell(`C${r}`), find(re, ['text']))
    if (rate) { setValue(a.getCell(`E${r}`), find(re, ['price', 'number'])); unit(`G${r}`, 'kr/tim, exkl. arvode') }
  }
  label(48, 'CV inkl. referenspersoner för offererade nyckelpersoner')
  label(49, 'Utkast APD')

  // ---- Riktpris
  const r = wb.addWorksheet('Riktpris', { pageSetup: { paperSize: 9, orientation: 'landscape', fitToPage: true, fitToWidth: 1, fitToHeight: 0 } })
  r.columns = [{ width: 24 }, { width: 6 }, { width: 16.9 }, { width: 1.7 }, { width: 1.4 }, { width: 14 }, { width: 1.4 }, { width: 15 }, { width: 1.4 }, { width: 17 }, { width: 1.4 }, { width: 17 }, { width: 1.4 }, { width: 19.5 }, { width: 1.4 }, { width: 10 }, { width: 1.4 }, { width: 10 }]
  const rl = (row: number, t: string, bold = false) => { const c = r.getCell(`A${row}`); c.value = t; c.font = { bold, color: { argb: INK } } }
  const cols = AREAS.map((x) => x.col)
  const sumRow = (row: number) => { const c = r.getCell(`C${row}`); c.value = { formula: `SUM(${cols.map((k) => k + row).join(',')})` }; c.numFmt = KR }
  rl(1, 'Sammanställning av riktpris', true)
  rl(2, 'Byggdel', true)
  r.mergeCells('F2:R2'); r.getCell('F2').value = 'Områden'; r.getCell('F2').font = { bold: true }
  rl(3, 'Bygg', true); r.getCell('C3').value = 'Summa:'
  AREAS.forEach((x) => { const c = r.getCell(`${x.col}3`); c.value = areaField.get(x.col)?.label.replace(/^El\s*·\s*/, '') || x.label; c.font = { bold: true }; c.alignment = { wrapText: true, vertical: 'bottom' } })
  r.getRow(3).height = 30
  ;[[5, 'Rivning'], [7, 'Ytskikt golv'], [9, 'Målning'], [11, 'U-tak'], [13, 'Spackling'], [15, 'Övrigt bygg']].forEach(([row, t]) => { rl(row as number, t as string); sumRow(row as number) })
  rl(17, 'Delsumma Bygg', true); r.getCell('C17').value = { formula: 'SUM(C5:C15)' }; r.getCell('C17').numFmt = KR
  rl(19, 'Installationer', true)
  rl(21, 'El'); sumRow(21)
  for (const x of AREAS) {
    const f = areaField.get(x.col)
    setValue(r.getCell(`${x.col}21`), f)
    setHours(r.getCell(`${x.col}22`), f)
  }
  const h22 = r.getCell('A22'); h22.value = 'El, timmar'; h22.font = { color: { argb: MUTED }, italic: true }
  r.getCell('C22').value = { formula: `SUM(${cols.map((k) => k + 22).join(',')})` }; r.getCell('C22').numFmt = HOURS; r.getCell('C22').font = { color: { argb: MUTED } }
  rl(23, 'Delsumma Installationer', true); r.getCell('C23').value = { formula: 'SUM(C21:C21)' }; r.getCell('C23').numFmt = KR
  rl(25, 'APO', true)
  ;[[27, 'Tjänstemän'], [29, 'Projektering'], [31, 'Övrigt']].forEach(([row, t]) => { rl(row as number, t as string); sumRow(row as number) })
  rl(33, 'Delsumma APO', true); r.getCell('C33').value = { formula: 'SUM(C27:C31)' }; r.getCell('C33').numFmt = KR
  rl(35, 'Risker & möjligheter', true); setValue(r.getCell('C35'), find(/risker\s*&?\s*(och\s*)?möjligheter/i, ['price', 'number']))
  rl(37, 'Delsumma', true); r.getCell('C37').value = { formula: 'C17+C23+C33+C35' }; r.getCell('C37').numFmt = KR
  rl(39, 'E-arvode', true); r.getCell('B39').value = 0.01; r.getCell('B39').numFmt = '0%'; r.getCell('C39').value = { formula: 'B39*C37' }; r.getCell('C39').numFmt = KR
  rl(41, 'Riktpris', true); r.getCell('C41').value = { formula: 'C37+C39' }; r.getCell('C41').numFmt = KR; r.getCell('C41').font = { bold: true }

  // Sections the client's sheets have no rows for (e.g. cost per central, E-BSK s. 13) get a sheet of their own.
  for (const sec of m.sections.filter((x) => /central/i.test(x.title) && x.fields.length)) {
    const ws = wb.addWorksheet(sec.title.slice(0, 31))
    ws.columns = [{ width: 48 }, { width: 20 }, { width: 8 }, { width: 12 }]
    titleRows(ws, `${sec.title} – ${m.project.name}`, sec.intro ?? '')
    if (sec.quote) { ws.addRow([`”${sec.quote.text}”`]); ws.addRow([`Citat ur ${sec.quote.src}`]).font = { color: { argb: MUTED } }; ws.addRow([]) }
    styleHeader(ws.addRow(['Central', 'Pris', '', 'Timmar']))
    for (const f of sec.fields) {
      const row = ws.addRow([f.help ? `${f.label} (${f.help})` : f.label, null, f.unit ?? 'kr'])
      setValue(row.getCell(2), { ...f, sec: sec.title })
      setHours(row.getCell(4), { ...f, sec: sec.title })
    }
  }
}

function generic(wb: ExcelJS.Workbook, m: AnbudDocModel) {
  const ws = wb.addWorksheet('Anbudsformulär')
  ws.columns = [{ width: 56 }, { width: 22 }, { width: 9 }, { width: 12 }]
  titleRows(ws, `${m.docTitle} – ${m.project.name}`, `Till ${m.recipient} · Sista anbudsdag ${m.project.deadline}`)
  for (const s of m.sections) {
    const hr = ws.addRow([`${s.nr} · ${s.title}`, '', '', s.fields.some((f) => f.hours != null) ? 'Timmar' : ''])
    styleHeader(hr)
    if (s.intro) ws.addRow([s.intro]).font = { color: { argb: MUTED } }
    for (const f of s.fields) {
      const row = ws.addRow([f.label, null, f.unit ?? (f.kind === 'price' ? 'kr' : f.kind === 'pct' ? '%' : '')])
      setValue(row.getCell(2), { ...f, sec: s.title })
      setHours(row.getCell(4), { ...f, sec: s.title })
    }
    for (const l of s.lines) ws.addRow([`• ${l}`])
    if (s.quote) { const q = ws.addRow([`”${s.quote.text}”`]); q.getCell(1).alignment = { wrapText: true }; ws.addRow([`Citat ur ${s.quote.src}`]).font = { color: { argb: MUTED } } }
    ws.addRow([])
  }
}

function hoursSheet(wb: ExcelJS.Workbook, m: AnbudDocModel) {
  const ws = wb.addWorksheet('Timmar')
  ws.columns = [{ width: 30 }, { width: 50 }, { width: 22 }, { width: 12 }]
  titleRows(ws, `Timmar per fält – ${m.project.name}`, `Kalkylen: ${m.totalHoursText} · ${m.mont} montörer ≈ ${m.weeks} ${m.weeks === 1 ? "vecka" : "veckor"}`)
  styleHeader(ws.addRow(['Avsnitt', 'Fält', 'Ifyllt', 'Timmar']))
  for (const s of m.sections) for (const f of s.fields) {
    if (f.hours == null && f.kind !== 'readonly') continue
    const row = ws.addRow([s.title, f.label, null, null])
    setValue(row.getCell(3), { ...f, sec: s.title })
    row.getCell(3).fill = { type: 'pattern', pattern: 'none' }
    row.getCell(3).border = {}
    setHours(row.getCell(4), { ...f, sec: s.title })
  }
}

export async function buildFormXlsx(m: AnbudDocModel, b: ProjectBundle): Promise<Blob> {
  const wb = new ExcelJS.Workbook()
  wb.created = new Date()
  wb.title = `Anbudsformulär – ${m.project.name}`
  wb.calcProperties = { fullCalcOnLoad: true }
  const fields = allFields(m)
  const isKolvenForm = b.meta.id === 'kolven' || fields.filter((f) => AREAS.some((x) => x.re.test(f.label))).length >= 4
  if (isKolvenForm) kolven(wb, m, fields)
  else generic(wb, m)
  hoursSheet(wb, m)
  const buf = await wb.xlsx.writeBuffer()
  return new Blob([buf], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
}
