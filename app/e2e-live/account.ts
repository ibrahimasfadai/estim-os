// The owner's command on the backend this run started (api/serve.py on the scratch dir of playwright.config.ts).
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { API } from './env'

const repo = fileURLToPath(new URL('../..', import.meta.url))
const serve = (...args: string[]) =>
  execFileSync(join(repo, '.venv/bin/python'), ['-I', join(repo, 'api/serve.py'), ...args], { encoding: 'utf8' }).trim()

/** The link `user add` prints for a new invented account, which sets its password once. */
export const addAccount = (email: string, name: string): string =>
  serve('user', 'add', email, name, '--state', join(process.env.ESTIM_LIVE_STATE!, 'state'), '--url', API).split('\n').pop()!

/** Every route of the server's own table, and whether a browser without a session reaches it. */
export const routes = () => serve('routes').split('\n').map((line) => {
  const [method, pattern, reach] = line.split(' ')
  return { method, pattern, open: reach === 'open' }
})

/** The session file the specs start from: the account login.setup.ts logged in. */
export const SESSION = fileURLToPath(new URL('./out/state.json', import.meta.url))
