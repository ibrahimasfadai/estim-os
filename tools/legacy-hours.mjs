// Use the same settings, formulas, symbol counts and overrides as the estimate screen.
import { readFileSync } from 'node:fs'
import { computeCalc } from '../app/src/lib/calc.ts'

const inputs = JSON.parse(readFileSync(0, 'utf8'))
const totals = inputs.map(([bundle, state, symbols]) => {
  const { total } = computeCalc(bundle, state, symbols)
  if (!Number.isFinite(total)) throw Error('Invalid total')
  return total
})
process.stdout.write(JSON.stringify(totals))
