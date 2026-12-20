# React + TypeScript + Vite

## Pipeline results from the backend

Set `VITE_ESTIM_API=/` to have the app's own origin serve `api/serve.py` at the repository root. The app then lists and
opens only the backend's projects, to a person logged in with an account in Google's console, in place of the three
compiled-in ones. A build for the backend holds the app and nothing else, since `serve.py` gives its files to anyone:
not those projects and not their pages in `public/b`, which `e2e-live/session.spec.ts` checks. In a deploy `serve.py`
serves the built app (`--app dist`); in development vite sends `/api` and `/b` to the address in `ESTIM_API`, as `./dev`
does:

```
VITE_ESTIM_API=/ ESTIM_API=http://127.0.0.1:8787 bun run dev
```

A 401 from the backend takes the person to `/logga-in` and back to the page after, if it is a page of this site. There
"Första gången, eller glömt lösenordet?" asks Google to mail the link to its page that sets a password. A page shows
nothing until the server says who is logged in. The sidebar shows the email of who is logged in, with Logga ut, and a
sign-off on Leveranskrav and a comment on a post in Moment show the email of who made it. Logga ut goes to `/logga-in`
only when the server has ended the session, and the log-in screen clears what the browser holds of projects. A page the
browser kept for Back is loaded anew. See Accounts in `api/README.md`.

Each change to overrides, settings, reviewed, pageReviewed, accepted, anbud, checklist, missing, signoff or notes goes
to `POST /api/projects/<id>/changes`, which stores it as made by the person logged in. A change the server has not stored
waits in localStorage (`estim:sync`) with the email of who made it, and only that person's session sends it again, with
the same id, so one browser can be used by two people in turn. `bun run e2e:live` checks this against a backend it
starts on the invented runs in `e2e-live/runs`.

Nytt projekt sends a dropped tender folder to `POST /api/projects/<slug>` and opens the project on its wait screen,
which reads `GET /api/projects/<slug>/runs/<run_id>` each second until the result opens. A project being read or
stopped is listed by the API, so it is found again after the tab is closed. While the files go, the wait screen says
the percent of them sent. The tab's title says how an upload or a reading stands, with the project's name, and how a
reading ended until its project is open in the tab the estimator looks at; the browser notifies of that end too, if the
estimator allowed it when the upload began (`src/app/ends.ts`, `e2e-live/ends.spec.ts`). `src/app/reading.ts` turns the
run's events and file check into the Swedish the screen says. A result reads the file check it was built with,
`b/<id>/files.json`, and Översikt and Underlag say which files were not read, why and what to do, in the words of the
wait screen; Underlag also names each file whose drawing pages were read from the picture, with what to ask the client
for, and each file read from the picture with no text found on any page. Without `VITE_ESTIM_API` nothing is uploaded.

During an ordinary upload, Preliminär kravlista can appear while other documents are still being read. The
estimator can open the highlighted passage behind a work or material requirement. The highlight locates the
quote. The estimator still needs to judge what it means. The page count tracks text the reader has processed.
The integrated reader can also show Preliminära mängder with suggested counts and their basis. An unknown
count reads “Okänt antal”. These lists are read-only and disappear when the reading stops.

If contact is lost, the wait screen labels the last known step, hides the clock and preliminary sources, and
checks again automatically. A lost cancel or retry response triggers status checks without repeating the action.
The ordinary upload rehearsal in `e2e-live/reading.spec.ts` uses invented documents and local model and login
stand-ins. The reader publishes the preview, calculates hours and leaves the bid price for the estimator.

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
