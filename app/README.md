# React + TypeScript + Vite

## Pipeline results from the backend

The app's own origin serves the API, `api/serve.py` at the repository root. The app lists and opens its projects, to a
person logged in with an account in Google's console. The built app holds the app and no project, since `serve.py` gives
its files to anyone; `e2e/sign-in.spec.ts` checks it. In a deploy `serve.py` serves the built app (`--app dist`); in
development vite sends `/api` and `/b` to the address in `ESTIM_API`, as `./dev` does:

```
ESTIM_API=http://127.0.0.1:8787 bun run dev
```

A 401 from the backend takes the person to `/logga-in` and back to the page after, if it is a page of this site. There
"Välj lösenord" asks Google to mail the email typed above it the link to its page that sets a password. A page shows
only the still estim mark until the server says who is logged in. The sidebar shows the email of who is logged in, with
Logga ut. Logga ut goes to `/logga-in` only when the server has ended the session, and the log-in screen clears what the
browser holds of projects. A page the browser kept for Back is loaded anew. See Accounts in `api/README.md`.

A quantity the estimator changes goes to `POST /api/projects/<id>/runs/<run>/review/correct`. The server stores it,
calculates every figure anew and answers with them (`api/review.py`), and `src/lib/calc.ts` adds them up for the screens.
The browser keeps the layout (`estim:live`) and which results it has opened (`estim.summary.*`), and nothing of a tender.

Nytt projekt sends a tender's files in parts, each checked against its hash (`src/app/privateUpload.ts`), and opens the
project on its wait screen, `src/screens/ManagedReading.tsx`. `src/app/progress.ts` says what the cards show. A project
being read or stopped is listed by the API, so it is found again after the tab is closed. If contact is lost, the screen
asks again by itself. A lost answer to a stop or a retry leads to a status check, and the action is not repeated. The
tab's title says that a reading runs, with the project's name, and how it ended until its project is open in the tab the
estimator looks at (`src/app/ends.ts`, `e2e/reading.spec.ts`). A result reads the file check it was built with,
`b/<id>/files.json`, and Översikt and Underlag say which files were not read and why.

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
