# api

## Private tenders

Use the [offline recovery drill](../deploy/recovery.md) for managed backups and rollback.
The SQLite commands below cover only the pilot database. Never reopen the shared pilot for invited users.

Set `DATABASE_URL` in the API environment to a PostgreSQL connection URI or libpq connection string.
A Unix socket uses the socket directory as `host`. Provision the `estim_app` role first. Apply
[`schema.sql`](schema.sql) once as a separate migration owner. The API login inherits `estim_app` and must have
no ownership, superuser or row security bypass rights. The API checks the role at startup. It never runs migrations
or falls back to SQLite after a connection error.

The migration owner seeds firms, the initial admin membership and the initial tender owner assignment.
A person is identified by the Google project and UID. Each API instance can start with an empty data directory.

Older local fixtures still use `runs/<uuid>/<run_id>` and `projects/<uuid>`.
New private submissions use the job records below. Local folders and process IDs have no authority over them.

### Invite a colleague

The project owner still creates the account in Identity Platform and keeps the initial password private.
The user can choose a password through **Välj lösenord** on the login screen.
The account must be active and Google must report the email as verified before invitation and again at login.
The app cannot create or verify an account.

The app has no invite. A private tool outside this repository makes a colleague's account together with its firm
membership before the first login (`deploy/managed/README.md`). A firm admin can still get a code from
`POST /api/firms/<uuid>/members` (below) and share `/logga-in#invitation=<code>` privately with the intended person.
Only that account can use it, once within 24 hours. Creating a replacement invalidates the previous code for
that account and firm. Membership alone gives no access to a tender.

The API checks the firm role before using the existing project account lookup and checks it again at issuance.
It binds the invitation to the Google project and UID, stores only a digest and sends no email. The browser
removes the link fragment on opening the login page. Reopen the original link after a reload.

| Caller | Request | Result |
| --- | --- | --- |
| Firm admin | `POST /api/firms/<uuid>/members` with `{email}` or `{uid}` | Returns the code once. An existing member gets 409. An unavailable or unverified account gets 422. |
| Invitee | `POST /api/login` with `{email, password, invitation}` | A verified Google account matching the UID can redeem the code once within 24 hours. An existing member signs in without a code. |
| Member | `GET /api/me` | Returns the person's UUID in `id`, display email, firms, roles, `upload` per firm when the person may create tenders there, and a public session ID in `session`. |
| Tender owner | `POST /api/projects/<uuid>/members` with `{uid, role}` | Assigns a current firm member as a `viewer` or `editor`. |
| Tender owner | `DELETE /api/projects/<uuid>/members` with `{uid}` | Revokes a viewer or editor assignment. |
| Firm admin | `DELETE /api/firms/<uuid>/members` with `{uid}` | Cancels pending admission and removes an ordinary member and their assignments in the firm. |
| Tender editor or owner | `POST /api/projects/<uuid>/status` with `{status, amount, day, reason, note}` | Sets the bid status: `new`, `calculating`, `submitted` or `won` with an amount in whole kronor and an ISO day, `lost` or `declined` with a reason. Returns the stored status. A field the status does not take gets 400. `GET /api/projects` gives each tender's newest status in `bid`, `null` when none was set. |

A viewer can read the tender, its sources and its bid status. An editor can also save changes and set the bid status.
A tender owner can manage assignments. Firm admins need an assignment to read a tender.
The list and change history include only assigned tenders. Each database transaction uses the current session's
digest. Removing a membership or changing an assignment invalidates that person's sessions across firms.

Use the session cookie and `X-Estim-Session` on authenticated writes. A stale tab's session ID fails after an account
switch. Use the person UUID for `by` on edits. Login and invitation codes travel in JSON bodies. The private
outbox stays in tab memory. Closing the tab loses unsaved changes. Other tabs clear on login or logout and
check membership on focus and every 15 seconds. The API checks access on each request.

Cloud Run requires `--public`, `K_SERVICE` and `DATABASE_URL` to listen on `0.0.0.0`.
Private transfers never launch the local reader.

### Private uploads

The migration owner maps each firm to one [bucket suffix](../deploy/managed/infra/main.tf) in
`firm_buckets(firm, suffix)`. Even admins need `tender_creators(firm, person)` to upload and
`reading_grants(firm, person)` to submit. Only the creator can resume or submit an open upload.
Removing creation rights cancels open transfers. Removing reading rights stops submitted work.
Losing ownership or membership cancels both. Restoring a grant never restarts cancelled work.

For 24 hours the creator can open a transfer from another desktop. `GET /api/projects` lists it with
`upload: "open"`, and the app opens it at `/nytt/<tender>`. Once all parts are stored, the creator can choose
**Läs underlaget** without selecting files again. Opening the transfer alone never submits it. If parts are missing,
select the same files to send just the missing parts. A submitted tender is listed under the folder's name until
its reading completes, then under the name the reading found in the tender, which its export also carries.

The browser sends the session cookie and `X-Estim-Session` on every request.
Each file has a server-issued version UUID and an ordered list of SHA-256 digests, one per 4 MiB part.
The last part can be shorter. The API accepts up to 4 GiB per tender and 1 MiB of JSON per request.

