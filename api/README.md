# api

Serves stored runs and the built app to the firm's named accounts, keeps the estimator's changes, takes a new tender
and starts its reading. It knows the run folder (see `pipeline/README.md`) and imports no pipeline code.

```
.venv/bin/python -I api/serve.py [--runs $ESTIM_DATA/runs] [--projects $ESTIM_DATA/projects] [--state $ESTIM_DATA/state]
                                 [--app app/dist] [--port 8787]
.venv/bin/python -I api/serve.py pin <slug> <run_id>
.venv/bin/python -I api/serve.py user add <email> <name> [--url http://127.0.0.1:8787]
.venv/bin/python -I api/serve.py user remove <email>
.venv/bin/python -I api/serve.py routes
```

`serve.py` gives the app one pinned run per project and keeps the estimator's changes. The first time it sees a
project, it pins the latest finished run, the one with `bundle.json` and `report.json`. `pin` shows another finished
run from then on. The server sends the stored files as they are and computes nothing; the label index of a result
built before `b/labels.json` is the one answer it picks out of a stored file.

| Request | Answer |
| --- | --- |
| `POST /api/login` | `{email, password}`. 200 `{email, name}` with the session cookie, 401 for a wrong email or password, 429 while guessing is held back (see Accounts) |
| `POST /api/password` | `{token, password}`, the token from the owner's link. 200 `{email, name}` with the session cookie, 400 for a password under 12 characters, 410 for a link that is spent or past its time |
| `POST /api/logout` | 204, and the session ends on the server |
| `GET /api/me` | `{email, name}` of the person logged in |
| `GET /api/projects` | one entry per project. First, newest first, each whose reading has not finished: `id`, `name`, `run_id` (its latest run), `addedAt` and `reading`, `{running, end}`, whether a process reads it now and the `run` event its last invocation ended with (`null` while none has). Then each with a finished run: `id`, `name`, `run_id`, `addedAt`, `posts`, `hours`, `changes`. `name` is the result's project name, else the name the upload gave, else the slug |
| `GET /api/projects/<slug>` | the pinned run's `bundle.json`, byte for byte, with the header `X-Run-Id` |
| `GET /b/<slug>/<path>` | a file from the pinned run's `b/`. A path that leaves `b/` gets 403. |
| `GET /api/projects/<slug>/labels` | `{doc: {page: {label: [[x, y], ...]}}}`, the label index the pinned run's result was built with: its `b/labels.json`, or for a result built before that file, the labels its `intake.json` holds for each drawing page. `{}` for a page whose text is drawn as curves |
| `GET /api/projects/<slug>/state` | `{run_id, state, by}`. `state` is the app's `ProjState` folded from the pinned run's changes, plus `notes`; `by` gives, in the same shape, the name of who made the last change of each key that is set |
| `POST /api/projects/<slug>/changes` | `{id, run_id, kind, key, value}`, stored as made by the person logged in; a `who` in the body is ignored. 201 when stored, 200 when `id` is already stored, 400 for a bad body, 409 with the pinned `run_id` when `run_id` is another run |
| `GET /api/changes[?slug=]` | every change as JSON lines, oldest first |
| `POST /api/projects/<slug>[?name=]` | a new project's tender as `multipart/form-data`, one part per file, its filename the file's path in the tender folder, and the name the project is shown by. 202 `{slug, run_id}` once the reading has started; see Upload for what is refused |
| `GET /api/projects/<slug>/runs/<run_id>` | `{run_id, running, files, events}`: whether a process reads the run now, the file check (`files.json`, `null` until intake wrote it) and the events (`events.jsonl`), oldest first, each without its `why` |
| `POST /api/projects/<slug>/runs/<run_id>/cancel` | 202 when the process that reads the run was asked to stop, 409 when none does |
| `POST /api/projects/<slug>/runs/<run_id>/retry` | 202 when the run continues where it stopped, 409 while a process reads it or when it is finished, 404 when the project has no tender |
| `GET /<path>` | a file of the built app (`--app`), or its `index.html` for any other path outside `/api/` and `/b/`, which the app's router reads |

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
change with the server time `at` and `who`, the email of the account that made it, and no row is updated or deleted.
The table `pins` holds the pinned run of each project. The accounts are in the same file (see Accounts).

