/**
 * Export entry point. Light: each exporter (and its library) loads with a dynamic import on click.
 */
import type { ProjectBundle } from '../types/bundle'
import type { CalcResult } from '../types/calc'
import type { ProjState } from '../state/store'
import { anbudModel, type ExportKind } from './model'
import { download, toast } from './download'

export { EXPORT_LABEL, type ExportKind } from './model'

export async function runExport(kind: ExportKind, b: ProjectBundle, calc: CalcResult, st: ProjState): Promise<void> {
  const m = anbudModel(b, calc, st)
  try {
    switch (kind) {
      case 'xlsx-form': {
        const { buildFormXlsx } = await import('./xlsx-form')
        download(await buildFormXlsx(m, b), m.files.xlsxForm)
        break
      }
      case 'xlsx-calc': {
        const { buildCalcXlsx } = await import('./xlsx-calc')
        download(await buildCalcXlsx(m), m.files.xlsxCalc)
        break
      }
    }
  } catch (e) {
    console.warn('export failed', kind, e)
    toast('Filen kunde inte skapas. Försök igen.')
  }
}
