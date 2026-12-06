/**
 * Anbud / Offert as PDF, built in the browser with @react-pdf/renderer (lazy-loaded).
 * Prints the client's form as filled in: typed values, readonly values, hours, lines and quotes.
 * Empty fields print as empty boxes. No sender name: the form's own fields carry what was typed.
 */
import { createElement as h, type ReactElement, type ReactNode } from 'react'
import { Document, Font, Page, StyleSheet, Text, View, pdf } from '@react-pdf/renderer'
import type { AnbudDocModel, ModelField, ModelSection } from './model'

let fontsReady = false
function registerFonts() {
  if (fontsReady) return
  const base = typeof location !== 'undefined' ? location.origin : ''
  Font.register({
    family: 'Outfit',
    fonts: [
      { src: `${base}/fonts/Outfit-Regular.ttf`, fontWeight: 400 },
      { src: `${base}/fonts/Outfit-Bold.ttf`, fontWeight: 700 },
    ],
  })
  Font.registerHyphenationCallback((w) => [w])
  fontsReady = true
}

/** Outfit has no U+202F or ≈: swap for glyphs it has. */
const tx = (s: string | undefined) => (s ?? '').replace(/[  ]/g, ' ').replace(/≈/g, 'ca')

const INK = '#17162B', MUTED = '#5F5E6B', LINE = '#D9D8D4', SOFT = '#F6F5F2'
// Footer uses top (A4 = 841.89 pt): react-pdf drops a bottom-anchored dynamic text when lineHeight is set.
const s = StyleSheet.create({
  page: { fontFamily: 'Outfit', fontSize: 9.5, color: '#27272A', paddingTop: 46, paddingBottom: 56, paddingHorizontal: 50, lineHeight: 1.45 },
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', paddingBottom: 14, borderBottomWidth: 0.6, borderBottomColor: LINE },
  kicker: { fontSize: 8, letterSpacing: 0.6, color: MUTED },
  h1: { fontSize: 20, fontWeight: 700, color: INK, marginTop: 18, marginBottom: 4, lineHeight: 1.25 },
  sub: { fontSize: 10, color: MUTED },
  metaGrid: { flexDirection: 'row', flexWrap: 'wrap', marginTop: 14 },
  metaCell: { width: '50%', paddingRight: 16, marginBottom: 8 },
  metaLabel: { fontSize: 7.5, color: MUTED },
  metaVal: { fontSize: 10, color: INK, fontWeight: 700, marginTop: 1 },
  h2: { fontSize: 11.5, fontWeight: 700, color: INK, marginTop: 20, marginBottom: 6 },
  intro: { fontSize: 9.5, color: MUTED, marginBottom: 6 },
  table: { borderTopWidth: 0.6, borderTopColor: '#9A99A3' },
  th: { flexDirection: 'row', paddingVertical: 4, borderBottomWidth: 0.6, borderBottomColor: LINE },
  thText: { fontSize: 7.5, color: MUTED },
  row: { flexDirection: 'row', alignItems: 'center', paddingVertical: 5, borderBottomWidth: 0.6, borderBottomColor: LINE },
  label: { flex: 1, paddingRight: 10, color: INK },
  help: { fontSize: 8, color: MUTED, marginTop: 1 },
  hours: { width: 62, textAlign: 'right', paddingRight: 12, color: MUTED },
  valWrap: { width: 170, flexDirection: 'row', alignItems: 'center' },
  box: { flex: 1, minHeight: 17, borderWidth: 0.6, borderColor: '#BDBCB8', borderRadius: 2, paddingHorizontal: 5, paddingVertical: 2, justifyContent: 'center' },
  boxText: { color: INK, fontWeight: 700 },
  boxNum: { color: INK, fontWeight: 700, textAlign: 'right' },
  unit: { width: 34, paddingLeft: 5, fontSize: 8.5, color: MUTED },
  ro: { flex: 1, color: INK, fontWeight: 700 },
  bullet: { flexDirection: 'row', marginBottom: 3 },
  dot: { width: 12, color: MUTED },
  quote: { marginTop: 8, paddingLeft: 10, paddingVertical: 4, borderLeftWidth: 2, borderLeftColor: '#B4CBBC', backgroundColor: SOFT },
  quoteText: { color: INK },
  quoteSrc: { fontSize: 8, color: MUTED, marginTop: 3 },
  sign: { flexDirection: 'row', marginTop: 34 },
  signCell: { flex: 1, marginRight: 22 },
  signLine: { borderBottomWidth: 0.6, borderBottomColor: INK, height: 22 },
  signLabel: { fontSize: 7.5, color: MUTED, marginTop: 3 },
  footL: { position: 'absolute', left: 50, top: 806, fontSize: 7.5, color: MUTED },
  footR: { position: 'absolute', left: 300, right: 50, top: 806, fontSize: 7.5, color: MUTED, textAlign: 'right' },
})

const NUMERIC = new Set(['price', 'number', 'pct'])