| Request | Result |
| --- | --- |
| `POST /api/firms/<firm>/uploads` | Takes `{request, name, files: [{path, size, digests}]}`. Reuse the request UUID and identical files to recover the new tender and owner assignment. |
| `GET /api/projects/<tender>/upload` | Lists file versions and the number of accepted parts per file. |
| `POST /api/projects/<tender>/upload/resume` | Recovers a missing receipt for the next part in upload order. |
| `PUT /api/projects/<tender>/upload` | Accepts the next part with `X-Estim-Version` and zero-based `X-Estim-Part`. |
| `POST /api/projects/<tender>/upload/seal` | Checks the creator and exact ordered `{versions}`. Returns 202 with `run_id` and `pending_verification` before storage reads. Repeating submission recovers the same job. |
| `GET /api/projects/<tender>/runs/<run_id>` | Returns state, running flag, stop reason, verified bytes, completed provider steps, the file check, pages read by file, the named step, any failure, and as `resumable` whether this person can continue a stopped reading. |
| `POST /api/projects/<tender>/runs/<run_id>/cancel` | The submitting owner can stop pending, queued or active work. A completed result stays final. |
| `POST /api/projects/<tender>/runs/<run_id>/retry` | The submitting owner puts a `resumable` reading back in the queue. Any other gets 409 and stays as it was. |
| `GET /api/projects/<tender>/files` | Returns one sealed part to an assigned user. Requires both part headers. |
| `DELETE /api/projects/<tender>` | The owner deletes the tender, sent or not. Returns 204 when no row and no original is left, 409 while it is checked or read, and 503 when the bucket did not delete every original: the tender stays listed and the next request finishes it. |

The read-only `estim.manifests` view has one row per sealed file. It records the firm, tender, creator,
bucket suffix, version, path, size, file SHA-256, part digests and generations. Each object key is
`originals/<tender>/<version>/<part>`. The API reads only the recorded generation.
The worker seals the upload and queues its one reading in the same transaction.

A deleted tender leaves one row, its firm, ID and time in `recovery_exclusions`, so that no restore brings it back.
Its originals can be restored from the bucket's soft delete for 7 days, and database backups hold its rows until
they expire ([stores.tf](../deploy/managed/infra/stores.tf)).

### Managed jobs

The migration owner authorizes a worker login per firm through `worker_firms(login, firm)`. The login inherits
only `estim_consumer` ([services.sql](../deploy/managed/services.sql)). Its functions check current membership,
owner assignment, reading grant, firm, frozen versions and attempt. The app cannot claim work, supply file hashes,
read model replies or publish results.

The [consumer](../tools/managed_service.py) claims one phase at a time with a 60-second lease and reads each
generation-bound part through the parts broker into private scratch. Verification checkpoints whole files. An
interrupted file starts again from its first part to compute its SHA-256. A changed part stops the job. The 24-hour
upload deadline applies through sealing. After sealing, closing the browser has no effect on a reading.

`claim_job` counts committed tickets in `job_attempts` while holding the job lock. Verification and
reading each have a provisional limit of three claims across all workers. After the last lease expires,
the next eligible claim stops the job as `attempts_exhausted`, clears the lease and continues to the
next tender. Checked progress and receipts remain available. The count starts again when the job goes back in the
queue, by a continue or by a late or reconciled answer, and resubmission does not reset it. Input, access and provider
failures take precedence.

`resume_job` continues a stopped reading under its own job, so that every stored answer is checked again for free
before a new one is asked for. The database function `resumable` decides which stops it takes. It refuses a file
that cannot be used, an answer cut off at the output limit, an answer Google blocked or whose cost is unknown, and a
stop by a person. Every other stop of the reader goes on from the first answer it lacks. A step whose answers the
reader's own check refused may ask for one answer more per continue, counted in `jobs.extra`. After 8 free refusals
a step gets 8 new tries, and the old ones keep their receipts under numbers below 0. A fault in the reader itself
stops the reading again at no cost until a release repairs it. A section missing before the stop stays missing. A
reading whose requests a release changed after the stop stops again at no cost.

