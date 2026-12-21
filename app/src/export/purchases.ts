/** The purchase list for Symbrio from a result this browser keeps: Inköpslista's rows, with article, quantity, unit
 * and E-nummer, written as the private server writes it (api/review.py, purchases). Swedish separators, so a
 * spreadsheet in Sweden opens it in columns, and a byte order mark, so it reads the letters. A count Inköpslista
 * shows as missing is left empty. A spreadsheet runs a cell that starts as a formula does, so such tender text starts
 * with an apostrophe. */
import type { Product } from '../types/bundle'

const cell = (s: string) => (s.includes(';') || s.includes('"') || s.includes('\n') || s.includes('\r') ? `"${s.replaceAll('"', '""')}"` : s)
const asText = (s: string) => (s && ['=', '+', '-', '@', '\t', '\r'].includes(s[0]) ? `'${s}` : s)

export function purchaseCsv(products: Pick<Product, 'name' | 'q' | 'unit' | 'enr' | 'lvl'>[]): Blob {
  const rows = products.map((p) => [asText(p.name), p.q == null || p.lvl === 'SM' ? '' : String(p.q).replace('.', ','), asText(p.unit), asText(p.enr ?? '')])
  const text = [['Artikel', 'Mängd', 'Enhet', 'E-nummer'], ...rows].map((r) => r.map(cell).join(';') + '\r\n').join('')
  return new Blob(['\ufeff' + text], { type: 'text/csv;charset=utf-8' })
}
