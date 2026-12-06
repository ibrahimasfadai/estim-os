/** Minimal, type-valid bundle for UI work before the real data lands. Not shipped in the storyboard. */
import type { ProjectBundle, ProjectId } from '../../types/bundle'

export function fixture(id: ProjectId, name: string): ProjectBundle {
  const pages = (n: number) => Array.from({ length: n }, (_, i) => ({ status: (i === 0 ? 'info' : 'read') as 'info' | 'read', summary: `Sida ${i + 1}` }))
  return {
    meta: { id, name, client: 'Beställare AB', kind: 'Ombyggnad', deadline: '2026-12-21', questionsDeadline: '2026-12-07', contract: 'Totalentreprenad', role: 'Underentreprenör el', status: 'Under kalkyl', kpi: { label: 'sidor', count: 28 }, addedAt: '2026-12-07T09:00:00' },
    files: [{ name: 'E-BSK.pdf', folder: 'EL', pages: 28, doc: 'bsk' }],
    docs: [
      { id: 'bsk', name: 'Rambeskrivning el och tele (E-BSK)', short: 'E-BSK', group: 'EL', type: 'Teknisk beskrivning el', file: 'E-BSK.pdf', kind: 'pdf', view: 'page', relevant: true, pages: pages(28) },
      { id: 'e-63f-01-1100', name: 'E-63F-01-1100 Belysning plan 10', short: 'E-63F-01-1100', group: 'EL', type: 'Ritning', file: 'E-63F-01-1100.pdf', kind: 'pdf', view: 'deepzoom', relevant: true, pages: pages(1), sheet: { code: 'E-63F-01-1100', title: 'Belysning plan 10', scale: '1:100', size: 'A0+' } },
    ],
    sections: [{ k: '2', name: 'Etablering, byggström, provisorier' }, { k: '6', name: 'Belysning' }, { k: '12', name: 'Ledning och tillägg' }],
    posts: [
      { nr: '2.4', sec: '2', name: 'Tillfällig matning Tanka-stationen vid centralbyte', q: 1, unit: 'st', t: 16, lvl: 'B', basis: 'Bedömt: två omkopplingar à 8 h', refs: [{ d: 'bsk', p: 12, q: 'får ej under några omständigheter göras spänningslös' }], noDrawing: true },
      { nr: '6.1', sec: '6', name: 'L1i Sky OP 600×600 infälld DALI', q: 825, unit: 'st', t: 0.55, lvl: 'R', norm: { code: 'E7214576', label: 'Armatur', h: 0.41 }, add: { h: 0.14, label: 'infälld, DALI' }, refs: [{ d: 'e-63f-01-1100', p: 1, sym: { codes: ['L1i'] } }], qFrom: { doc: 'e-63f-01-1100', codes: ['L1i'] } },
      { nr: '12.1', sec: '12', name: 'Ombyggnadstillägg 10 % på moment 2–6', q: null, unit: '%', t: 0.1, lvl: 'A', pctOf: { secs: ['2', '6'], label: 'moment 2–6' }, editableRate: true, basis: 'Sektionsdata avser nyproduktion', refs: [] },
    ],
    settings: [{ id: 'bem', label: 'Bemanning', items: [{ id: 'mont', label: 'Montörer', value: 4, min: 1, max: 12, step: 1 }] }],
    crew: { mont: 4, hoursPerWeek: 40 },
    questions: [{ id: 'q1', n: 1, text: 'När kan centralerna göras spänningslösa?', why: 'Avgör provisorier', impact: '+0–45 h', posts: ['2.4'], refs: [{ d: 'bsk', p: 12, q: 'får ej under några omständigheter göras spänningslös' }] }],
    risks: [{ id: 'r1', title: 'Tanka kräver avbrott i samråd', desc: 'Avbrott bara efter samråd', lo: 0, hi: 45, handling: 'kalkyl', posts: ['2.4'], refs: [{ d: 'bsk', p: 12 }], q: 'q1' }],
    terms: [],
    flags: [],
    krav: [],
    checklist: [{ id: 'c1', label: 'Tillfällig matning Tanka', state: 'med', posts: ['2.4'] }],
    tables: [],
    products: [],
    overview: { scopeIn: ['Belysning'], scopeOut: ['Bygg'], lead: '' },
    reading: { rows: [{ label: 'E-BSK.pdf', pages: 28 }], steps: ['Hittar projektuppgifter', 'Bygger kalkylen', 'Kopplar posterna'], summary: [] },
    fill: [{ k: 'name', label: 'Projekt', value: name }],
    anbud: { title: 'Anbud', docTitle: 'Anbud el', recipient: 'Beställare AB', sections: [{ id: 's1', title: 'Pris', fields: [{ id: 'pris', label: 'Anbudssumma', kind: 'price', unit: 'kr' }] }], exports: ['pdf'] },
    copy: {},
    search: { suggest: ['Tanka'] },
  }
}