The consumer's [reader](../tools/managed_reader.py) reads a private tender into `runs/<tender>/<run_id>` with the
[live reader's function](../pipeline/README.md#the-live-reader), and sends every model call through the private
gateway. The 4 MiB JSON limit applies to the prompt and request settings. Each attachment position refers only to the
verified bytes staged for that call. The worker checks the input or derived file against this attempt's inventory and
binds its type, position and content to the request fingerprint. There is no shared file lookup.

The project list gives the job ID as `run_id`. The reading status route gives the file check as `files`, the pages
checked so far by file name as `read`, and any failure step or section. Once a reading's files are read, `step` names
how far it has come: `facts`, `build` or `link`. The consumer reports it within a second of a pipeline step starting,
and a new claim clears it. A file that is not read does not stop the reading: `files` names it by its relative
path, also inside an archive, with its reason code, while the reading runs and in the finished result. A tender with
no page to read stops at intake as `unsupported`, before any model request.
The submitting owner can upload a corrected copy of the complete tender as a new project. An oversized
single-page PDF is named in `failure.file`. A missing, changed or corrupt stored original gives
`failure.reason` of `input-unavailable` and the original's relative name in `failure.file`. Contact support
for storage recovery. Only the submitting owner can see these details before sealing. After sealing, the
current assignment controls access.

Each checkpoint commits cited page images and their references together. A replacement keeps all checked groups
and reuses their original page images. While a reading runs and after it stops, no route serves its evidence or page
images. A published result serves its cited pages through the review route. A successful end event, matching IDs
and the hashes its report names precede publication. The report, reader ledger and provider replies stay private.

Before publication the consumer builds the result a second time from the stored answers. A second build that differs or
fails is a fault in the reader's code, so the estimate is still published. The consumer writes one line to its standard
error with the run ID and the files that differ, or the error's type and its line in the code, and no tender text.

The reader step, semantic retry and continuation segment identify one logical request within a run. Reuse
them with the same model, route and body to recover the stored answer. PDF cuts are kept across attempts so
the reader reuses the same bytes. Distinct steps can overlap. Concurrent callers for the same step
wait for the first reply. A settled reply can be recovered with no budget left. The gateway checks budgets
and commits each new dispatch before sending. A temporary hold can cause one wait before reservation.
After a confirmed zero-cost 429, 500 or 503, the step waits and tries again with a new reservation and
receipt, 8 tries in all: 15 s doubled per try up to 300 s, each wait up to a quarter longer at random, about 18
minutes. Other steps go on meanwhile, and a cancel ends the wait within a second. A wait leaves no request open, so a
delivery that reaches its 1800 s while a step waits ends cleanly, and the next attempt goes on from that step's
next try. An unconfirmed cancellation prompts the estimator to retry only if a fresh read still shows
an active job.

Any other refusal, block or invalid answer stops the job. PostgreSQL keeps the gateway status, receipt and
actual cost, including zero. The job identifies the failing step and its section when available. When the reader's own
check rejected the answer twice, `jobs.failure` also holds that check's words as `error`, for whoever investigates the
stop. The status route leaves `error` out. Settlement and
reconciliation record the digest of the entire answer including usage. Replay and publication verify it.
Unknown usage leaves the cost empty. A matching, fully billed answer arriving after lease expiry
can be replayed by an authorized replacement. Cancellation or withdrawal of access allows only the
bill to be recorded. Other unresolved charges require the migration owner to supply the bill and answer
through `reconcile_step(request_key, receipt, usd, answer)`. Resumption requires a usable answer for
every step.

### Review a completed reading

Select **Öppna kalkylen**. **Kalkyl** shows hours, linked purchases and cited pages. A saved quantity recalculates
the post and percentage bases. A purchase follows a single linked post with matching unit and original quantity.
The API requires whole pieces for `st` in any letter case. Only a post whose quantity the reading did not give
holds approval and Excel back, until a quantity is saved for it. Requirements without a priced post and assumed
purchases block nothing. The screen shows an assumed purchase's quantity and marks it on the card, not on the row. The
Excel file and the purchase list have no such mark, so they leave it empty, and the revision holds it empty too. A
purchase with no quantity on the screen is one the reading gave none, or one the server cannot tell the quantity of.
Different names alone cannot distinguish two purchases that claim the same material, work item, quantity, unit and
source. Separate checked occurrences or distinct verified E-numbers can. The Excel file holds the sheets Kalkyl and
Inköp, and names each source as the screen does. The bundle, the calculation and both files put each document's name
where the reading's prose has its code, D1 to Dn, so the screens and the files read one text. A text that holds a code
the tender also prints as a word, as the reading's last checkpoint found, stays as it is, and a reading with no
checkpoint keeps its codes.

A finished reading opens in the project tabs as a finished run does, at the same paths and with the tab session:
`GET /api/projects/<tender>` gives its stored bundle with `X-Run-Id`, and `GET /b/<tender>/manifest.json`,
`files.json` and `pages/<doc>-<page>.webp` its manifest, file check and cited pages. Any other file is 404. The list
gives it as a finished project, with `managed`, `client`, `place` and `deadline` from the result. The app reads the
calculation again on focus, when the browser is back online and after a refused or lost correction. It keeps no
unsaved quantity.

All routes below extend `/api/projects/<tender>/runs/<run_id>/review` and require the current tab session.
The API checks tender assignment on each request. Responses use `no-store`.

| Request | Access |
| --- | --- |
| `GET` | Read the current calculation, checked citations, the posts that block and the decisions. |
| `GET /page?attempt=&d=&p=` | Open a page cited by the final result. The preview route retains its original limits. |
| `POST /correct` | Owners and editors send `{revision, nr, quantity}`. The correction invalidates approval. A quantity set back to the reading's is no correction. |
| `POST /export` | The owner sends `{revision}` to approve the calculation and download it as Excel. An editor downloads only an approved one. A result in which no post counts has no file, here or from `/purchases`, and gets 409. |
| `POST /purchases` | The purchase list as CSV, with the rows and first four columns of the Excel file's Inköp. Who may download it is as for `/export`, and it approves nothing. |

The server serializes decisions and exports per reading. A stale revision gets 409. It binds the original
file generations, project name, bundle, checked sources, edits and recalculation. Excel uses the authorized
project name and stores all text literally. A changed page or result blocks review.
The worker commits the final sources with the result before deleting its private scratch directory.

### Local proof

Put `initdb` and `pg_ctl` on PATH. The tests start their own PostgreSQL cluster on a private Unix socket.
They use synthetic accounts and a fixture run. `tests/test_login.py` and `tests/test_proxy.py` hold log-in, sessions and
the limits on wrong passwords (see Accounts and Behind a proxy).

```
ESTIM_REQUIRE_POSTGRES=1 .venv/bin/python -I -m pytest -q tests/test_login.py tests/test_proxy.py tests/test_membership.py tests/test_managed_service.py
```

## Local simulator and pilot file format

The remaining SQLite examples describe shared fixtures and the old pilot data. Serving SQLite requires a
loopback identity simulator. The maintenance commands operate on SQLite only.

```
.venv/bin/python -I api/serve.py [--runs $ESTIM_DATA/runs] [--projects $ESTIM_DATA/projects] [--state $ESTIM_DATA/state]
                                 [--app app/dist] [--port 8787] [--public https://estim.example.se]
.venv/bin/python -I api/serve.py pin <slug> <run_id>
.venv/bin/python -I api/serve.py project remove <slug>
.venv/bin/python -I api/serve.py backup <folder>
.venv/bin/python -I api/serve.py restore <backup file>
.venv/bin/python -I api/serve.py routes
```

`serve.py` gives the app one pinned run per project and keeps the estimator's changes. The first time it sees a
project, it pins the latest finished run, the one with `bundle.json` and `report.json`. `pin` shows another finished
run from then on. Before offering a finished run for pinning, the API removes its `.replaceable` file if present
so the integrated reader keeps that estimate intact even if the state directory moves.
The server sends the stored files as they are and computes nothing; the label index of a result
built before `b/labels.json` is the one answer it picks out of a stored file.

| Request | Answer |
| --- | --- |
| `POST /api/login` | `{email, password}`. 200 `{email}` with the session cookie, 401 for a wrong email or password, 403 for an account blocked in Google's console, 429 while guessing is held back, 502 when Google says no for another reason, 503 when Google does not answer (see Accounts) |
| `POST /api/reset` | `{email}`. 202 `{}` once Google was asked to mail the link that sets a password, whatever it answered; 400 for no email, 429 as for a log-in, 503 when Google does not answer |
| `POST /api/logout` | 204, and the session ends on the server |
| `GET /api/me` | `{email}` of the person logged in |
| `GET /api/projects` | one entry per project. First, newest first, each whose reading has not finished: `id`, `name`, `run_id` (its latest run), `addedAt` and `reading`, `{running, end}`, whether a process reads it now and the `run` event its last invocation ended with (`null` while none has). Then each with a finished run: `id`, `name`, `run_id`, `addedAt`, `posts`, `hours`, `changes`. `name` is the result's project name, else the name the upload gave, else the slug. Each entry has `removable`: whether the app uploaded it, so that `DELETE` removes it |
| `GET /api/projects/<slug>` | the pinned run's `bundle.json`, byte for byte, with the header `X-Run-Id` |
| `GET /b/<slug>/<path>` | a file from the pinned run's `b/`. A path that leaves `b/` gets 403. |
| `GET /api/projects/<slug>/labels` | `{doc: {page: {label: [[x, y], ...]}}}`, the label index the pinned run's result was built with: its `b/labels.json`, or for a result built before that file, the labels its `intake.json` holds for each drawing page. `{}` for a page whose text is drawn as curves |
| `GET /api/projects/<slug>/state` | `{run_id, state, by}`. `state` is the app's `ProjState` folded from the pinned run's changes; `by` gives, in the same shape, the email of who made the last change of each key that is set |
| `POST /api/projects/<slug>/changes` | `{id, run_id, kind, key, value, by}`, `by` the email of who made it, stored as made by the person logged in; a `who` in the body is ignored. 201 when stored, 200 when `id` is already stored, 400 for a bad body, 401 when `by` is not the email of the person logged in, 409 with the pinned `run_id` when `run_id` is another run, 410 when the project is not there, so the app drops the changes that wait for it |
| `GET /api/changes[?slug=]` | every change as JSON lines, oldest first |
| `POST /api/projects/<slug>[?name=]` | a new project's tender as `multipart/form-data`, one part per file, its filename the file's path in the tender folder, and the name the project is shown by. 202 `{slug, run_id}` once the reading has started; see Upload for what is refused |
| `DELETE /api/projects/<slug>` | removes the project and everything this server keeps of it (see Removal). 204 when removed, 404 when nothing of it is kept, 403 for a project the app did not upload, 409 while a process reads one of its runs, 400 for a name that is no slug |
| `GET /api/projects/<slug>/runs/<run_id>[?preview=]` | `{run_id, running, files, events, now}`: whether a process reads the run now, the file check (`files.json`, `null` until intake wrote it), the events (`events.jsonl`), oldest first, each without its `why`, and the server's time as it answers, to the millisecond. An event's `at` is the server's time too, so the app counts how long a step has run against `now`, not against the estimator's clock. The reading screen also asks for `preview` (see Reading) |
| `GET /api/projects/<slug>/runs/<run_id>/preview/page?attempt=&d=&p=` | WebP image of a cited page in the current preview. 404 if the citation or attempt is no longer current or the image has yet to be drawn |
| `POST /api/projects/<slug>/runs/<run_id>/cancel` | 202 when the process that reads the run was asked to stop, 409 when none does |
| `POST /api/projects/<slug>/runs/<run_id>/retry` | 202 when the run continues where it stopped, 409 while a process reads it or when it is finished, 404 when the project has no tender, 503 when the reading could not start (see Reading); the run stays as it was |
| `GET /<path>` | a file of the built app (`--app`), or its `index.html` for any other path outside `/api/` and `/b/`, which the app's router reads |

`kind` is `override`, `settings`, `reviewed`, `pageReviewed`, `accepted`, `anbud`, `checklist`, `note`, `missing` or
`signoff`.
`id` is a uuid that the client makes, so a retry stores nothing twice. `value: null` clears `key`. An `override` value
`{q?, t?}` merges like `setOverride` in `app/src/state/store.ts`. A field set to `null` is removed, and an
override with no field left is cleared. An `override` or a `note` on a post nr keeps a copy of that post (`nr`,
`name`, `sec`, `lvl`, `q`, `unit`, `t`), so the log reads without the bundle. A `note` is the comment an estimator
writes on a post in Kalkyl, `null` when removed; the team reads them as the lines of kind `note` in `GET /api/changes`,
each with `who`, `at` and that copy of the post. A `missing` change is the estimator
saying the result misses something: `key` is a new id, `value` is `{text, d?, p?}`, the text and the document and
page it was reported from. A `signoff` change is the estimator's answer on one row of the requirement list: `key` is
the row's `id` in the run's `krav`, and `value` is `{ok: true}` when the lines that take the row cover it, or
`{ok: false, text}` when they do not, with what is missing. A key that is no row of the run gets 400.

`by` is there for one browser used by two people in turn: a tab that still shows the first person sends their change
with the second person's cookie, and the server refuses it rather than store it as the second's. The app then goes to
log in, and the change waits for the person who made it.

Changes live in `$ESTIM_DATA/state/estim.db`, which is SQLite and not in git. The table `changes` has one row per
change with the server time `at` and `who`, the email of the account that made it; no row is updated, and rows are
deleted only with their project (see Removal). The table `pins` holds the pinned run of each project, and `removed` one
line per removed project. The sessions are in the same file (see Accounts).

## Accounts

The SQLite simulator shares all fixture projects. PostgreSQL uses the permissions above.

The accounts are Google's: Firebase Authentication, which Google Cloud calls Identity Platform. The owner adds, blocks
and deletes people in Google's console, and adds a firm's estimators with a private tool outside this repository
(`deploy/managed/README.md`); no one can make an account through this server or the app.
The server asks Google's Identity Toolkit REST API itself, so the app holds no Google code, project id or key. Google
gets the email, the password at a log-in and what it needs to send its email; no tender content. It needs two settings,
from the environment or `$ESTIM_DATA/.env`, and does not start without them:

| Setting | |
| --- | --- |
| `GOOGLE_CLOUD_PROJECT` | the project that holds the accounts |
| `IDENTITY_API_KEY` | an API key of that project that reaches Google's log-in service only, kept in the secret `identity-api-key` |

`IDENTITY_URL` and `GCE_METADATA_HOST` put a stand-in in Google's place, `tests/standin_identity.py`, which the tests
and `./dev` use. `LOCAL_STORAGE`, which `./dev` sets, does the same for the uploads' storage. It may only be
`http://127.0.0.1:<port>`: the API does not start on any other address, and without it uses Google's. A log-in asks Google three things:

1. The project's config (`admin/v2/projects/<project>/config`), with the machine's own token from its metadata server;
   the app's identity holds the role Firebase Authentication Viewer for this and for 3 (`deploy/managed/infra/main.tf`),
   and the config is set by hand (`deploy/managed/README.md`, Before live use). Unless self sign-up is off and a password of at least 8 characters is required, also at sign-in, it
   answers 502 and sends no password to Google. Google enforces the 8 characters at sign-in, whichever page set the password: its own page
   from the email, or its console when the owner adds a person.
2. The email and password (`accounts:signInWithPassword`, with the API key). A wrong email or password gets 401, both
   alike, whether Google's email enumeration protection is on or not, and an account blocked in the console 403. The
   tokens Google answers with are dropped at once.
3. The account, by its id, in this project (`projects/<project>/accounts:lookup`), so an API key of another project
   logs no one in here: 502.

When Google says no for another reason, the reply is 502 and the server's log says what Google said; when it does not
answer within 10 seconds, or answers with a server error, 503. For each the log-in screen asks the person to try again,
and never says the password is wrong.

`POST /api/reset`, from "Välj lösenord" on the log-in screen, asks Google to mail the person a link
(`accounts:sendOobCode` with `PASSWORD_RESET`, in Swedish by `X-Firebase-Locale: sv`). The link opens Google's page,
where the person sets a password; a person the owner has just added sets their first one the same way. It answers 202
whatever Google says, also a no, such as that the email has no account, is blocked or has had too many of these
emails, or that Google holds requests back; the server's log says what it said. Only when Google does not answer, 503.
So it tells no one which emails have an account or which are blocked, and a person Google said no for learns it from
no email arriving. It is held back as a log-in is, each request counted: after 3 for one email from one address within 15 minutes, or 10 from one address, it answers 429
and Google is not asked, so no one floods a mailbox or spends the project's emails from one address. Google's own limit
holds beyond that.

A session is a random token in the cookie `estim_session`: `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` unless the
request is addressed to `localhost` or `127.0.0.1`. Behind the proxy the cookie is `__Host-estim_session`, always
`Secure` and with no `Domain`, so a browser takes it only over https and from the public host itself, and no other host
of the site can set it; a cookie under the other name is no session there. It ends after 14 days and at log-out. The
server asks Google about a session (3 above) when the last answer is a minute old, and ends it when the account is gone,
blocked, has another email, or had its tokens revoked since the log-in, as a new password does. So a person blocked or
deleted in the console is out within a minute. While Google does not answer, or says no for another reason, a session
holds until an hour after Google last confirmed it, a minute more at most, and then ends: a short outage of Google
throws no one out, and a person blocked during a long one is out within the hour and a minute. A session is asked about
once a minute at most, also when Google gave no answer, so while Google hangs one request of each session a minute
waits for it, 10 seconds at most, and the others do not. Only the request that asked Google ends a session, so requests
sent at once, as opening a project sends them, never end it while one of them waits for Google's answer.

`estim.db` keeps only what cannot log anyone in: the table `logins` holds the sha256 of each session's token, the
account's id and email, when Google last revoked its tokens as of the log-in, its end and when Google last confirmed
it. No password and no token of Google's is stored or written to a log. The tables `accounts`, `links` and `sessions`
of the server before Google's accounts are no longer read or written, and no code deletes them, as no data on the live
server is deleted here: a database that has them keeps them as they are. On a server that had accounts, `accounts`
holds the scrypt hash of each old password and every backup copies it (see Backup); the pilot firm's server had none,
as its backup of 14 Dec 2026 counted 0 accounts and 0 links. Dropping the tables is the owner's decision.

`ROUTES` in `serve.py` is the one table of routes, and every request goes through one gate: without a session, every
route answers 401, whatever the method or path, but the three in `OPEN`, which a browser that is not logged in needs:

| Open route | Why |
| --- | --- |
| `POST /api/login` | starts a session |
| `POST /api/reset` | asks Google for the email that sets a password, for someone who has none or forgot it |
| `GET /<path>` outside `/api/` and `/b/` | the app's own files, so it can show the log-in screen; the built app holds no project |

A route added to `ROUTES` is closed unless it is added to `OPEN`. `serve.py routes` prints the table, and
`tests/test_login.py` walks it and fails on a route outside `OPEN` that answers
without a session. A request that changes anything, any method but GET and HEAD, is refused with 403 unless its
`Origin` is the address it was sent to, behind the proxy the public origin with its scheme, host and port, so another
site cannot post to the API in a logged-in browser, or log it in.

Every reply says `X-Content-Type-Options: nosniff` and `Content-Security-Policy: script-src 'self'; frame-ancestors
'none'`, so the browser runs no script but the app's own files and no other site shows the app in a frame, and every
reply but the app's own files says `Cache-Control: no-store`, so no browser or proxy keeps a project's page for the next
person. `Server` says `estim` and no version. Behind the proxy every reply also says `Strict-Transport-Security:
max-age=31536000`, so a browser that has opened the app goes to it only by https for a year. A body whose
`Content-Length` is not a whole number of bytes gets 400, and one over 1 MiB 413, before it is read; an upload has its
own limit, below. A request the server cannot read, or with a method it has not, gets one line with the same headers.
A connection that sends nothing for 60 s is closed unanswered, so a request that stops before its end holds no thread.
The 60 s run from the last piece, so an upload of any size on a slow line ends well while its pieces come. A reply is
one write, which must end within the 60 s; the largest, the app's own script of 0.9 MB, came whole at 8 KB/s, which
takes two minutes, as the system takes the reply in at once.

Guessing is held back. After 5 wrong passwords for one email from one address within 15 minutes, or 20 from one address,
a log-in is refused with 429 and Google is not asked, until the oldest is 15 minutes old. A try Google gives no verdict
on, 502 or 503, is not counted, and Google's own limit (`TOO_MANY_ATTEMPTS_TRY_LATER`) also gets 429. So wrong passwords
from another address never keep the email's owner out. Each 429, also for the password email, leaves a line in the
server's log with the address the try was counted by. A right password starts the count of the email from that address
again, and an email is counted as one however it is typed. An IPv6 address is counted by its /64, which one home or
mobile line owns whole, and an IPv4 address as itself, also when written as IPv6. It does not stop many addresses that
each guess one email fewer than five times in 15 minutes. An email with no account takes the same answer as a wrong
password. An email over 254 characters gets 400. The server holds the wrong tries of the last 15 minutes only, so what
it holds is bounded by the tries the limits let through.

PostgreSQL shares login and password reset limits across replicas and restarts. Each request reserves capacity
before contacting Google. The database stores expiring digests of the address and email with separate counts for
each identity project and operation. Only the SQLite simulator keeps these counts in memory.

A first start of this server on a `estim.db` made before adds the empty tables it lacks and changes nothing in
`changes`, `pins` or the tables it no longer uses.

## Behind a proxy

Estimators open the app at one public https origin. Google's load balancer takes the https and passes each request on
to this server on Cloud Run, which is told that origin:

```
.venv/bin/python -I api/serve.py --public https://estim.example.se
```

With `--public` the server takes a request only when its `Host` is the origin's host (`estim.example.se`, with its port
unless 443), and answers any other, none or two with 403. The cookie is `__Host-estim_session` (see Accounts), and every
reply says `Strict-Transport-Security`. Outside Cloud Run the server then listens on 127.0.0.1 only.

