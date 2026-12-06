// Owner: U4. Frågor (reference design tabFr 984–1011): questions to the client, sent state, Word export.
import { useState } from 'react'
import { FileText, Loader2 } from 'lucide-react'
import { useStore } from '../../state/store'
import { fmtDate, fmtH } from '../../lib/format'
import { questionsDeadlineText } from '../../export/model'
import { useProject } from '../context'
import { MAIN, PostChip, RefLink, SEL_BG, uniqRefs } from './parts/an-ui'
import { StatusGlyph } from '../../ui/StatusGlyph'

export default function Fragor() {
  const { id, b, st, calc, sel, select, doc } = useProject()
  const short = (d: string) => doc(d)?.short ?? d
  const patch = useStore((s) => s.patch)
  const [busy, setBusy] = useState(false)
  const qs = b.questions
  const sentN = qs.filter((q) => st.sent[q.id]).length
  const deadline = questionsDeadlineText(b.meta.questionsDeadline) || b.copy.frDeadline || ''

  const exportWord = async () => {
    setBusy(true)
    try {
      const { runExport } = await import('../../export')
      await runExport('docx-questions', b, calc, st)
    } finally { setBusy(false) }
  }
  const toggle = (qid: string) => patch(id, (s) => { if (s.sent[qid]) delete s.sent[qid]; else s.sent[qid] = new Date().toISOString() })

  return (
    <div style={MAIN}>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 14 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, flexWrap: 'wrap' }}>
            <span className="num" style={{ fontSize: 21, fontWeight: 500 }}>{qs.length} {qs.length === 1 ? 'fråga' : 'frågor'}</span>
            <span className="num" style={{ fontSize: 14, color: 'var(--ink-2)' }}>{sentN} av {qs.length} skickade</span>
          </div>
          {deadline && <div className="num" data-testid="fr-deadline" style={{ fontSize: 14.5, color: 'var(--ink)', marginTop: 2, whiteSpace: 'normal' }}>{deadline}</div>}
        </div>
        {qs.length > 0 && (
          <button type="button" className="btn" data-testid="export-docx-questions" onClick={exportWord} disabled={busy}>
            {busy ? <Loader2 size={16} strokeWidth={1.6} className="spin" /> : <FileText size={16} strokeWidth={1.6} />}
            Frågor till beställaren (Word)
          </button>
        )}
      </div>

      {qs.length === 0 && <div className="card" style={{ padding: '28px 22px', fontSize: 14, color: 'var(--ink-2)' }}>Inga frågor till beställaren.</div>}

      {qs.length > 0 && (
        <section className="card" style={{ overflow: 'hidden' }}>
          {qs.map((q, i) => {
            const sent = st.sent[q.id]
            const on = sel === 'q:' + q.id
            const ph = q.posts.reduce((t, nr) => t + (calc.posts[nr]?.h ?? 0), 0)
            const action = q.impact ? `Påverkan ${q.impact}` : q.posts.length ? `Påverkar ${fmtH(ph)} h` : 'Påverkar hela anbudet'
            return (
              <div key={q.id} data-testid={`q-${q.id}`} style={{ padding: '17px 22px', borderTop: i ? '1px solid var(--row)' : 0, ...(on ? SEL_BG : null) }}>
                <div style={{ display: 'flex', gap: '6px 14px', alignItems: 'flex-start' }}>
                  <span className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap', paddingTop: 2, minWidth: 54 }}>Fråga {q.n}</span>
                  <button type="button" className="b" onClick={() => select('q:' + q.id)} style={{ flex: '1 1 300px', minWidth: 0, fontSize: 15, fontWeight: 500, lineHeight: 1.45 }}>{q.text}</button>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10, flex: 'none' }}>
                    {sent && <span className="num" title={`Skickad ${fmtDate(sent.slice(0, 10))}`} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink)' }}><StatusGlyph kind="check" />Skickad</span>}
                    <button type="button" className="btn" data-testid={`q-sent-${q.id}`} onClick={() => toggle(q.id)} style={{ height: 34, fontSize: 13.5, padding: '0 14px' }}>
                      {sent ? 'Ångra skickad' : 'Markera som skickad'}
                    </button>
                  </span>
                </div>
                <div style={{ fontSize: 14, color: 'var(--ink-2)', margin: '6px 0 0 68px', lineHeight: 1.55 }}>{q.why}</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', margin: '10px 0 0 68px', fontSize: 13, color: 'var(--ink-2)' }}>
                  <span className="num" style={{ color: 'var(--ink)', marginRight: 6, fontSize: 13.5 }}>{action}</span>
                  {q.posts.map((nr) => <PostChip key={nr} nr={nr} />)}
                  {q.refs.length > 0 && <span style={{ width: 1, height: 14, background: 'rgba(0,0,0,.08)', margin: '0 4px' }} />}
                  {uniqRefs(q.refs, short).map((r, j) => <RefLink key={j} r={r} onClick={() => select('q:' + q.id, r)} />)}
                </div>
              </div>
            )
          })}
        </section>
      )}
    </div>
  )
}
