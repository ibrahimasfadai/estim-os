// Owner: U1. Start screen (Main.dc.html home 291–312): greeting, a prompt with attached documents, suggestion chips, recent projects.
import { useEffect, useRef, useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router'
import { ArrowRight, ArrowUp, FileText, Link2, Paperclip, ShieldCheck } from 'lucide-react'
import { EstimIcon } from '../ui/Brand'
import { useStore } from '../state/store'
import { useBundles } from '../app/data'
import { preloadKolven } from '../app/preload'
import { acceptDrop, filesFromDrop, filesFromInput, samplePending, useUpload, type DropResult } from '../app/upload'
import { toast } from '../export/download'

let visits = 0

const SAMPLE = 'Kv. Ekorren'
const CHIPS = [`Räkna el i ${SAMPLE}, vi är UE`, 'Vi har 4 montörer från mars', 'Ta med option A och B separat']

export default function Home() {
  const nav = useNavigate()
  const [play] = useState(() => ++visits)
  const added = useStore((s) => s.added)
  const queued = useStore((s) => s.queued)
  const recent = added.slice(0, 3)
  const bundles = useBundles(recent)
  const [text, setText] = useState('')
  const [drop, setDrop] = useState<DropResult | null>(null)
  const [busy, setBusy] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { preloadKolven() }, [])

  const hr = new Date().getHours()
  const greeting = hr < 10 ? 'God morgon' : hr < 17 ? 'God eftermiddag' : 'God kväll'

  const take = async (get: () => Promise<DropResult>) => {
    setBusy(true)
    try { const r = await get(); if (r.files.length) setDrop(r) } finally { setBusy(false) }
  }
  // a drop goes to the file list (Nytt projekt), "Bifoga underlag" attaches to the prompt
  const onDrop = async (e: DragEvent) => {
    e.preventDefault()
    const dt = e.dataTransfer
    setBusy(true)
    try { const p = await acceptDrop(await filesFromDrop(dt)); if (p) nav('/nytt') } finally { setBusy(false) }
  }

  const send = async () => {
    const prompt = text.trim() || `Räkna el-entreprenaden i ${SAMPLE}. Vi lämnar som UE till totalentreprenören.`
    const p = drop ? await acceptDrop(drop) : samplePending('ekorren', `${SAMPLE} förfrågningsunderlag`)
    if (!p) return
    useUpload.getState().setPending({ ...p, prompt })
    nav('/nytt/las')
  }
  const chipNames = drop ? (drop.zip ? [drop.zip] : drop.folder ? [drop.folder] : drop.files.slice(0, 3).map((f) => f.name)) : []

  return (
    <div style={{ padding: '12vh 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' }}>
      <div style={{ width: '100%', maxWidth: 680, display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
        <h1 style={{ margin: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10, fontSize: 28, fontWeight: 500, letterSpacing: '-0.02em', color: 'var(--ink)' }}>
          <EstimIcon size={30} play={play} />
          <span>{greeting}</span>
        </h1>
        <div style={{ fontSize: 14, color: 'var(--ink-2)', marginTop: 10, textAlign: 'center', lineHeight: 1.55 }}>Beskriv jobbet och bifoga förfrågningsunderlaget. estim läser allt, räknar post för post och visar källan för varje siffra.</div>

        <div className="glass" data-testid="drop-zone" onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' }} onDrop={onDrop}
          style={{ marginTop: 30, width: '100%', padding: '18px 18px 12px', borderRadius: 24, boxShadow: '0 1px 2px rgba(0,0,0,.03),0 18px 48px rgba(23,22,43,.07)' }}>
          <label htmlFor="estimPrompt" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>Vad ska vi räkna på?</label>
          <textarea id="estimPrompt" data-testid="home-prompt" rows={3} value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
            placeholder={`Till exempel: Räkna el-entreprenaden i ${SAMPLE}. Vi lämnar som UE till totalentreprenören, 4 montörer från mars.`}
            style={{ display: 'block', width: '100%', border: 0, outline: 0, resize: 'none', font: 'inherit', fontSize: 16, fontWeight: 300, color: 'var(--ink)', background: 'transparent', lineHeight: 1.55, padding: '2px 4px' }} />
          {chipNames.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, margin: '10px 4px 0' }}>
              {chipNames.map((n) => (
                <span key={n} className="num" style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 30, padding: '0 12px', borderRadius: 999, background: '#F3F2EF', fontSize: 12.5, color: 'var(--ink)' }}>
                  <FileText size={13} strokeWidth={1.7} />{n}{drop && !drop.zip && !drop.folder && drop.files.length > 3 && n === chipNames[chipNames.length - 1] ? ` +${drop.files.length - 3}` : ''}
                </span>
              ))}
            </div>
          )}
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginTop: 12, flexWrap: 'wrap' }}>
            <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <label className="btn" style={{ height: 36, fontSize: 13, cursor: 'pointer' }}>
                <input ref={input} data-testid="drop-input" type="file" multiple {...{ webkitdirectory: '', directory: '' }}
                  onChange={(e) => { const fl = e.currentTarget.files; take(() => filesFromInput(fl)).finally(() => { if (input.current) input.current.value = '' }) }}
                  style={{ position: 'absolute', width: 1, height: 1, opacity: 0, pointerEvents: 'none' }} />
                {busy ? <span className="spin" aria-hidden style={{ width: 14, height: 14, borderRadius: '50%', boxShadow: 'inset 0 0 0 1.6px rgba(23,22,43,.12)', borderTop: '1.6px solid var(--ink)' }} /> : <Paperclip size={15} strokeWidth={1.6} />}Bifoga underlag
              </label>
              <button className="btn" onClick={() => toast('I verktyget klistrar du in länken till upphandlingen. estim hämtar hela förfrågningsunderlaget och läser in kompletteringar som kommer under anbudstiden.')} style={{ height: 36, fontSize: 13 }}>
                <Link2 size={15} strokeWidth={1.6} />Länk till upphandling
              </button>
            </span>
            <button className="b" data-testid="home-send" onClick={send} aria-label="Starta kalkylen" style={{ width: 40, height: 40, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#1F1C3B', color: '#fff', flex: 'none' }}>
              <ArrowUp size={17} strokeWidth={2} />
            </button>
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, justifyContent: 'center', marginTop: 16 }}>
          {CHIPS.map((c) => (
            <button key={c} className="b hovp" onClick={() => setText((t) => (t.trim() ? t.trim() + ' ' : '') + c + '.')} style={{ height: 34, padding: '0 14px', borderRadius: 999, boxShadow: 'inset 0 0 0 1px #EBEAE6', fontSize: 13, color: 'var(--ink-2)' }}>{c}</button>
          ))}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8, marginTop: 22, fontSize: 12.5, color: 'var(--ink-2)' }}>
          <ShieldCheck size={14} strokeWidth={1.8} color="#4D7560" />Underlaget stannar inom EU och används inte för att träna modeller åt andra
        </div>

        {(recent.length > 0 || queued.length > 0) && (
          <div style={{ width: '100%', marginTop: 40, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16 }}>
            <div style={{ minWidth: 0 }}>
              {recent.length > 0 && <div style={{ fontSize: 13, color: 'var(--ink-2)', marginBottom: 4 }}>Fortsätt där du var</div>}
              {recent.map((id) => {
                const b = bundles[id]
                return (
                  <button key={id} className="b" onClick={() => nav(`/p/${id}/oversikt`)}
                    style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 14, color: 'var(--ink)', minHeight: 28, maxWidth: '100%' }}>
                    {b ? <span className="ell">{b.meta.name} <span style={{ color: 'var(--ink-2)' }}>· {b.meta.status}</span></span> : <span style={{ display: 'block', width: 220, height: 12, borderRadius: 6, background: 'var(--chip)' }} />}
                    <ArrowRight size={14} strokeWidth={1.6} style={{ flex: 'none', color: 'var(--ink-2)' }} />
                  </button>
                )
              })}
            </div>
            <button className="b" onClick={() => nav('/projekt')} style={{ fontSize: 13.5, color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3, minHeight: 32, flex: 'none' }}>Aktiva projekt</button>
          </div>
        )}
      </div>
    </div>
  )
}
