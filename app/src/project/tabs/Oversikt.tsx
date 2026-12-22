// Owner: U2. Översikt in the design's order (map §8): what estim has read, Timmar beside Bemanning och tidplan,
// Inte i underlaget beside Mängdberäkning, Moment, and Ingår och ingår inte.
import { CrewCard, HoursCard } from './parts/ov-hours'
import { ReadCard } from './parts/ov-read'
import { BeforeCard, GrundCard, ScopeCard } from './parts/ov-before'
import { MomentsCard } from './parts/ov-moments'
import { useProject } from '../context'
import { hasCalc } from '../../lib/truth'

/** Two columns when wide, stacked when narrow; never wider than the page. */
const GRID = { display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(380px,100%),1fr))', gap: 16, alignItems: 'stretch' } as const

export default function Oversikt() {
  const { b } = useProject()
  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1200 }}>
        <ReadCard />
        <div style={GRID}>
          <HoursCard />
          <CrewCard />
        </div>
        {hasCalc(b) && <div style={GRID}>
          <BeforeCard />
          <GrundCard />
        </div>}
        {b.posts.length > 0 && <MomentsCard />}
        <ScopeCard />
      </div>
    </main>
  )
}
