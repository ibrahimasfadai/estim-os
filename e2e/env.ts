// Shared settings for playwright.config.ts and the storyboard spec.
import { join } from 'node:path'
import { homedir } from 'node:os'
import { fileURLToPath } from 'node:url'

export const BASE_URL = process.env.E2E_URL ?? 'http://localhost:4173'
export const VIEWPORT = { width: 1440, height: 900 }
export const DPR = 2
export const OUT = process.env.E2E_OUT ?? join(fileURLToPath(new URL('.', import.meta.url)), 'out')
export const DROP = process.env.ESTIM_DROP ?? join(homedir(), 'Desktop', 'estim-demo')
export const KOLVEN_FOLDER = join(DROP, 'Bilhallen Kv. Kolven')
