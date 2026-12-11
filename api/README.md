# api

Serves stored runs to the app and keeps the estimator's changes. It knows the run folder (see `pipeline/README.md`)
and imports no pipeline code.

```
.venv/bin/python -I api/serve.py [--runs $ESTIM_DATA/runs] [--state $ESTIM_DATA/state] [--port 8787]
.venv/bin/python -I api/serve.py pin <slug> <run_id>
```

`serve.py` gives the app one pinned run per project and keeps the estimator's changes. The first time it sees a
project, it pins the latest finished run, the one with `bundle.json` and `report.json`. `pin` shows another finished
run from then on. The server sends the stored files as they are and computes nothing; the label index is the one
answer it picks out of a stored file.

| Request | Answer |
| --- | --- |
| `GET /api/projects` | one entry per project with a finished run: `id`, `name`, `run_id`, `addedAt`, `posts`, `hours`, `changes` |
| `GET /api/projects/<slug>` | the pinned run's `bundle.json`, byte for byte, with the header `X-Run-Id` |
| `GET /b/<slug>/<path>` | a file from the pinned run's `b/`. A path that leaves `b/` gets 403. |
| `GET /api/projects/<slug>/labels` | `{doc: {page: {label: [[x, y], ...]}}}`, the label index the pinned run's `intake.json` holds for each drawing page, `{}` for a page whose text is drawn as curves |
| `GET /api/projects/<slug>/state` | `{run_id, state}`. `state` is the app's `ProjState` folded from the pinned run's changes, plus `notes`. |
| `POST /api/projects/<slug>/changes` | `{id, run_id, kind, key, value, who?}`. 201 when stored, 200 when `id` is already stored, 400 for a bad body, 409 with the pinned `run_id` when `run_id` is another run |
| `GET /api/changes[?slug=]` | every change as JSON lines, oldest first |

`kind` is `override`, `settings`, `reviewed`, `pageReviewed`, `accepted`, `anbud`, `checklist`, `note`, `missing` or
`signoff`.
`id` is a uuid that the client makes, so a retry stores nothing twice. `value: null` clears `key`. An `override` value
`{q?, t?}` merges like `setOverride` in `app/src/state/store.ts`. A field set to `null` is removed, and an
override with no field left is cleared. An `override` or a `note` on a post nr keeps a copy of that post (`nr`,
`name`, `sec`, `lvl`, `q`, `unit`, `t`), so the log reads without the bundle. A `missing` change is the estimator
saying the result misses something: `key` is a new id, `value` is `{text, d?, p?}`, the text and the document and
page it was reported from. A `signoff` change is the estimator's answer on one row of the requirement list: `key` is
the row's `id` in the run's `krav`, and `value` is `{ok: true}` when the lines that take the row cover it, or
`{ok: false, text}` when they do not, with what is missing. A key that is no row of the run gets 400.

Changes live in `$ESTIM_DATA/state/estim.db`, which is SQLite and not in git. The table `changes` has one row per
change with the server time `at`, and no row is updated or deleted. The table `pins` holds the pinned run of each
project.

The server has two limits:

- It binds 127.0.0.1 and answers only requests addressed to `localhost` or `127.0.0.1`. CORS allows the origins
  `http://localhost:*` and `http://127.0.0.1:*`, and a POST from any other origin gets 403. `--host` serves firm data
  without login to anyone who reaches the port, and the server prints a warning.
- Changes belong to the run they were made on. After `pin`, the new run starts with no changes, and the old changes
  stay in the log with their own `run_id`.