function fieldRow(f: ModelField, showHours: boolean): ReactElement {
  const label = h(View, { style: s.label }, h(Text, null, tx(f.label)), f.help ? h(Text, { style: s.help }, tx(f.help)) : null)
  const hours = showHours ? h(Text, { style: s.hours }, tx(f.hoursText ?? '')) : null
  let val: ReactNode
  if (f.kind === 'readonly') {
    val = h(View, { style: s.valWrap }, h(Text, { style: s.ro }, tx(f.value)), h(Text, { style: s.unit }, /^[\d−-]/.test(f.value) ? tx(f.unit ?? '') : ''))
  } else {
    val = h(View, { style: s.valWrap },
      h(View, { style: s.box }, h(Text, { style: NUMERIC.has(f.kind) ? s.boxNum : s.boxText }, tx(f.value))),
      h(Text, { style: s.unit }, tx(f.unit ?? (f.kind === 'pct' ? '%' : f.kind === 'price' ? 'kr' : ''))))
  }
  return h(View, { key: f.id, style: s.row, wrap: false }, label, hours, val)
}

function section(sec: ModelSection): ReactElement {
  const showHours = sec.fields.some((f) => f.hoursText)
  const kids: ReactNode[] = [h(Text, { key: 'h', style: s.h2, minPresenceAhead: 40 }, `${sec.nr} · ${tx(sec.title)}`)]
  if (sec.intro) kids.push(h(Text, { key: 'i', style: s.intro }, tx(sec.intro)))
  if (sec.fields.length) {
    kids.push(h(View, { key: 't', style: s.table },
      h(View, { style: s.th, wrap: false },
        h(Text, { style: { ...s.thText, flex: 1 } }, ''),
        showHours ? h(Text, { style: { ...s.thText, width: 62, textAlign: 'right', paddingRight: 12 } }, 'Timmar') : null,
        h(Text, { style: { ...s.thText, width: 170 } }, '')),
      ...sec.fields.map((f) => fieldRow(f, showHours))))
  }
  if (sec.lines.length) {
    kids.push(h(View, { key: 'l', style: { marginTop: sec.fields.length ? 8 : 0 } },
      ...sec.lines.map((l, i) => h(View, { key: i, style: s.bullet, wrap: false }, h(Text, { style: s.dot }, '•'), h(Text, { style: { flex: 1 } }, tx(l))))))
  }
  if (sec.quote) {
    kids.push(h(View, { key: 'q', style: s.quote, wrap: false },
      h(Text, { style: s.quoteText }, `”${tx(sec.quote.text)}”`),
      sec.quote.src ? h(Text, { style: s.quoteSrc }, `Citat ur ${tx(sec.quote.src)}`) : null))
  }
  return h(View, { key: sec.id }, ...kids)
}

export function AnbudPdf(m: AnbudDocModel): ReactElement {
  const p = m.project
  const meta: [string, string][] = [
    ['Till', m.recipient],
    ['Projekt', p.name],
    ['Entreprenad', p.contract],
    ['Roll', p.role],
    ['Sista anbudsdag', p.deadline],
    ['Datum', m.date],
  ]
  return h(Document, { title: m.docTitle.includes(p.name) ? m.docTitle : `${m.docTitle} – ${p.name}`, language: 'sv' },
    h(Page, { size: 'A4', style: s.page },
      h(View, { style: s.head },
        h(View, null, h(Text, { style: s.kicker }, `${m.title.toUpperCase()} · ${tx(p.name).toUpperCase()}`)),
        h(Text, { style: s.kicker }, `Datum ${m.date}`)),
      h(Text, { style: s.h1 }, tx(m.docTitle)),
      m.sub ? h(Text, { style: s.sub }, tx(m.sub)) : null,
      h(View, { style: s.metaGrid }, ...meta.filter(([, v]) => v).map(([l, v]) => h(View, { key: l, style: s.metaCell }, h(Text, { style: s.metaLabel }, l), h(Text, { style: s.metaVal }, tx(v))))),
      ...m.sections.map(section),
      h(View, { style: s.sign, wrap: false },
        ...['Ort och datum', 'Underskrift', 'Namnförtydligande'].map((l) => h(View, { key: l, style: s.signCell }, h(View, { style: s.signLine }), h(Text, { style: s.signLabel }, l)))),
      h(Text, { style: s.footL, fixed: true }, m.docTitle.includes(p.name) ? tx(m.docTitle) : `${tx(m.docTitle)} – ${tx(p.name)}`),
      h(Text, { style: s.footR, fixed: true, render: ({ pageNumber, totalPages }: { pageNumber: number; totalPages: number }) => `Sida ${pageNumber} av ${totalPages}` }),
    ))
}

export async function buildPdf(m: AnbudDocModel): Promise<Blob> {
  registerFonts()
  // react-pdf's types want a <Document> element; AnbudPdf returns exactly that.
  return pdf(AnbudPdf(m) as Parameters<typeof pdf>[0]).toBlob()
}
