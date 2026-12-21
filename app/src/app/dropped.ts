// A tender dropped on Start, held for the upload screen it opens. That screen reads it while it renders and takes it
// once it is shown, so a render React throws away loses nothing, and leaving the screen lets the tender go.
import type { Drop } from './upload'

let held: Drop | null = null

export function handOver(drop: Drop) {
  held = drop
}

export const dropped = () => held

export function takeDropped(): Drop | null {
  const drop = held
  held = null
  return drop
}
