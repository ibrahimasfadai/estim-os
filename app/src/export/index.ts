/**
 * Export entry point. Light: the exporter (and its library) loads with a dynamic import on click.
 */
import type { ProjectBundle } from '../types/bundle'
import type { CalcResult } from '../types/calc'
import { anbudModel } from './model'
import { download, toast } from './download'

export async function runExport(b: ProjectBundle, calc: CalcResult): Promise<void> {
  const m = anbudModel(b, calc)
  try {
    const { buildCalcXlsx } = await import('./xlsx-calc')
    download(await buildCalcXlsx(m), m.files.xlsxCalc)
  } catch (e) {
    console.warn('export failed', e)
    toast('Filen kunde inte skapas. Försök igen.')
  }
}
