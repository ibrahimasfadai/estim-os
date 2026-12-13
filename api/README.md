# api

Serves stored runs to the app, keeps the estimator's changes, takes a new tender and starts its reading. It knows the
run folder (see `pipeline/README.md`) and imports no pipeline code.

```
.venv/bin/python -I api/serve.py [--runs $ESTIM_DATA/runs] [--projects $ESTIM_DATA/projects] [--state $ESTIM_DATA/state]
                                 [--port 8787]
.venv/bin/python -I api/serve.py pin <slug> <run_id>
```

`serve.py` gives the app one pinned run per project and keeps the estimator's changes. The first time it sees a
project, it pins the latest finished run, the one with `bundle.json` and `report.json`. `pin` shows another finished
run from then on. The server sends the stored files as they are and computes nothing; the label index of a result
built before `b/labels.json` is the one answer it picks out of a stored file.

| Request | Answer |
| --- | --- |
| `GET /api/projects` | one entry per project. First, newest first, each whose reading has not finished: `id`, `name`, `run_id` (its latest run), `addedAt` and `reading`, `{running, end}`, whether a process reads it now and the `run` event its last invocation ended with (`null` while none has). Then each with a finished run: `id`, `name`, `run_id`, `addedAt`, `posts`, `hours`, `changes`. `name` is the result's project name, else the name the upload gave, else the slug |
| `GET /api/projects/<slug>` | the pinned run's `bundle.json`, byte for byte, with the header `X-Run-Id` |
| `GET /b/<slug>/<path>` | a file from the pinned run's `b/`. A path that leaves `b/` gets 403. |
| `GET /api/projects/<slug>/labels` | `{doc: {page: {label: [[x, y], ...]}}}`, the label index the pinned run's result was built with: its `b/labels.json`, or for a result built before that file, the labels its `intake.json` holds for each drawing page. `{}` for a page whose text is drawn as curves |
| `GET /api/projects/<slug>/state` | `{run_id, state}`. `state` is the app's `ProjState` folded from the pinned run's changes, plus `notes`. |
| `POST /api/projects/<slug>/changes` | `{id, run_id, kind, key, value, who?}`. 201 when stored, 200 when `id` is already stored, 400 for a bad body, 409 with the pinned `run_id` when `run_id` is another run |
| `GET /api/changes[?slug=]` | every change as JSON lines, oldest first |
| `POST /api/projects/<slug>[?name=]` | a new project's tender as `multipart/form-data`, one part per file, its filename the file's path in the tender folder, and the name the project is shown by. 202 `{slug, run_id}` once the reading has started; see Upload for what is refused |
| `GET /api/projects/<slug>/runs/<run_id>` | `{run_id, running, files, events}`: whether a process reads the run now, the file check (`files.json`, `null` until intake wrote it) and the events (`events.jsonl`), oldest first, each without its `why` |
| `POST /api/projects/<slug>/runs/<run_id>/cancel` | 202 when the process that reads the run was asked to stop, 409 when none does |
| `POST /api/projects/<slug>/runs/<run_id>/retry` | 202 when the run continues where it stopped, 409 while a process reads it or when it is finished, 404 when the project has no tender |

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

## Upload

An upload makes a new project: its files go to `<projects>/<slug>/tender/` (`--projects`, default
`$ESTIM_DATA/projects`) as the pipeline expects a tender folder, a part's filename `ritningar/E-01.pdf` in the folder
`ritningar`, and `name` to `<projects>/<slug>/upload.json`. The files land in a folder `<projects>/.upload-*` first, which becomes `<projects>/<slug>` only when every
file is in, so a refused upload leaves nothing. It takes at most 4 GiB in all, about twice the largest tender here
(2.1 GiB on 12 Dec 2026), and a file of any size within that. It refuses:

| Status | When |
| --- | --- |
| 400 | a slug that is not 1 to 63 of `a-z`, `0-9` and `-`, starting with a letter or digit |
| 400 | a body that is not `multipart/form-data`, a part without a filename, or no part |
| 400 | a filename that is not a path inside the tender folder: empty, starting with `/`, holding `\` or NUL, or with an empty, `.` or `..` part |
| 400 | two files at the same path, or a file the disk will not take |
| 409 | a slug that has `<projects>/<slug>` or `<runs>/<slug>`: an upload never writes into a project that exists |
| 411 | no `Content-Length` |
| 413 | more than 4 GiB |

## Reading

The API starts `pipeline/run.py <projects>/<slug>/tender <slug> --run-id <run_id> --runs <runs>` as a process of its
own, in a session of its own, so it outlives the API; what it prints goes to the run's `log.txt`. The request returns
when the process holds the run's lock. Everything the API tells of a reading it reads from the run folder, so the API
can stop and start again without losing one: the lock, which the process that reads the run holds with its pid in
it, the file check `files.json` and the events `events.jsonl` (see `pipeline/README.md`). Cancel sends SIGTERM to
that pid: the process writes the event that it was cancelled and ends at once, and the folder stays as it is. Retry
starts the same command again, and `--run-id` continues the run: a step whose answer is stored is not asked again.

No event the API sends carries its `why`, in the run's status and in the list alike. `why` is English for the owner
and can hold Google's whole answer, its project number among it; the app says why from `reason`. The run folder's
`events.jsonl` and `log.txt` keep it.

## Limits

The server has two limits:

- It binds 127.0.0.1 and answers only requests addressed to `localhost` or `127.0.0.1`. CORS allows the origins
  `http://localhost:*` and `http://127.0.0.1:*`, and a POST from any other origin gets 403. `--host` serves firm data
  without login to anyone who reaches the port, and the server prints a warning.
- Changes belong to the run they were made on. After `pin`, the new run starts with no changes, and the old changes
  stay in the log with their own `run_id`.
