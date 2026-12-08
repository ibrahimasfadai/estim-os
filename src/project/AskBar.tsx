// Owner: U2. Fixed bar at the bottom of a project (Main.dc.html 1518–1525): "Ändra kalkylen".
import { useState, type FormEvent } from 'react'
import { ArrowUp, Sparkles } from 'lucide-react'
import { useProject } from './context'
import { setSetting } from '../state/store'
import { toast } from '../export/download'
import { crewSpan } from './tabs/parts/ov-shared'
import { askParse } from './ask'

export function AskBar() {
  const { id, b, calc } = useProject()
  const [q, setQ] = useState('')
  const send = (e: FormEvent) => {
    e.preventDefault()
    const r = askParse(q)
    if (!r) return
    if (r.kind === 'mont') {
      const s = b.settings.flatMap((g) => g.items).find((x) => x.id === 'mont')
      const n = Math.max(s?.min ?? 1, Math.min(s?.max ?? 80, r.n))
      setSetting(id, 'mont', n === s?.value ? undefined : n)
      const sp = crewSpan(calc, n)
      toast(`Räknat med ${n} ${n === 1 ? 'montör' : 'montörer'}: ≈ ${sp.n} ${sp.unit} på plats. Timmar och pris är oförändrade.`)
    } else toast(r.msg)
    setQ('')
  }
  return (
    <form data-askbar onSubmit={send} style={{ position: 'fixed', left: '50%', bottom: 20, transform: 'translateX(-50%)', zIndex: 55, width: 'min(620px, calc(100% - 32px))', display: 'flex', alignItems: 'center', gap: 8, background: 'rgba(255,255,255,.92)', WebkitBackdropFilter: 'blur(18px)', backdropFilter: 'blur(18px)', borderRadius: 999, padding: '6px 6px 6px 18px', boxShadow: 'inset 0 0 0 1px #EBEAE6,0 14px 40px rgba(23,22,43,.12)' }}>
      <label htmlFor="estimAsk" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>Ändra kalkylen</label>
      <Sparkles size={16} strokeWidth={1.6} color="var(--ink-2)" style={{ flex: 'none' }} />
      <input id="estimAsk" data-testid="ask-input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ändra kalkylen: ”räkna med 3 montörer” eller ”ta med option A”"
        style={{ flex: 1, minWidth: 0, height: 40, border: 0, outline: 0, background: 'transparent', font: 'inherit', fontSize: 14, color: 'var(--ink)' }} />
      <button type="submit" className="b" aria-label="Skicka" style={{ width: 40, height: 40, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#1F1C3B', color: '#fff', flex: 'none' }}>
        <ArrowUp size={16} strokeWidth={2} />
      </button>
    </form>
  )
}
