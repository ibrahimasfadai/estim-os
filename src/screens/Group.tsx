// Owner: U1. Koncernöversikt (Main.dc.html 205–286, g 3230–3290): every tender in the group's companies.
// Sample rows, marked as such on the page. Rows for our own projects open them; the rest answer with a toast.
import { useState, type CSSProperties } from 'react'
import { useNavigate } from 'react-router'
import { useStore } from '../state/store'
import { toast } from '../export/download'
import { fmtNum } from '../lib/format'
import type { ProjectId } from '../types/bundle'

const B = ['Nordel Installation', 'Västra Kraft El', 'Elkraft Öst', 'Mälarvent', 'Rörteknik Syd']
type Sig = 'krock' | 'sam' | 'kap' | 'vite' | ''
type Row = [name: string, kund: string, bolag: number, disc: string, status: string, mkr: number, h: number, date: string, sig: Sig, sigTxt: string, open?: ProjectId]
const R: Row[] = [
  ['BRF Fågeln – laddboxar', 'BRF Fågeln', 0, 'El', 'Utkast', 0.3, 68, '11 dec', '', '', 'fageln'],
  ['Bilhallen Kv. Kolven', 'Mälardalens Bil AB', 0, 'El', 'Läser', 4.1, 4344, '21 dec', 'krock', 'Räknas även av Elkraft Öst', 'kolven'],
  ['Bilhallen Kv. Kolven', 'Mälardalens Bil AB', 2, 'El', 'Utkast', 4.3, 4610, '21 dec', 'krock', 'Räknas även av Nordel'],
  ['Kv. Ekorren – stambyte', 'Fastighetsbolaget', 4, 'VVS', 'Utkast', 11.2, 9800, '18 dec', 'sam', 'El räknas av Västra Kraft El'],
  ['Kv. Ekorren – stambyte', 'Fastighetsbolaget', 1, 'El', 'Läser', 3.6, 9267, '18 dec', 'sam', 'VVS räknas av Rörteknik Syd', 'ekorren'],
  ['Logistikcenter Torsvik', 'Torsvik Logistik AB', 2, 'El', 'Ny', 18.5, 0, '20 jan', 'kap', 'Montörer saknas v. 6–14'],
  ['Kontorshus Kvarnen', 'Kvarnen Fastigheter AB', 3, 'Ventilation', 'Utkast', 5.2, 4020, '15 dec', 'vite', 'Vite per påbörjad vecka'],
  ['Skola Norra Ängen', 'Skolfastigheter AB', 3, 'Ventilation', 'Inskickat', 6.8, 5900, '28 nov', '', ''],
  ['Idrottshall Ekbacken', 'Fritidsfastigheter AB', 0, 'El', 'Inskickat', 3.3, 2780, '2 dec', '', ''],
  ['Vårdcentral Hagen', 'Regionfastigheter AB', 1, 'El', 'Vunnet', 2.9, 2450, '14 nov', '', ''],
  ['Hotell Fjärden', 'Fjärden Hotell AB', 2, 'El', 'Vunnet', 7.9, 6540, '21 nov', '', ''],
  ['Brf Sjöglimten', 'Brf Sjöglimten', 4, 'VVS', 'Förlorat', 1.4, 1100, '7 nov', '', ''],
]
const ST: Record<string, string> = { Ny: '#B4B4B4', Läser: '#17162B', Utkast: '#D6BFA0', Inskickat: '#8FA3B8', Vunnet: '#5E8A70', Förlorat: '#D39484' }
const SG: Record<Exclude<Sig, ''>, [string, string, string]> = { krock: ['#F8F0ED', '#A35F50', '#D39484'], sam: ['#EEF3EF', '#4D7560', '#5E8A70'], kap: ['#F7F3EC', '#735E40', '#D6BFA0'], vite: ['#F3F2EF', '#5F5E6B', '#B4B4B4'] }
const AL: [Exclude<Sig, ''>, string, string, string][] = [
  ['krock', 'Två bolag räknar på Bilhallen Kv. Kolven', 'Nordel Installation och Elkraft Öst har laddat upp samma förfrågningsunderlag. Kalkylerna skiljer 266 h.', 'Krock'],
  ['sam', 'El och VVS i Kv. Ekorren räknas i två bolag', 'Rörteknik Syd räknar VVS och Västra Kraft El räknar el. Kan lämnas som ett samlat anbud från koncernen.', 'Samordning'],
  ['kap', 'Elkraft Öst saknar montörer för Logistikcenter Torsvik', 'Kalkylen kräver 6 montörer v. 6–14. Elkraft Öst är belagt till 97 %, Rörteknik Syd har lediga montörer.', 'Kapacitet'],
]
const COLS = 'minmax(190px,2fr) minmax(150px,1.3fr) 64px 104px 96px 84px 104px minmax(150px,1.3fr)'

