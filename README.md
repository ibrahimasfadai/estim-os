# estim-os

Estim reads Swedish electrical tenders and drafts an estimator's calculation basis with a clickable source for every
item. The pipeline reads a tender and writes a run folder. The API serves stored runs to the app and keeps the
estimator's changes. The app shows the result and every source.

## Layout

| Path | What it holds |
| --- | --- |
| `pipeline/` | reads a tender and writes a run folder: the answer-key guard, intake, read, check, `run.py`, the vendored DOCX renderer. See `pipeline/README.md`. |
| `api/` | serves stored runs and saves estimator changes: `serve.py`, `store.py`. See `api/README.md`. |
| `app/` | the web app (Vite, React, Bun). `app/src/types/bundle.ts` is the result format. See `app/README.md`. |
| `eval/` | `scorecard.py`, `label.py`, `typecheck.py`, `signoffs.py` |
| `tests/` | the Python tests |
| `setup`, `dev` | the commands below |
| `.github/workflows/check.yml` | the check on every pull request |

## Commands

```
./setup                                                   # once, and after a dependency changes
./dev                                                     # the API on your data and the app, until Ctrl-C
.venv/bin/python -I pipeline/run.py <tender dir> <slug>   # run a tender
```

`./setup` needs `python3.12` and `bun`. It makes `.venv` with `requirements-dev.txt`, installs the app's packages and
the browser for the app's e2e tests.

A run asks Gemini on Vertex AI as the Google account that `gcloud` is signed in with. Install the Google Cloud CLI
and run `gcloud auth login` once. The project and the location come from `$ESTIM_DATA/.env` (see Data).

`./dev` starts the API on `$ESTIM_DATA` and the app with `VITE_ESTIM_API` pointing at it, then prints the address
to open. Ctrl-C stops both. `API_PORT` (default 8787) and `APP_PORT` (default 5173) change the ports.

A run takes the tender folder as received and a slug, which becomes the bundle's `meta.id`:

```
.venv/bin/python -I pipeline/run.py ~/estim-os-data/projects/<slug>/tender <slug>
```

It writes `$ESTIM_DATA/runs/<slug>/<run_id>/`. Repeat it with `--run-id <run_id>` to continue a stopped run; a
finished run makes no model request. See `pipeline/README.md` for every flag and the run folder.

## Data

Data is not code. Tenders, results, the change log and the Vertex AI project live in `$ESTIM_DATA`, default
`~/estim-os-data`, never in this repository:

