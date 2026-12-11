# pipeline

Reads one tender and writes one run folder. Code prepares the tender files. Gemini reads the whole tender and answers
in bounded pieces. Code verifies every quote and gives it a position on the page. Nothing here imports `api/`.

## Run a tender

From the repository root:

```
.venv/bin/python -I pipeline/run.py ~/estim-os-data/projects/<slug>/tender <slug>
.venv/bin/python -I pipeline/run.py ~/estim-os-data/projects/<slug>/tender <slug> --mask-amounts
```

Each command starts a new run in `$ESTIM_DATA/runs/<slug>/<run_id>/` (`--runs` sets another folder). To continue a
stopped run, or to rerun a finished one, repeat the same command with `--run-id <run_id>`. A step whose call record
exists is not asked again, so a finished run makes no model request and writes the same `bundle.json`. Add `--fresh`
to redo intake and ask every step again. The old records move to `calls-<time>/`.

`--mask-amounts` is for evaluation on a tender whose input document carries the firm's own prices.

The key is `GEMINI_API_KEY` from the environment or from `$ESTIM_DATA/.env` (never in git). Every request appends
its cost to `<runs>/spend.jsonl`. There is no cap by default; `--budget-usd` sets one.

## Steps

1. Guard. Before anything is read, `run.py` hashes every file in the folder and in its zips. If one matches a
   `role: "estimate"` entry in `$ESTIM_DATA/MANIFEST.json` (`--keys`), the run is refused. Without that file the
   guard says in one line that it had nothing to check, and the run goes on.
2. Intake (`intake.py`). Text, line boxes and an image per page. PDF lines come from the text layer, rotation
   applied. DOCX pages come from the vendored renderer (`docx_render/`, see `VENDORED.md`). If that renderer fails
   on a file, the text is stacked on plain pages and the manifest marks the doc `"approx": true`.
3. Read (`read.py`). Every request carries the instructions, the result format `app/src/types/bundle.ts` and the
   whole tender, in that order and byte for byte the same. The frame request also writes the outline, the list of
   every post as `{nr, sec, name}`, so the parallel section requests cannot both write the same work. The requests
   are the frame, then the posts of each section in parallel, then two review requests in parallel. An answer that
   ends with a finish reason other than `STOP`, or is not JSON, is kept in `calls/<nn>-<step>.incomplete.json` and
   stops the run.
4. Check (`check.py`). `resolve_quote` is a port of `resolveQuote` in `app/src/lib/refs.ts`. Each ref is resolved
   against this run's `b/lines/`. A quote found on another page of the same doc moves there. A ref that resolves
   nowhere is removed and listed in `report.json`. Its item stays. Hours are `q * t`, and a `%` post takes its rate
   of the hours before it. Then each page of `docs` gets its coverage: its line count, the lines a checked quote
   covers, the checked quotes by kind, and the requirement passages no quote touches. A passage is a sentence of up to
   6 printed lines, ended by a line that ends with `.`, `!` or `?`, that holds a word of `REQUIREMENT_WORDS`.
   Passages are compared across the run by their text, whitespace collapsed and case ignored. A text that a quote
   touches on any page is open on none. An open text is listed once, on the first page that prints it, with `also`,
   the number of other pages that print it, and the totals count each text once. A duplicate page names its original
   and counts nothing; its quotes count on the original. Nothing here fails a run.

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
| `report.json` | quotes verified, moved and dropped, items without a source, hours by level and section, wall seconds, USD, requests, and `coverage`: pages, lines, lines used, requirement passages and the open ones |

## Context caching

Gemini 4 models do not support explicit context caches. The API answers
`Explicit caching is not supported for models/gemini-4-neon.` The shared part of every request comes first and is
identical, so implicit caching can serve it. Each call record shows `usage.cached`, and cached tokens are priced
at the cached rate.