const mk = (x: number) => x.toLocaleString('sv-SE', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const sum = (a: Row[]) => a.reduce((x, r) => x + r[5], 0)
const chip = (on: boolean): CSSProperties => ({ height: 32, padding: '0 12px', borderRadius: 999, fontSize: 13, whiteSpace: 'nowrap', display: 'inline-flex', alignItems: 'center', gap: 6, ...(on ? { background: '#1F1C3B', color: '#fff' } : { color: 'var(--ink-2)', boxShadow: 'inset 0 0 0 1px #EBEAE6' }) })

export default function Group() {
  const nav = useNavigate()
  const addProject = useStore((s) => s.addProject)
  const [gB, setB] = useState('all'), [gD, setD] = useState('all')
  const pass = (r: Row) => (gB === 'all' || String(r[2]) === gB) && (gD === 'all' || r[3] === gD)
  const rows = R.filter((r) => pass(r))
  const live = R.filter((r) => ['Ny', 'Läser', 'Utkast'].includes(r[4])), sent = R.filter((r) => r[4] === 'Inskickat'), won = R.filter((r) => r[4] === 'Vunnet')
  const maxV = Math.max(...B.map((_, i) => sum(live.filter((r) => r[2] === i))))
  const clear = () => { setB('all'); setD('all') }
  const open = (r: Row) => {
    if (r[10]) { addProject(r[10]); nav(`/p/${r[10]}/oversikt`) }
    else toast(`I verktyget öppnas ${r[0]} här, med samma översikt som Kv. Ekorren.`)
  }
  const kpis = [
    { label: 'Pågående kalkyler', value: String(live.length), unit: 'st', sub: `${mk(sum(live))} Mkr i anbudsvärde` },
    { label: 'Inskickade, väntar besked', value: String(sent.length), unit: 'st', sub: `${mk(sum(sent))} Mkr` },
    { label: 'Vunna i år', value: mk(sum(won)), unit: 'Mkr', sub: `${won.length} anbud` },
    { label: 'Signaler', value: String(AL.length), unit: 'st', sub: 'Krockar, samordning och kapacitet' },
  ]
  const div = <span style={{ width: 1, height: 22, background: '#EBEAE6' }} />

  return (
    <div data-testid="group" style={{ padding: '20px 28px 64px', width: '100%', display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 1320 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginTop: -6 }}>
        <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>Alla anbud i koncernens bolag, uppdaterat när ett bolag laddar upp eller ändrar.</span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(210px,1fr))', gap: 16 }}>
        {kpis.map((k) => (
          <div key={k.label} className="card" style={{ padding: '22px 24px 20px' }}>
            <div style={{ fontSize: 13, color: 'var(--ink-2)' }}>{k.label}</div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 12 }}><span className="num" style={{ fontSize: 38, fontWeight: 300, letterSpacing: '-0.03em', lineHeight: 1 }}>{k.value}</span><span style={{ fontSize: 14, color: 'var(--ink-2)' }}>{k.unit}</span></div>
            <div className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)', marginTop: 10 }}>{k.sub}</div>
          </div>
        ))}
      </div>

      <section className="card" aria-labelledby="gSigH" style={{ padding: '20px 24px 8px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}>
          <h2 id="gSigH" style={{ margin: 0, fontSize: 17, fontWeight: 400 }}>Signaler</h2>
          <span className="num" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{AL.length} att ta ställning till</span>
        </div>
        <div style={{ marginTop: 8 }}>
          {AL.map(([k, title, sub, tag]) => {
            const sg = SG[k]
            return (
              <button key={k} className="b hov" onClick={() => { setB('all'); setD('all') }} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) auto', gap: 14, alignItems: 'center', width: '100%', padding: '14px 8px', borderTop: '1px solid #EBEAE6', borderRadius: 10, textAlign: 'left' }}>
                <span style={{ minWidth: 0 }}><span style={{ display: 'block', fontSize: 14.5 }}>{title}</span><span style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3, lineHeight: 1.5 }}>{sub}</span></span>
                <span style={{ display: 'inline-flex', alignItems: 'center', height: 26, padding: '0 10px', borderRadius: 999, fontSize: 12, whiteSpace: 'nowrap', background: sg[0], color: sg[1] }}>{tag}</span>
              </button>
            )
          })}
        </div>
      </section>

      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--ink-2)' }}>Bolag
          <select className="in" value={gB} onChange={(e) => setB(e.target.value)} style={{ height: 36, borderRadius: 999, padding: '0 12px' }}>
            <option value="all">Alla bolag</option>
            {B.map((l, i) => <option key={l} value={String(i)}>{l}</option>)}
          </select>
        </label>
        {div}
        <div role="group" aria-label="Disciplin" style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
          {['all', 'El', 'VVS', 'Ventilation'].map((k) => <button key={k} className="b hovp" aria-pressed={gD === k} onClick={() => setD(k)} style={chip(gD === k)}>{k === 'all' ? 'Alla' : k}</button>)}
        </div>
      </div>

      <div className="card" style={{ overflow: 'hidden' }}><div style={{ overflowX: 'auto' }}><div style={{ minWidth: 980 }}>
        <div style={{ display: 'grid', gridTemplateColumns: COLS, gap: 16, alignItems: 'center', padding: '12px 22px', fontSize: 12, fontWeight: 500, color: 'var(--ink-2)', borderBottom: '1px solid rgba(0,0,0,.06)' }}>
          <span>Projekt</span><span>Bolag</span><span>Disciplin</span><span>Status</span><span style={{ textAlign: 'right' }}>Värde</span><span style={{ textAlign: 'right' }}>Timmar</span><span>Anbudsdag</span><span>Signal</span>
        </div>
        {rows.map((r, i) => {
          const sg = r[8] ? SG[r[8]] : null
          return (
            <button key={i} className="b hov" data-testid={r[10] ? `group-open-${r[10]}` : undefined} onClick={() => open(r)} style={{ display: 'grid', gridTemplateColumns: COLS, gap: 16, alignItems: 'center', width: '100%', padding: '13px 22px', borderBottom: '1px solid rgba(0,0,0,.05)', textAlign: 'left' }}>
              <span style={{ minWidth: 0 }}><span className="ell" style={{ display: 'block', fontSize: 14, fontWeight: 500 }}>{r[0]}</span><span className="ell" style={{ display: 'block', fontSize: 12.5, color: 'var(--ink-2)', marginTop: 3 }}>{r[1]}</span></span>
              <span className="ell" style={{ fontSize: 13.5 }}>{B[r[2]]}</span>
              <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>{r[3]}</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13, whiteSpace: 'nowrap' }}><span style={{ width: 7, height: 7, borderRadius: '50%', flex: 'none', background: ST[r[4]] }} />{r[4]}</span>
              <span className="num" style={{ textAlign: 'right', fontSize: 14 }}>{mk(r[5])} Mkr</span>
              <span className="num" style={{ textAlign: 'right', fontSize: 13.5, color: 'var(--ink-2)' }}>{r[6] ? fmtNum(r[6]) : '–'}</span>
              <span style={{ fontSize: 13.5, whiteSpace: 'nowrap' }}>{r[7]}</span>
              <span style={{ minWidth: 0 }}>
                {sg && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, maxWidth: '100%', height: 26, padding: '0 10px', borderRadius: 999, fontSize: 12, background: sg[0], color: sg[1] }}><span style={{ width: 6, height: 6, borderRadius: '50%', flex: 'none', background: sg[2] }} /><span className="ell">{r[9]}</span></span>}
              </span>
            </button>
          )
        })}
        {rows.length === 0 && (
          <div style={{ padding: '36px 22px', textAlign: 'center', fontSize: 14, color: 'var(--ink-2)' }}>
            Inga anbud matchar filtret. <button className="b" onClick={clear} style={{ color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Visa alla</button>
          </div>
        )}
      </div></div></div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(340px,1fr))', gap: 16 }}>
        <section className="card" aria-labelledby="gValH" style={{ padding: '22px 24px 18px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12 }}><h2 id="gValH" style={{ margin: 0, fontSize: 17, fontWeight: 400 }}>Pågående anbudsvärde per bolag</h2><span style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>Mkr</span></div>
          <div style={{ marginTop: 14, display: 'flex', flexDirection: 'column', gap: 14 }}>
            {B.map((name, i) => {
              const v = sum(live.filter((r) => r[2] === i))
              return (
                <div key={name} style={{ display: 'grid', gridTemplateColumns: 'minmax(0,150px) minmax(0,1fr) 52px', gap: 12, alignItems: 'center' }}>
                  <span className="ell" style={{ fontSize: 13.5 }}>{name}</span>
                  <span style={{ display: 'flex', gap: 3, height: 8 }}><span style={{ display: 'block', height: '100%', borderRadius: 4, background: 'rgba(23,22,43,.7)', width: `${Math.max(2, (v / (maxV || 1)) * 100)}%` }} /></span>
                  <span className="num" style={{ fontSize: 13, textAlign: 'right' }}>{mk(v)}</span>
                </div>
              )
            })}
          </div>
        </section>
      </div>
    </div>
  )
}
