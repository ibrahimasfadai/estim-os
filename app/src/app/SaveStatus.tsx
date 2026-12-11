// With the backend: whether the estimator's changes are stored, and once, the name they are stored under.
import { useState } from 'react'
import { StatusGlyph } from '../ui/StatusGlyph'
import { runOf } from '../projects'
import { discardReplaced, useSync } from '../state/sync'

const changes = (n: number) => `${n} ${n === 1 ? 'ändring' : 'ändringar'}`

export function SaveStatus() {
  const outbox = useSync((s) => s.outbox)
  const failing = useSync((s) => s.failing)
  const who = useSync((s) => s.who)
  const saved = useSync((s) => s.saved)
  const [name, setName] = useState('')
  const replaced = outbox.filter((x) => x.replaced)
  const waiting = outbox.length - replaced.length
  const onOldRun = replaced.some((x) => x.change.run_id === runOf(x.slug))

  const line = { display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--ink-2)', whiteSpace: 'nowrap' } as const
  const link = { color: 'var(--ink)', textDecoration: 'underline', textUnderlineOffset: 3, fontSize: 13 } as const
  return (
    <>
      {who == null && (
        <form onSubmit={(e) => { e.preventDefault(); useSync.setState({ who: name.trim() }) }} style={line} title="Sparas med varje ändring du gör. Kan lämnas tomt.">
          <label htmlFor="who">Ditt namn</label>
          <input id="who" className="in" value={name} onChange={(e) => setName(e.target.value)} style={{ height: 32, width: 140, fontSize: 13.5 }} />
          <button className="btn" type="submit" style={{ height: 32, padding: '0 12px', fontSize: 13 }}>OK</button>
        </form>
      )}
      <span role="status" data-testid="save-status" style={line}>
        {replaced.length > 0 ? (
          <>
            <StatusGlyph kind="x" />
            {onOldRun ? `Resultatet har ersatts av en ny körning. ${changes(replaced.length)} sparades inte.` : `${changes(replaced.length)} på ett tidigare resultat sparades inte.`}
            {onOldRun
              ? <button className="b" onClick={() => location.reload()} style={link}>Ladda om</button>
              : <button className="b" onClick={discardReplaced} style={link}>Släng</button>}
          </>
        ) : waiting === 0 ? (
          saved && <><StatusGlyph kind="check" />Sparat</>
        ) : failing ? (
          <><StatusGlyph kind="x" />Inte sparat, försöker igen ({waiting})</>
        ) : (
          <><StatusGlyph kind="ring" />Sparar …</>
        )}
      </span>
    </>
  )
}