| Path in `$ESTIM_DATA` | Written by | Read by |
| --- | --- | --- |
| `projects/<slug>/tender/` | you | `pipeline/run.py` |
| `projects/<slug>/estimate/` (the firm's offer) | you | no code: the answer key in `eval/keys/` is made from it |
| `eval/jobs.json`, `eval/baseline.json`, `eval/misses.json` | you | `eval/scorecard.py` |
| `eval/keys/<slug>.json` (answer keys) | you | `eval/scorecard.py`, `eval/label.py` |
| `eval/labels/<slug>/<run_id>.json`, `<run_id>.asked.json` | `eval/label.py` | `eval/scorecard.py` |
| `MANIFEST.json` | you | the answer-key guard in `pipeline/run.py` (`--keys`) |
| `.env` with `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION=eu` | you | `pipeline/read.py`, for each variable not set in the environment |
| `runs/<slug>/<run_id>/`, `runs/spend.jsonl` | `pipeline/run.py` (`--runs`) | `api/serve.py` (`--runs`), `eval/scorecard.py` |
| `state/estim.db` | `api/serve.py` (`--state`) | `api/serve.py` |

The flags in brackets point at another folder. Without `MANIFEST.json` the guard says in one line that it had
nothing to check, and the run goes on.

## Boundary

The run folder is the only thing `pipeline/` and `api/` share. No file under `api/` imports `pipeline`, and no file
under `pipeline/` imports `api`; `tests/test_boundary.py` fails otherwise.

The result format is defined once, in `app/src/types/bundle.ts`. The reading prompt sends that file to the model,
and `eval/typecheck.py` checks bundles against it with the app's `tsc`.

## Check

Every pull request runs `.github/workflows/check.yml` with no private data and no Google login. The same commands,
locally:

```
.venv/bin/ruff check . && .venv/bin/pyright
.venv/bin/python -I -m pytest -q -p no:cacheprovider tests
cd app && bun run typecheck && bun run lint && bun run test && bun run validate && bun run e2e:live
```

The check also scans every commit of the pull request for secrets.

No regular expression or word list may decide what tender text means. `tests/test_patterns.py` fails on any pattern
in `pipeline/` or `app/src` that is not in `tests/patterns.toml`, and on any entry there that matches nothing. Each
entry is format (it reads layout or format) or debt (it decides meaning today and names what removes it).

`main` is protected on GitHub: it changes only through a pull request whose check is green.

The Python tests build their own invented tenders. `e2e:live` starts its own API on the invented runs in
`app/e2e-live/runs`.

## Evaluate

```
.venv/bin/python -I eval/scorecard.py --check
.venv/bin/python -I eval/label.py <slug>
.venv/bin/python -I eval/typecheck.py ~/estim-os-data/runs/<slug>/<run_id>/bundle.json
.venv/bin/python -I eval/signoffs.py [<slug> [<run_id>]]
```

`eval/signoffs.py` counts the estimator's sign-offs on the requirement list from `$ESTIM_DATA/state/estim.db`: for
each run with one, by the kind of row, the rows on the list, the rows signed and the rows marked "Stämmer inte". It
prints counts and no tender text.

`eval/scorecard.py` prints one table over the latest run of each test tender. The test tenders, the baseline, the
known misses and the answer keys are data, so they live in `$ESTIM_DATA/eval/` and not in this repository. Only
`eval/` reads them.

For each tender it prints the entries of the list of what the tender asks, how many a post takes, how many the reading
set aside with a reason, and how many are open: work or material that no post takes and nothing set aside.

The same tender read twice gives another result, so the table also compares the newest three finished runs of each
tender: how many printed lines the entries of all of them cite, of those the entries of any of them cite, and the
lowest and highest posts and hours. With one run these rows say `1 run`. They are not compared with the baseline.

For each known miss the scorecard says whether a quote of the result covers its place (cited), only the quote of an
open entry covers it (open), or neither (silent). For a tender with an answer key, made by hand from the firm's offer,
it counts the offer's rows that the result has and lacks, and the rows whose count differs from the posts that cover
them. Counts are compared only when the row and every such post are counted in pieces (`st`); other rows, lengths
among them, are counted as not comparable. Rows given the same posts agree when their sum equals the posts' sum;
otherwise each row agrees when its count equals that sum or the quantity of every one of the posts. Rows the key
marks `"overhead": true`, the firm's general cost such as its total labour, travel or fixing material, have no post in
a result: they are counted apart and left out of the rest. Matching rows with posts takes judgement, so
`eval/label.py` asks a fresh Claude Code session twice and stores both answers for the run, with a hash of the rows
and posts it sent; the scorecard counts a row as lacking only when both say so.

A post with quotes builds on the tender, and one without is the model's own addition. Whether the quotes ask for the
work, or only mention something near it, also takes judgement: `eval/label.py` sends each post with quotes, every quote
with the sentence it sits in, and asks the same way. The scorecard counts the posts both trials call asked, not asked
(compared with the baseline), and the ones they disagree on. `eval/label.py <slug>` asks each question whose stored
answers are missing or made for other rows or posts, so one run of it brings a job up to date.

With `--check` it exits non-zero when a count is worse than in the baseline, when a test tender has no finished run,
or when a run has no labels, or labels made for other rows or posts; the failing line gives the command to run. It
needs the private data, so it runs on your machine and not in the check on the pull request.
