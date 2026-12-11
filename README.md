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
| `eval/` | `scorecard.py`, `typecheck.py` |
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
| `projects/<slug>/estimate/` (answer keys) | you | `eval/scorecard.py` only |
| `eval/jobs.json`, `eval/baseline.json` | you | `eval/scorecard.py` |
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
.venv/bin/python -I eval/typecheck.py ~/estim-os-data/runs/<slug>/<run_id>/bundle.json
```

`eval/scorecard.py` prints one table over the latest run of each test tender. The list of test tenders and the
baseline are data, so they live in `$ESTIM_DATA/eval/` and not in this repository. For a tender with an offer it
compares the luminaire counts per designation with the firm's offer, which it parses when it runs. Only the
scorecard reads an answer key.

With `--check` it exits non-zero when a count is worse than in the baseline, or when a test tender has no finished
run. It needs the private data, so it runs on your machine and not in the check on the pull request.
