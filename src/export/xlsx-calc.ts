/**
 * Kalkyl as Excel (exceljs, lazy-loaded). Sheets: Kalkyl, Moment, Frågor och risker. Hours only.
 */
import ExcelJS from 'exceljs'
import type { AnbudDocModel } from './model'

const INK = 'FF17162B', MUTED = 'FF5F5E6B', HEAD = 'FFF3F2EF', SEC = 'FFFBFAF8', LINE = 'FFE4E3DF'
const HOURS = '#,##0.0" h"', TIME = '0.00'

export function styleHeader(row: ExcelJS.Row) {
  row.font = { bold: true, color: { argb: INK }, size: 11 }
  row.alignment = { vertical: 'middle' }
  row.height = 20
  row.eachCell((c) => {
    c.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: HEAD } }
    c.border = { bottom: { style: 'thin', color: { argb: LINE } } }
  })
}
export function titleRows(ws: ExcelJS.Worksheet, title: string, sub: string) {
  ws.addRow([title]).font = { bold: true, size: 14, color: { argb: INK } }
  ws.addRow([sub]).font = { size: 10.5, color: { argb: MUTED } }
  ws.addRow([])
}

export async function buildCalcXlsx(m: AnbudDocModel): Promise<Blob> {
  const wb = new ExcelJS.Workbook()
  wb.created = new Date()
  wb.title = `Kalkyl – ${m.project.name}`

  // Kalkyl
  const k = wb.addWorksheet('Kalkyl', { views: [{ state: 'frozen', ySplit: 4 }] })
  k.columns = [
    { key: 'nr', width: 7 }, { key: 'name', width: 52 }, { key: 'q', width: 10 }, { key: 'unit', width: 8 },
    { key: 't', width: 10 }, { key: 'h', width: 12 }, { key: 'status', width: 22 }, { key: 'src', width: 34 }, { key: 'norm', width: 52 },
  ]
  titleRows(k, `Kalkyl – ${m.project.name}`, `${m.project.client} · ${m.project.contract} · ${m.totalHoursText} · ${m.date}`)
  styleHeader(k.addRow(['Nr', 'Post', 'Mängd', 'Enhet', 'Tid/enh', 'Timmar', 'Status', 'Källa', 'Norm']))
  const secName = new Map(m.moments.map((s) => [s.k, s.name]))
  let cur = ''
  for (const r of m.calcRows) {
    if (r.outside) continue
    if (r.sec !== cur) {
      cur = r.sec
      const sr = k.addRow([r.sec, secName.get(r.sec) ?? ''])
      sr.font = { bold: true, color: { argb: INK } }
      sr.eachCell({ includeEmpty: true }, (c) => { c.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: SEC } } })
      for (let i = 3; i <= 9; i++) sr.getCell(i).fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: SEC } }
    }
    const row = k.addRow([r.nr, r.name, r.q, r.unit, r.unit === '%' ? r.t : r.t, r.inTotal ? r.h : 0, r.status, r.src, r.norm])
    row.getCell(5).numFmt = r.unit === '%' ? '0%' : TIME
    row.getCell(3).numFmt = r.unit === '%' ? '#,##0.0" h"' : '#,##0.##'
    row.getCell(6).numFmt = HOURS
    row.alignment = { vertical: 'top', wrapText: false }
    row.getCell(2).alignment = { wrapText: true, vertical: 'top' }
    row.getCell(9).alignment = { wrapText: true, vertical: 'top' }
  }
  const tot = k.addRow(['', 'Totalt', null, null, null, m.totalHours])
  tot.font = { bold: true, color: { argb: INK } }
  tot.getCell(6).numFmt = HOURS
  tot.eachCell((c) => { c.border = { top: { style: 'thin', color: { argb: INK } } } })

  const opts = m.calcRows.filter((r) => r.outside)
  if (opts.length) {
    k.addRow([])
    k.addRow(['', 'Utanför totalen']).font = { bold: true, color: { argb: INK } }
    for (const r of opts) {
      const row = k.addRow([r.nr, r.name, r.q, r.unit, r.t, r.h, r.status, r.src, r.norm])
      row.getCell(5).numFmt = TIME
      row.getCell(6).numFmt = HOURS
      row.getCell(2).alignment = { wrapText: true, vertical: 'top' }
    }
  }
  k.autoFilter = { from: { row: 4, column: 1 }, to: { row: 4, column: 9 } }

  // Moment
  const mo = wb.addWorksheet('Moment', { views: [{ state: 'frozen', ySplit: 4 }] })
  mo.columns = [{ width: 7 }, { width: 44 }, { width: 13 }, { width: 13 }, { width: 13 }, { width: 13 }, { width: 13 }, { width: 9 }]
  titleRows(mo, `Moment – ${m.project.name}`, `${m.mont} montörer ≈ ${m.weeks} ${m.weeks === 1 ? "vecka" : "veckor"}`)
  styleHeader(mo.addRow(['Nr', 'Moment', 'Timmar', 'Bekräftad', 'Räknad', 'Antagen', 'Satt av dig', 'Poster']))
  for (const s of m.moments) {
    const row = mo.addRow([s.k, s.name, s.h, s.B, s.R, s.A, s.I, s.posts])
    for (let i = 3; i <= 7; i++) row.getCell(i).numFmt = HOURS
  }
  const mt = mo.addRow(['', 'Totalt', m.totalHours, ...(['B', 'R', 'A', 'I'] as const).map((key) => m.moments.reduce((t, s) => t + s[key], 0)), m.moments.reduce((t, s) => t + s.posts, 0)])
  mt.font = { bold: true }
  for (let i = 3; i <= 7; i++) mt.getCell(i).numFmt = HOURS
  mt.eachCell((c) => { c.border = { top: { style: 'thin', color: { argb: INK } } } })

  // Frågor och risker
  const fr = wb.addWorksheet('Frågor och risker')
  fr.columns = [{ width: 6 }, { width: 60 }, { width: 50 }, { width: 18 }, { width: 16 }, { width: 30 }]
  titleRows(fr, `Frågor och risker – ${m.project.name}`, m.project.questionsDeadline ? `Sista dag för frågor ${m.project.questionsDeadline}` : '')
  styleHeader(fr.addRow(['Nr', 'Fråga', 'Varför', 'Påverkan', 'Poster', 'Källa']))
  for (const q of m.questions) {
    const row = fr.addRow([q.n, q.text, q.why, q.impact, q.posts.join(', '), q.src])
    row.alignment = { wrapText: true, vertical: 'top' }
  }
  if (m.risks.length) {
    fr.addRow([])
    styleHeader(fr.addRow(['', 'Risk', 'Beskrivning', 'Timmar', 'Hantering', 'Källa']))
    m.risks.forEach((r, i) => {
      const row = fr.addRow([i + 1, r.title, r.desc, r.range, r.handling, [r.src, r.posts.length ? `Poster ${r.posts.join(', ')}` : ''].filter(Boolean).join(' · ')])
      row.alignment = { wrapText: true, vertical: 'top' }
    })
  }
  if (m.terms.length) {
    fr.addRow([])
    styleHeader(fr.addRow(['', 'Villkor i AF', 'Citat', 'Källa', 'Hantering', 'Så hanteras det']))
    m.terms.forEach((t, i) => {
      const row = fr.addRow([i + 1, t.title, `”${t.quote}”`, t.src, t.handling, t.note])
      row.alignment = { wrapText: true, vertical: 'top' }
    })
  }

  const buf = await wb.xlsx.writeBuffer()
  return new Blob([buf], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
}
