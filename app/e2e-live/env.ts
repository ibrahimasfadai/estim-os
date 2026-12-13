import { fileURLToPath } from 'node:url'

/** Where the run builds the app with VITE_ESTIM_API=/, which api/serve.py gives to anyone. */
export const DIST = fileURLToPath(new URL('./out/dist/', import.meta.url))
/** ESTIM_E2E_PORT moves the run off 8797 and 8796 while another checkout's run holds them. */
export const API_PORT = Number(process.env.ESTIM_E2E_PORT || 8797)
export const GATEWAY_PORT = API_PORT - 1
/** api/serve.py serves the built app and the API from one origin, as in a deploy. */
export const API = `http://127.0.0.1:${API_PORT}`
export const APP = API
/** The stand-in AI gateway (tests/standin.py) the readings of an upload ask. */
export const GATEWAY = `http://127.0.0.1:${GATEWAY_PORT}`
/** The invented account every spec but session.spec.ts is logged in as (login.setup.ts). */
export const EMAIL = 'testa@example.com'
export const NAME = 'Testa Testsson'
