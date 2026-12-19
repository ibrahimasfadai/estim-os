/** Every item opens its source in the Källpanel. Only the two client-facing lists offer a copy button. */
import { useEffect, useState } from 'react'
import { Check, Copy } from 'lucide-react'
import type { Ref } from '../../../types/bundle'
import type { AnbudItem, AnbudList } from '../../../lib/truth'
import { chipNames, distinct, refKey, refLabel } from '../../../lib/refs'
import { StatusGlyph } from '../../../ui/StatusGlyph'
import { useProject } from '../../context'
import { CardHead, RefLink, SEL_BG, rowKeys } from './an-ui'

/** The list as text for an email or the offer: numbered, each item with its sources by document name and page. */
export function listText(title: string, items: AnbudItem[], docName: (d: string) => string): string {
  const where = (refs: Ref[]) => [...new Set(refs.map((r) => `${docName(r.d)} s. ${r.p}`))].join(', ')
  return [title, ...items.map((it, i) => [`${i + 1}. ${it.title}`, it.desc, it.refs.length ? `Källa: ${where(it.refs)}` : ''].filter(Boolean).join('\n'))].join('\n\n')
}

function CopyButton({ text, testId }: { text: string; testId: string }) {
  const [done, setDone] = useState<'ok' | 'fail' | null>(null)
  useEffect(() => { if (!done) return; const t = setTimeout(() => setDone(null), 2000); return () => clearTimeout(t) }, [done])
  const copy = () => Promise.resolve().then(() => navigator.clipboard.writeText(text)).then(() => setDone('ok'), () => setDone('fail'))
  return (
    <button type="button" className="btn" data-testid={testId} onClick={copy} style={{ height: 34, padding: '0 14px', fontSize: 13.5 }}>
      {done === 'ok' ? <Check size={15} strokeWidth={1.6} /> : <Copy size={15} strokeWidth={1.6} />}
      {done === 'ok' ? 'Kopierat' : done === 'fail' ? 'Kunde inte kopiera' : 'Kopiera'}
    </button>
  )
}

function Row({ it, n }: { it: AnbudItem; n: number }) {
  const { sel, select, doc } = useProject()
  const open = (ref?: Ref) => select(it.sel, ref)
  const short = (d: string) => doc(d)?.short ?? d
  const names = chipNames(it.refs, (r) => refLabel(r, short))
  return (
    <div data-testid={`anbud-${it.sel}`} {...rowKeys(() => open())} className="hov"
      style={{ padding: '14px 20px 15px', borderTop: '1px solid var(--row)', cursor: 'pointer', ...(sel === it.sel ? SEL_BG : null) }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', fontSize: 13 }}>
        <span className="num" style={{ color: 'var(--ink-2)', minWidth: 14 }}>{n}</span>
        {distinct(it.refs).map((r) => <RefLink key={refKey(r)} r={r} label={names.get(refKey(r))} stop onClick={() => open(r)} />)}
        <span style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>
          <StatusGlyph kind={it.glyph} />{it.label}
        </span>
      </div>
      <div style={{ marginTop: 5, fontSize: 14.5, lineHeight: 1.55, color: 'var(--ink)' }}>{it.title}</div>
      {it.desc && <div style={{ marginTop: 3, fontSize: 13.5, lineHeight: 1.5, color: 'var(--ink-2)' }}>{it.desc}</div>}
    </div>
  )
}

export function AnList({ id, title, sub, empty, items }: { id: AnbudList | 'internal'; title: string; sub: string; empty?: string; items: AnbudItem[] }) {
  const { doc } = useProject()
  if (!items.length && !empty) return null
  return (
    <section className="card" data-testid={`anbud-${id}`} aria-label={title} style={{ overflow: 'hidden' }}>
      <CardHead title={title} count={items.length}
        right={id !== 'internal' && items.length > 0 && <CopyButton testId={`anbud-copy-${id}`} text={listText(title, items, (d) => doc(d)?.name ?? d)} />} />
      <div style={{ padding: '0 20px 12px', marginTop: -4, fontSize: 13.5, color: 'var(--ink-2)' }}>{items.length ? sub : empty}</div>
      {items.map((it, i) => <Row key={it.sel} it={it} n={i + 1} />)}
    </section>
  )
}
