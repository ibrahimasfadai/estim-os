Vendored from the earlier engine repository (package `estim_os`) at commit eb31468a182070304633b29d64620332e820feaa (2026-12-10):

- `estim_os/docx_render/*.py` and `fonts/` (each font with its licence file), unchanged except imports.
- `estim_os/text/document.py` as `document.py`, unchanged.
- `glue.py`: `_pct` (estim_os/v2/bundle.py) and `word_pages` (estim_os/estimate/run.py), verbatim.

Import lines were rewritten from `estim_os.*` to `pipeline.docx_render.*`. Nothing else differs, so a newer
renderer from that repository can be re-copied the same way.
