# estim-pipeline

Step 1 of the small pipeline. Code prepares the tender files. Gemini reads the whole tender and answers in bounded
pieces. Code verifies every quote and gives it a position on the page.

## Run a tender

Run each command from this folder with this folder's own environment (`python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`):

```
.venv/bin/python -I run.py ~/estim-os-data/projects/hagadalsskolan-uppsala/tender hagadalsskolan-uppsala
.venv/bin/python -I run.py ~/estim-os-data/projects/brf-karolinagarden/tender brf-karolinagarden --mask-amounts
```

Each command starts a new run in `runs/<slug>/<run_id>/`. To continue a stopped run, or to rerun a finished one,
repeat the same command with `--run-id <run_id>`. A step whose call record exists is not asked again, so a finished
run makes no model request and writes the same `bundle.json`. Add `--fresh` to redo intake and ask every step
again. The old records move to `calls-<time>/`.

`--mask-amounts` is for evaluation on `brf-karolinagarden` only. Its input document carries the firm's own prices.

The key is `GEMINI_API_KEY` from the environment or from `.env` in this folder (not in git). Every request appends its cost to
`runs/spend.jsonl`. No new request starts once that file holds `--budget-usd` (default 20).

## Steps

1. Guard. Before anything is read, `run.py` hashes every file in the folder and in its zips. If one matches a
   `role: "estimate"` entry in `~/estim-os-data/MANIFEST.json` (`--keys`), the run is refused.
2. Intake (`estim_pipeline/intake.py`). Text, line boxes and an image per page. PDF lines come from the text layer,
   rotation applied. DOCX pages come from the renderer copied from estim-os (`estim_pipeline/docx_render/`, see
   `VENDORED.md`). If that renderer fails on a file, the text is stacked on plain pages and the manifest marks the
   doc `"approx": true`.
3. Read (`estim_pipeline/read.py`). Every request carries the instructions, the contract `estim_pipeline/bundle.ts`
   and the whole tender, in that order and byte for byte the same. The frame request also writes the outline, the list of every post as `{nr, sec, name}`, so the parallel
   section requests cannot both write the same work. The requests are the frame, then the posts of
   each section in parallel, then two review requests in parallel. An answer that ends with a finish reason other
   than `STOP`, or is not JSON, is kept in `calls/<nn>-<step>.incomplete.json` and stops the run.
4. Check (`estim_pipeline/check.py`). `resolve_quote` is a port of `resolveQuote` in
   `estim-demo/src/lib/refs.ts`. Each ref is resolved against this run's `b/lines/`. A quote found on another page
   of the same doc moves there. A ref that resolves nowhere is removed and listed in `report.json`. Its item stays.
   Hours are `q * t`, and a `%` post takes its rate of the hours before it. Nothing here fails a run.

## Run folder

| Path | Content |
| --- | --- |
| `run.json` | slug, settings, creation time (the bundle's `meta.addedAt`), one entry per invocation |
| `intake.json` | files with `id` (`D1`...), `name`, `sha256`, `kind`, and per page `w`, `h`, `text`, `duplicate_of`, `drawing`, `labels` |
| `b/lines/<doc>.json` | `LinesFile`: per page, `[x, y, w, h, text]` in percent |
| `b/manifest.json` | `Manifest` |
| `b/pages/<doc>-<n>.webp`, `b/thumbs/<doc>-<n>.webp` | page images, 1400 px wide (drawings 4000 px on the long side), thumbs 180 px wide |
| `calls/<nn>-<step>.json` | one model request: step, model, thinking level, seconds, token usage, USD, finish reason, the answer text, and the request with each PDF given by its sha256 |
| `bundle.json` | `ProjectBundle` with `meta.id` = slug |
| `report.json` | quotes verified, moved and dropped, items without a source, hours by level and section, wall seconds, USD, requests |

## Serve

```
.venv/bin/python -I serve.py [--runs runs] [--state state] [--port 8787]
.venv/bin/python -I serve.py pin <slug> <run_id>
```

`serve.py` gives the app one pinned run per project and keeps the estimator's changes. The first time it sees a
project, it pins the latest finished run, the one with `bundle.json` and `report.json`. `pin` shows another finished
run from then on. The server sends the stored files as they are and computes nothing.

| Request | Answer |
| --- | --- |
| `GET /api/projects` | one entry per project with a finished run: `id`, `name`, `run_id`, `addedAt`, `posts`, `hours`, `changes` |
| `GET /api/projects/<slug>` | the pinned run's `bundle.json`, byte for byte, with the header `X-Run-Id` |
| `GET /b/<slug>/<path>` | a file from the pinned run's `b/`. A path that leaves `b/` gets 403. |
| `GET /api/projects/<slug>/state` | `{run_id, state}`. `state` is the app's `ProjState` folded from the pinned run's changes, plus `notes`. |
| `POST /api/projects/<slug>/changes` | `{id, run_id, kind, key, value, who?}`. 201 when stored, 200 when `id` is already stored, 400 for a bad body, 409 with the pinned `run_id` when `run_id` is another run |
| `GET /api/changes[?slug=]` | every change as JSON lines, oldest first |

`kind` is `override`, `settings`, `reviewed`, `pageReviewed`, `accepted`, `anbud`, `checklist` or `note`. `id` is a
uuid that the client makes, so a retry stores nothing twice. `value: null` clears `key`. An `override` value
`{q?, t?}` merges like `setOverride` in `estim-demo/src/state/store.ts`. A field set to `null` is removed, and an
override with no field left is cleared. An `override` or a `note` on a post nr keeps a copy of that post (`nr`,
`name`, `sec`, `lvl`, `q`, `unit`, `t`), so the log reads without the bundle.

Changes live in `state/estim.db`, which is SQLite and not in git. The table `changes` has one row per change with
the server time `at`, and no row is updated or deleted. The table `pins` holds the pinned run of each project.

The server has two limits:

- It binds 127.0.0.1 and answers only requests addressed to `localhost` or `127.0.0.1`. CORS allows the origins
  `http://localhost:*` and `http://127.0.0.1:*`, and a POST from any other origin gets 403. `--host` serves firm data
  without login to anyone who reaches the port, and the server prints a warning.
- Changes belong to the run they were made on. After `pin`, the new run starts with no changes, and the old changes
  stay in the log with their own `run_id`.

## Contract

`estim_pipeline/bundle.ts` is `estim-demo/src/types/bundle.ts` with `ProjectId = string`. The demo types
`ProjectId` as its three demo names, so a bundle with a real slug needs that change in the demo. Check bundles with
`eval/typecheck.py <bundle.json>`.

## Context caching

Gemini 4 models do not support explicit context caches. The API answers
`Explicit caching is not supported for models/gemini-4-neon.` The shared part of every request comes first and is
identical, so implicit caching can serve it. Each call record shows `usage.cached`, and cached tokens are priced
at the cached rate.

## Evaluate

```
.venv/bin/python -I eval/scorecard.py
.venv/bin/python -I -m pytest -q -p no:cacheprovider tests
```

`eval/scorecard.py` prints one table over the latest run of each job in `eval/jobs.json`. For Hågadalsskolan it
compares the luminaire counts per designation with the firm's offer, which it parses when it runs. Only the
scorecard reads an answer key.
