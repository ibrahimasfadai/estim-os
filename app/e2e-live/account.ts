// The owner's side, on the backend this run started (api/serve.py on the scratch dir of playwright.config.ts): Google's
// console, played by the stand-in log-in service, and the server's own table of routes.
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { IDENTITY } from './env'

const repo = fileURLToPath(new URL('../..', import.meta.url))
const serve = (...args: string[]) =>
  execFileSync(join(repo, '.venv/bin/python'), ['-I', join(repo, 'api/serve.py'), ...args], { encoding: 'utf8' }).trim()

/** What the owner does in Google's console, and what Google has sent: POST /standin of tests/standin_identity.py. */
export async function google(body: object = {}): Promise<{ sent: { email: string; locale: string }[]; calls: string[] }> {
  const r = await fetch(`${IDENTITY}/standin`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) throw new Error(`the stand-in log-in service answered ${r.status}: ${await r.text()}`)
  return r.json()
}

/** A new invented account the owner adds in Google's console, and its password, made here and kept nowhere else. */
export async function addAccount(email: string): Promise<string> {
  const password = crypto.randomUUID()
  await google({ add: { email, password } })
  return password
}

/** Every route of the server's own table, and whether a browser without a session reaches it. */
export const routes = () => serve('routes').split('\n').map((line) => {
  const [method, pattern, reach] = line.split(' ')
  return { method, pattern, open: reach === 'open' }
})

/** The session file the specs start from: the account login.setup.ts logged in. */
export const SESSION = fileURLToPath(new URL('./out/state.json', import.meta.url))
