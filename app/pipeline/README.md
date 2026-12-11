# Data pipeline

Turns the read-only tender folders into the static bundle under `public/b/<project>/` that the app
loads, plus the drop folders used in the demo. Every step is idempotent: it skips outputs that exist
unless `--force` is given. Steps run in parallel worker processes (`ESTIM_WORKERS`, default 5).

## Setup

```sh
PY="/Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-os/.venv/bin/python -I"
```

Requirements: Pillow (webp), pypdfium2, openpyxl, python-docx, poppler (`pdftotext`). No numpy.

Private configuration lives outside the repo in `$ESTIM_PRIVATE` (default `~/estim-demo-private/`):

| file | contents |
| --- | --- |
| `redact.<pid>.json` | redaction rules, date shifts, manual paint boxes, vector scrub regions |
| `terms.json` | deny list used by `check.py` |
| `cache/<pid>/<doc>.json` | cached text layers (pdftotext -bbox-layout) |
| `cache/ops/<pid>/<doc>.json` | log of every painted region, read by `contact.py` |

The repo never holds the original names. Source data is only read.

## Projects

`pipeline/projects/<pid>.json` is the document registry: `{id, root, docs: [{id, src, name, short,
group, view, pages, relevant}]}`. `view` is `page`, `deepzoom` (tiled E sheets) or `table` (xlsx).
Doc ids are stable; the app refers to them.

## Steps

Run from the repo root, in this order:

| # | command | output |
| --- | --- | --- |
| 1 | `$PY pipeline/engine/text.py [pids] [--all] [--force]` | `lines/<doc>.json` (LinesFile, anonymised, dates shifted) |
| 2 | `$PY pipeline/engine/render.py [pids] [--docs a,b] [--all] [--force]` | `pages/<doc>-<n>.webp` (1400 px q78; A-set 1240 px q70), `thumbs/` (180 px) |
| 3 | `$PY pipeline/engine/tiles.py [--docs a,b] [--force]` | `tiles/<doc>.dzi` + `_files/` (200 dpi, 512 px tiles, overlap 1, webp q70), 2400 px page image |
| 4 | `$PY pipeline/engine/symbols.py [--force]` | `sym/<doc>.json` (SymFile) for the Kolven E plan sheets |
| 5 | `$PY pipeline/engine/tables.py [pids] [--force]` | `tables/<doc>.json` (TableFile) |
| 6 | `$PY pipeline/engine/manifest.py` | `manifest.json` per project |
| 7 | `$PY pipeline/engine/check.py` | scans every published JSON/DZI for deny-list terms; must report 0 hits |
| 8 | `$PY pipeline/engine/dropfolders.py [pids] [--force] [--out DIR]` | `~/Desktop/estim-demo/<project>/` |
| 9 | `$PY pipeline/engine/contact.py [--out DIR]` | review contact sheets (scratchpad) |

`--all` in steps 1 and 2 includes non-relevant documents (the Kolven A-set). `preview.py` makes quick
grids of published pages for visual checks.

## Redaction model (`redact.py`)

* **Rules**: regexes over each text-layer line. Personal fields (names, phone numbers, e-mail,
  org.nr, addresses) are replaced by nothing and painted to the background. Company and place names
  get a replacement that is drawn in a matching sans font, sized from the ink height of the original
  and placed where the original word was. The same rules produce the LinesFile text, so search and the
  page image agree.
* **cut rules** (`"cut": true`) delete text by shifting the rest of the line's own pixels left, so the
  original font is kept (used for the Fågeln offer text).
* **dates**: applied after rules (Kolven tender date, Ekorren schedule +1 year, Fågeln due date).
* **boxes**: manual paint boxes (`%` or `pt`) for raster or outlined content, optionally with text.
* **logo_cell**: the cell under the label `BESTÄLLARE` in A-set title blocks is cleared.
* **paint_images / header-footer images**: raster logos in the header/footer band are painted.
* **scrub_paths**: vector artwork (facade signage) is deleted from the PDF page before rendering;
  facade cladding lines interrupted by it are redrawn.
* Rule lines crossing a painted region are restored, so table grids stay intact.

## Budgets

`public/b` is kept under ~200 MB and ~9000 files. Drop-folder PDFs are rebuilt from masked renders at
100 dpi (page size in points preserved), so no original text layer or metadata leaves the pipeline.
