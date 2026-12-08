// Owner: U1. New project: the dropped files with type and pages, then "Läs underlaget".
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { FileText, Files, LayoutPanelLeft, Sheet } from 'lucide-react'
import { extKind, iconFor, filesWord, fmtSize, folderGroups, matchedRows, pagesWord, totals, useUpload, type UpRow } from '../app/upload'
import { fmtNum } from '../lib/format'
import DropZone from './DropZone'

const SHOW = 6

export function RowIcon({ icon, size = 17 }: { icon: UpRow['icon']; size?: number }) {
  const I = icon === 'grp' ? Files : icon === 'drw' ? LayoutPanelLeft : icon === 'lst' ? Sheet : FileText
  return <I size={size} strokeWidth={1.6} color="var(--ink-2)" style={{ flex: 'none' }} />
}

export default function Upload() {
  const nav = useNavigate()
  const pending = useUpload((s) => s.pending)
  const [more, setMore] = useState(false)

  const rows: UpRow[] = !pending ? [] : pending.match
    ? matchedRows(pending.match, pending.files)
    : pending.files.map((f) => { const k = extKind(f.name); return { key: f.path, name: f.name, typ: `${k.kind} · ${fmtSize(f.size)}`, icon: iconFor(f.name), pages: 0, files: 1 } })
  const t = pending ? totals(pending.match, pending.files) : null
  const groups = pending?.match && rows.some((r) => r.icon === 'grp') ? folderGroups(pending.match, pending.files) : []
  const shown = more ? rows : rows.slice(0, SHOW)

  const countLine = t ? [filesWord(t.files), t.pages ? pagesWord(t.pages) : '', t.lists ? `${t.lists} ${t.lists === 1 ? 'Excel' : 'Excel-filer'}` : ''].filter(Boolean).join(' · ') : ''

  return (
    <div style={{ padding: '12vh 24px 80px', width: '100%', display: 'flex', justifyContent: 'center' }}>
      <div style={{ width: '100%', maxWidth: 560, display: 'flex', flexDirection: 'column', gap: 16 }}>
        <DropZone onAccepted={() => setMore(false)} />
        {pending && rows.length > 0 && (
          <section className="glass" style={{ padding: '22px 26px 24px', animation: 'fadeIn .25s ease both' }}>
            {pending.folder && <div className="ell" style={{ fontSize: 15, fontWeight: 500, color: 'var(--ink)' }}>{pending.folder}</div>}
            <div className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', marginTop: pending.folder ? 3 : 0 }}>
              {pending.zip ? `${pending.zip} · ` : ''}{countLine}
            </div>
            {groups.length > 1 && (
              <div className="num" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 10 }}>
                {groups.map((g) => (
                  <span key={g.label} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, height: 26, padding: '0 11px', borderRadius: 999, background: 'var(--chip)', fontSize: 13, color: 'var(--ink)' }}>
                    {g.label}<span style={{ color: 'var(--ink-2)' }}>{fmtNum(g.n)}</span>
                  </span>
                ))}
              </div>
            )}
            <div style={{ marginTop: 8 }}>
              {shown.map((r) => (
                <div key={r.key} style={{ display: 'flex', alignItems: 'center', gap: 12, minHeight: 44, borderBottom: '1px solid var(--row)' }}>
                  <RowIcon icon={r.icon} />
                  <span className="ell" style={{ flex: 1, minWidth: 0, fontSize: 14, color: 'var(--ink)', fontWeight: r.icon === 'grp' ? 500 : 400 }}>{r.name}</span>
                  <span className="num" style={{ fontSize: 13.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}>{r.typ}</span>
                </div>
              ))}
              {rows.length > SHOW && (
                <button className="b" onClick={() => setMore(!more)} style={{ fontSize: 13.5, color: 'var(--ink-2)', minHeight: 40 }}>
                  {more ? 'Visa färre' : `${filesWord(rows.slice(SHOW).reduce((a, r) => a + r.files, 0))} till`}
                </button>
              )}
            </div>
            <button className="btnp" data-testid="read-start" onClick={() => nav('/nytt/las')} style={{ marginTop: 22 }}>Läs underlaget</button>
          </section>
        )}
      </div>
    </div>
  )
}
