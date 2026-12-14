import { fileURLToPath } from 'node:url'

/** Where the run builds the app with VITE_ESTIM_API=/, which api/serve.py gives to anyone. */
export const DIST = fileURLToPath(new URL('./out/dist/', import.meta.url))
/** ESTIM_E2E_PORT moves the run off 8797, 8796 and 8795 while another checkout's run holds them. */
export const API_PORT = Number(process.env.ESTIM_E2E_PORT || 8797)
export const GATEWAY_PORT = API_PORT - 1
/** api/serve.py serves the built app and the API from one origin, as in a deploy. */
export const API = `http://127.0.0.1:${API_PORT}`
/** The stand-in AI gateway (tests/standin.py) the readings of an upload ask. */
export const GATEWAY = `http://127.0.0.1:${GATEWAY_PORT}`
/** The stand-in of Google's log-in service (tests/standin_identity.py) the backend asks, with its invented project and
 * API key, PROJECT and KEY there. */
export const IDENTITY_PORT = API_PORT - 2
export const IDENTITY = `http://127.0.0.1:${IDENTITY_PORT}`
export const IDENTITY_PROJECT = 'standin-project'
export const IDENTITY_KEY = 'standin-key'
/** The invented account every spec but session.spec.ts is logged in as (login.setup.ts). */
export const EMAIL = 'testa@example.com'