## Accounts

The pilot is one firm. Every account sees and changes every project; there are no firms, roles or sharing.

The owner makes an account on the machine that holds the data:

```
.venv/bin/python -I api/serve.py user add estimator@example.com "Förnamn Efternamn" --url https://<where the app is opened>
```

It prints a link to `/losenord#<token>`, good once and for 24 hours, which the owner gives the person. There the person
chooses their own password, of at least 12 characters, and is logged in. The token is after `#`, so the browser never
sends it in a request line or a referrer. The same command for an existing email prints a new link for someone who
forgot their password; their earlier links stop working, and the old password works until the new one is set. A link
that is unknown, spent or past its time gets 410 before any password is hashed, and of requests sent at once with one
link, one sets the password.
`user remove <email>` deletes the account and ends its sessions; its changes keep its email.

A session is a random token in the cookie `estim_session`: `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` unless
the request is addressed to `localhost` or `127.0.0.1`. It ends after 14 days, at log-out, and when the person sets a
new password, which ends all their sessions. `estim.db` keeps only what cannot log anyone in: the table `accounts`
holds each email, name and scrypt hash of the password, and `links` and `sessions` hold the sha256 of each token with
its end. No password or token is written to a log.

`ROUTES` in `serve.py` is the one table of routes, and every request goes through one gate: without a session, every
route answers 401, whatever the method or path, but the three in `OPEN`, which a browser that is not logged in needs:

| Open route | Why |
| --- | --- |
| `POST /api/login` | starts a session |
| `POST /api/password` | sets a password from the owner's link, and starts a session |
| `GET /<path>` outside `/api/` and `/b/` | the app's own files, so it can show the log-in screen; the built app holds no project |

A route added to `ROUTES` is closed unless it is added to `OPEN`. `serve.py routes` prints the table, and
`tests/test_login.py` and `app/e2e-live/session.spec.ts` walk it and fail on a route outside `OPEN` that answers
without a session. A request that changes anything, any method but GET and HEAD, is refused with 403 unless its
`Origin` is the address it was sent to, so another site cannot post to the API in a logged-in browser, or log it in.

Every reply says `X-Content-Type-Options: nosniff` and `Content-Security-Policy: frame-ancestors 'none'`, so no other
site shows the app in a frame, and every reply but the app's own files says `Cache-Control: no-store`, so no browser or
proxy keeps a project's page for the next person. A body whose `Content-Length` is not a whole number of bytes gets
400, and one over 1 MiB 413, before it is read; an upload has its own limit, below.

Guessing is held back. After 5 wrong passwords for one email within 15 minutes, or 20 from one address, a log-in is
refused with 429 and no password is checked, until the oldest is 15 minutes old. A right password starts the email's
count again, and an email is counted as one however it is typed. An email with no account takes the same answer and
the same time as a wrong password. An email over 254 characters gets 400. The server holds the wrong tries of the last
15 minutes only, so what it holds is bounded by the tries the limits let through.

Not built: firms, roles, a second factor, mail. The owner hands each link over. The guess counts are kept in memory, so
a restart clears them, and behind a proxy every request would come from the proxy's address.

A first start of this server on a `estim.db` made before adds the three empty tables and changes nothing in `changes`
and `pins`.

## Upload

An upload makes a new project: its files go to `<projects>/<slug>/tender/` (`--projects`, default
`$ESTIM_DATA/projects`) as the pipeline expects a tender folder, a part's filename `ritningar/E-01.pdf` in the folder
`ritningar`, and `{by, at, name}`, the email of who uploaded it, when, and the name the upload gave or `null`, to
`<projects>/<slug>/upload.json`. The files land in a folder `<projects>/.upload-*` first, which becomes `<projects>/<slug>` only when every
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

- It binds 127.0.0.1 and answers only requests addressed to `localhost` or `127.0.0.1`. With `--host` it answers any
  address; the session cookie is then `Secure`, so log-in works only behind https.
- Changes belong to the run they were made on. After `pin`, the new run starts with no changes, and the old changes
  stay in the log with their own `run_id`.
