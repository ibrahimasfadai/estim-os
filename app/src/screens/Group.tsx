// Owner: U1. Koncernöversikt (reference design "estim – Dashboard", 8 Dec 2026): every tender in the group's
// companies, filtered by company. Sample rows; rows for our own projects open them, the rest answer with a toast.
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useStore } from '../state/store'
import { toast } from '../export/download'
import type { ProjectId } from '../types/bundle'

const B = ['Nordel Installation', 'Västra Kraft El', 'Elkraft Öst', 'Mälarvent', 'Rörteknik Syd']
type Row = [name: string, kund: string, bolag: number, disc: string, mkr: number, date: string, open?: ProjectId]
const R: Row[] = [
  ['BRF Fågeln – laddboxar', 'BRF Fågeln', 0, 'El', 0.3, '11 dec', 'fageln'],
  ['Bilhallen Kv. Kolven', 'Mälardalens Bil AB', 0, 'El', 4.1, '21 dec', 'kolven'],
  ['Bilhallen Kv. Kolven', 'Mälardalens Bil AB', 2, 'El', 4.3, '21 dec'],
  ['Kv. Ekorren – stambyte', 'Fastighetsbolaget', 4, 'VVS', 11.2, '18 dec'],
  ['Kv. Ekorren – stambyte', 'Fastighetsbolaget', 1, 'El', 3.6, '18 dec', 'ekorren'],
  ['Logistikcenter Torsvik', 'Torsvik Logistik AB', 2, 'El', 18.5, '20 jan'],
  ['Kontorshus Kvarnen', 'Kvarnen Fastigheter AB', 3, 'Ventilation', 5.2, '15 dec'],
  ['Skola Norra Ängen', 'Skolfastigheter AB', 3, 'Ventilation', 6.8, '28 nov'],
  ['Idrottshall Ekbacken', 'Fritidsfastigheter AB', 0, 'El', 3.3, '2 dec'],
  ['Vårdcentral Hagen', 'Regionfastigheter AB', 1, 'El', 2.9, '14 nov'],
  ['Hotell Fjärden', 'Fjärden Hotell AB', 2, 'El', 7.9, '21 nov'],
  ['Brf Sjöglimten', 'Brf Sjöglimten', 4, 'VVS', 1.4, '7 nov'],
]
const COLS = 'minmax(190px,2fr) minmax(150px,1.3fr) 72px 104px 110px'
const mk = (x: number) => x.toLocaleString('sv-SE', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export default function Group() {
  const nav = useNavigate()
  const addProject = useStore((s) => s.addProject)
  const [gB, setB] = useState('all')
  const rows = R.filter((r) => gB === 'all' || String(r[2]) === gB)
  const open = (r: Row) => {
    if (r[6]) { addProject(r[6]); nav(`/p/${r[6]}/oversikt`) }
    else toast(`I verktyget öppnas ${r[0]} här, med samma översikt som Kv. Ekorren.`)
  }

  return (
    <div data-testid="group" style={{ padding: '20px 28px 64px', width: '100%', display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 1320 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--ink-2)' }}>Bolag
          <select className="in" value={gB} onChange={(e) => setB(e.target.value)} style={{ height: 36, borderRadius: 999, padding: '0 12px' }}>
            <option value="all">Alla bolag</option>
            {B.map((l, i) => <option key={l} value={String(i)}>{l}</option>)}
          </select>
        </label>
      </div>

      <div className="card" style={{ overflow: 'hidden' }}><div style={{ overflowX: 'auto' }}><div style={{ minWidth: 620 }}>
        <div style={{ display: 'grid', gridTemplateColumns: COLS, gap: 16, alignItems: 'center', padding: '12px 22px', fontSize: 12, fontWeight: 500, color: 'var(--ink-2)', borderBottom: '1px solid rgba(0,0,0,.06)' }}>
          <span>Projekt</span><span>Bolag</span><span>Disciplin</span><span style={{ textAlign: 'right' }}>Värde</span><span>Anbudsdag</span>
        </div>
        {rows.map((r, i) => (
          <button key={i} className="b hov" data-testid={r[6] ? `group-open-${r[6]}` : undefined} onClick={() => open(r)} style={{ display: 'grid', gridTemplateColumns: COLS, gap: 16, alignItems: 'center', width: '100%', padding: '13px 22px', borderBottom: '1px solid rgba(0,0,0,.05)', textAlign: 'left' }}>
            <span style={{ minWidth: 0 }}><span className="ell" style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>{r[0]}</span><span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3 }}>{r[1]}</span></span>
            <span className="ell" style={{ fontSize: 13.5 }}>{B[r[2]]}</span>
            <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>{r[3]}</span>
            <span className="num" style={{ textAlign: 'right', fontSize: 14 }}>{mk(r[4])} Mkr</span>
            <span style={{ fontSize: 13.5, whiteSpace: 'nowrap' }}>{r[5]}</span>
          </button>
        ))}
        {rows.length === 0 && (
          <div style={{ padding: '36px 22px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>
            Inga anbud matchar filtret. <button className="b" onClick={() => setB('all')} style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Visa alla</button>
          </div>
        )}
      </div></div></div>
    </div>
  )
}
