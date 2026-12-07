// Owner: U2. Översikt in the reference design's order (Main.dc.html tabOv 341–512): underlaget, timmar + bemanning, innan anbud + grundmängder, moment, ingår.
import { CrewCard, HoursCard } from './parts/ov-hours'
import { ReadCard } from './parts/ov-read'
import { BeforeCard, GrundCard, ScopeCard } from './parts/ov-before'
import { MomentsCard } from './parts/ov-moments'

const GRID = { display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(380px,1fr))', gap: 16, alignItems: 'stretch' } as const

export default function Oversikt() {
  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1200 }}>
        <ReadCard />
        <div style={GRID}>
          <HoursCard />
          <CrewCard />
        </div>
        <div style={GRID}>
          <BeforeCard />
          <GrundCard />
        </div>
        <MomentsCard />
        <ScopeCard />
      </div>
    </main>
  )
}