Who a log-in is from, for the guess limit, is the second entry from the end of `X-Forwarded-For`, its lines joined. The
load balancer [adds two entries last](https://docs.cloud.google.com/load-balancing/docs/https), the visitor's address
and then its own, so what a visitor writes in the header stands further forward. With fewer than two entries it is the
connection's address, which on Cloud Run is the same for everyone.

That holds only behind this load balancer. Where one entry is added, as by most other proxies, a visitor could write the
entry that is counted. Others have measured that Google adds one entry at the service's run.app address. The app answers
403 there while it answers the domain
([Browser login in development](../deploy/managed/README.md#browser-login-in-development)).

## Upload

An upload makes a new project: its files go to `<projects>/<slug>/tender/` (`--projects`, default
`$ESTIM_DATA/projects`) as the pipeline expects a tender folder, a part's filename `ritningar/E-01.pdf` in the folder
`ritningar`, and `{by, at, name}`, the email of who uploaded it, when, and the name the upload gave or `null`, to
`<projects>/<slug>/upload.json`. The files land in a folder `<projects>/.upload-*` first, which becomes
`<projects>/<slug>` only when every file is in, so a refused upload leaves nothing. It takes at most 4 GiB in all, about
twice the largest tender here (2.1 GiB on 12 Dec 2026), and a file of any size within that. It refuses:

| Status | When |
| --- | --- |
| 400 | a slug that is not 1 to 63 of `a-z`, `0-9` and `-`, starting with a letter or digit |
| 400 | a body that is not `multipart/form-data`, a part without a filename, or no part |
| 400 | a filename that is not a path inside the tender folder: empty, starting with `/`, holding `\` or NUL, or with an empty, `.` or `..` part |
| 400 | two files at the same path, or a file the disk will not take |
| 409 | a slug that has `<projects>/<slug>` or `<runs>/<slug>`, or whose removal has not finished: an upload never writes into a project that exists |
| 411 | no `Content-Length` |
| 413 | more than 4 GiB |
| 503 | the reading could not start (see Reading). Nothing of the upload is kept, so the same name can be sent again |

## Reading

The API starts `pipeline/run.py <projects>/<slug>/tender <slug> --run-id <run_id> --runs <runs>` as a process of its
own, in a session of its own, so it outlives the API; what it prints goes to the run's `log.txt`. The request returns
when the process holds the run's lock. It answers 503 when the reading could not start: the run's folder or the process
could not be made, as on a full disk, the process ended before it began, as when the pipeline cannot load, or it had not
begun after a minute, when the API stops it. The server's log says why, and the browser gets only that it could not
start. Everything the API tells of a reading it reads from the run folder, so the API can stop and start again without
losing one: the lock, which the process that reads the run holds with its pid in it, the file check `files.json` and the
events `events.jsonl` (see `pipeline/README.md`). Before sending SIGTERM, cancel revokes the current preview with
`.preview-cancelled-<attempt>`. A group that finishes while the signal is in flight cannot restore it. The process
records cancellation and exits. The API removes the preview and keeps the rest of the folder in place.
Retry starts the same command again, and `--run-id`
continues the run: a step whose answer is stored is not asked again.

The open reading screen asks for `?preview=latest` with its first status request. While the latest run is being read
and no run of the project has finished, it can receive a read-only `preview` from the run's atomic `preview.json`.
This holds the slug, run id, attempt, version, processed and total page counts, requirement `rows` and provisional
`tallies`. Older snapshots omit `tallies`. Each tally has only `what`, `n` (a nonnegative number or `null` for
unknown), `how`, `countSource` and `refs`. A true `countSource` means the first quote was supplied specifically
for the count. Both lists cite checked quotes with document names, pages, line ranges and highlight
boxes. Only pages cited in these lists can open for this attempt. Unexpected fields invalidate the preview.
The `docs` list gives each document's id, filename without extension
and whether the id occurs as a word in the tender, so the app, and the server once the reading has finished, can name
documents without changing printed codes.
The screen sends the version as `?preview=<version>` on its next poll.
If the snapshot is unchanged the server returns just that version in `preview`. An absent preview clears the list.
An ordinary upload can supply work and material rows during listing, with no provisional counts or spreadsheet
citations. The integrated reader can also supply counts and masked workbook quotes. The checker uses the
printed amounts only to locate the highlights.
Status gives the lock modification time in `X-Reading-Attempt`, or `unstarted` if startup stopped before the first
lock. A retry sent with `unstarted` only works while that first lock is absent. The app waits for the header before enabling cancel
or retry and sends it back with the action. The server rejects a changed lock with 409. Retrying the same run
invalidates its old snapshot and page URLs. Startup, cancellation and retry lock the project's directory so an
unrelated upload cannot delay a cancellation. A project being started cannot be removed.
The preview writes no bundle, pin or estimator changes.

No event the API sends carries its `why`, in the run's status and in the list alike. `why` is English for the owner
and can hold Google's whole answer, its project number among it; the app says why from `reason`. The run folder's
`events.jsonl` and `log.txt` keep it.

## Removal

A person logged in removes a project from the list in the app, after one question; the owner does it with
`serve.py project remove <slug>`, which also removes an upload that was never read. It deletes
everything this server keeps of the project: `<projects>/<slug>` (the uploaded files), `<runs>/<slug>` (every run:
page images, page text, the model's answers, events, logs), its rows in `changes` and its row in `pins`. Deleted rows
are overwritten in the file (`secure_delete`). No route then answers with anything of it, `GET /api/projects` does not
list it, and the slug can be used again.

It keeps one line in `removed`: the slug, when, and who (the email, or `owner` from the command line). No name or
content of the tender.

Only a project the app uploaded is removed: one with `<projects>/<slug>/upload.json`. Any other is refused with 403
and nothing is changed, so the test tenders, whose folders hold the firm's offer in `estimate/` and the readings the
scorecard rests on, are never removed this way. The app shows the delete button only on a project listed `removable`.
A removal already begun is finished at the next start whatever its project, since the check comes before its note.

It is refused with 409 while a process reads one of the project's runs: cancel the reading first. It removes only the
project's own two folders: a name that is no slug (a path, `.upload-*`, anything with a dot first) is 400, and a slug
must match a folder exactly. A link is deleted as a link, so a file it points at outside the folders stays.

A removal is done in this order, so one cut off after any step is finished by the next removal of the slug or the next
start of the server, and is never a project that is listed but half gone:

1. A note of who and when, `<runs>/.removing-<slug>.json`. Cut off here, the project is whole and listed. 2.
`<runs>/<slug>`, then `<projects>/<slug>`, moved to `.removing-<slug>` beside them. From the first move the project is
listed by no route and served by none, and an upload of the slug gets 409. 3. Its changes and pin deleted and the line
written, in one transaction. 4. The moved folders deleted, then the note.

Beyond this server's reach:

- The AI gateway keeps each file it was given for a reading in its bucket and deletes it 7 days after it was put there,
  by its own rule (`deploy/managed/infra/stores.tf`); a removal does not reach it.
- A backup made before the removal still holds the project's changes until that backup is itself deleted. A restore
  of it drops them again, while the database it replaces still holds the line (see Backup).
- A browser keeps nothing of a project once its person logs out, but a tab left open shows what it loaded until it
  asks the server again.

## Backup

```
.venv/bin/python -I api/serve.py backup <folder>
.venv/bin/python -I api/serve.py restore <backup file>
```

`backup` writes `<folder>/estim-<UTC time>.db`, one file in rollback-journal mode. It reads `estim.db` in one read
transaction, so it waits for a write under way and copies what was committed. It copies through SQLite's own backup,
so it also holds changes that are committed but still in `estim.db-wal`, should the database ever be put in WAL mode;
a copy of the file alone misses those. It checks the copy with `PRAGMA integrity_check` and compares its row counts
with the database's before it prints them, and it is linked to its name only then, so a file under that name is
always a whole, checked backup. A copy that fails the check is deleted. It never writes over a file.

`restore` puts a backup in place of `estim.db`. It is refused while a server uses the database (each server holds
`state/server.lock`, and no server starts during a restore). It first copies the database it replaces to
`state/estim-<UTC time>-replaced.db`, and deletes nothing. The backup is put in place in one transaction. After it:

- No one is logged in: sessions are not brought back. The accounts are Google's, so a restore changes none.
- A project removed after the backup stays removed: each line in `removed` that the replaced database holds and the
  backup does not is carried over, and that project's changes and pin are deleted again. A project removed before the
  backup and made again keeps its new changes.
- Changes made after the backup are gone from `estim.db`; they are in the replaced database.

The pilot's server made a backup every day and before each deploy, and sent it to a bucket that only the owner
reaches, since a backup holds the firm's changes, and from a server that had accounts before Google's the scrypt hashes
of their passwords (see Accounts). Each was deleted after 30 days, there and on the server, which is how long a removed
project's changes outlived it in a backup. Finland keeps its data in Cloud SQL, with Cloud SQL's backups
(`deploy/managed/README.md`). A restore onto a copy is tried by `tests/test_backup.py`.

## Limits

The server has two limits:

- It binds 127.0.0.1 and answers only requests addressed to `localhost` or `127.0.0.1`, or with `--public` only those
  addressed to the public host (see Behind a proxy). With `--host` it answers any address; the session cookie is then
  `Secure`, so log-in works only behind https.
- Changes belong to the run they were made on. After `pin`, the new run starts with no changes, and the old changes
  stay in the log with their own `run_id`.
