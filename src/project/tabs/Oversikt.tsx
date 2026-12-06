// Owner: U2. Översikt (Main.dc.html tabOv 341–562; design-spec §4).
import { CrewCard, HoursCard } from './parts/ov-hours'
import { ReadCard } from './parts/ov-read'
import { BeforeCard, ChecklistCard } from './parts/ov-before'
import { MomentsCard } from './parts/ov-moments'

export default function Oversikt() {
  const toGaps = (k: 'saknas' | 'motstrid') => document.getElementById(`ov-flags-${k}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  return (
    <main style={{ padding: '22px 28px 64px', minWidth: 0 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1200 }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(380px,1fr))', gap: 16, alignItems: 'stretch' }}>
          <HoursCard />
          <CrewCard />
        </div>
        <ReadCard onGaps={toGaps} />
        <BeforeCard />
        <ChecklistCard />
        <MomentsCard />
      </div>
    </main>
  )
}
