// A tender dropped on Start, held for the upload screen it goes to. The screen takes it once, as if dropped there.
import type { Drop } from './upload'

let held: Drop | null = null

export function handOver(drop: Drop) {
  held = drop
}

export function takeDropped(): Drop | null {
  const drop = held
  held = null
  return drop
}
