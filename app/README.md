# React + TypeScript + Vite

## Pipeline results from the backend

Set `VITE_ESTIM_API=/` to have the app's own origin serve `api/serve.py` at the repository root. The app then lists
and opens only the backend's projects, to a person logged in to a named account, in place of the three compiled-in
ones, which a build for the backend leaves out. In a deploy `serve.py` serves the built app (`--app dist`); in
development vite sends `/api` and `/b` to the address in `ESTIM_API`, as `./dev` does:

```
VITE_ESTIM_API=/ ESTIM_API=http://127.0.0.1:8787 bun run dev
```

A 401 from the backend takes the person to `/logga-in` and back to the page after. The owner's link opens
`/losenord`, where the person chooses a password. The sidebar shows who is logged in, with Logga ut, and a sign-off
on Leveranskrav shows the name of who made it. See Accounts in `api/README.md`.

Each change to overrides, settings, reviewed, pageReviewed, accepted, anbud, checklist or missing goes to
`POST /api/projects/<id>/changes`, which stores it as made by the person logged in. A change the server has not stored
waits in localStorage (`estim:sync`) and is sent again with the same id, also after a new log-in. `bun run e2e:live` checks this against a backend it starts on the invented runs in
`e2e-live/runs`.

Nytt projekt sends a dropped tender folder to `POST /api/projects/<slug>` and opens the project on its wait screen,
which reads `GET /api/projects/<slug>/runs/<run_id>` each second until the result opens. A project being read or
stopped is listed by the API, so it is found again after the tab is closed. `src/app/reading.ts` turns the run's
events and file check into the Swedish the screen says. A result reads the file check it was built with,
`b/<id>/files.json`, and Översikt and Underlag say which files were not read, why and what to do, in the words of the
wait screen. Without `VITE_ESTIM_API` nothing is uploaded.

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend enabling type-aware lint rules by installing `tsrs` and editing `.oxlintrc.json`:

```json
{
  "$schema": "./node_modules/oxlint/configuration_schema.json",
  "plugins": ["react", "typescript", "oxc"],
  "options": {
    "typeAware": true
  },
  "rules": {
    "react/rules-of-hooks": "error",
    "react/only-export-components": ["warn", { "allowConstantExport": true }]
  }
}
```

See the [Oxlint rules documentation](https://oxc.rs/docs/guide/usage/linter/rules) for the full list of rules and categories.

What the app may claim on a pipeline result (which screens exist, every label, every headline number) is decided in
`src/lib/truth.ts`. Screens ask it. Add a new rule there with a test beside it, not in a screen.

The deployed sales demo lives in another repository, `Estim-se/estim-demo`. Nothing here deploys to it or changes it.
