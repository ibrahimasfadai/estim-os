# pipeline

Reads one tender and writes one run folder. Code prepares the tender files. Gemini reads the whole tender and answers
in bounded pieces. Code verifies every quote and gives it a position on the page. Nothing here imports `api/`.

## The reader

`read_tender(tender, run, direct)` in `run.py` is the only way in. It reads a tender folder and leaves the result in
the run folder `run`, whose last two names are the tender's id and the run's. `direct` is the connection to the model,
a `Direct` from `read.py`. The function takes no setting from the environment or the current folder. The same call again
goes on where a reading stopped and asks only for what the run folder lacks. The live site calls it in
`tools/managed_reader.py`. To work on the reader alone, start

```
.venv/bin/python -I tools/sandbox.py "tests/tender/Kv Granen" ~/sandbox/granen/first
.venv/bin/python -I tools/sandbox.py ~/sandbox/granen/first ~/sandbox/granen/second
```

The second line takes the intake of the first run and none of its answers, by `take_intake`. The stand-in for the model
in `ai_gateway/fake.py` has answers to that tender alone. To ask another model, call `read_tender` with your own
`Direct`: its `prepare` gives the answer to a request, as the gateway would.

Each finished result is built a second time from the stored answers (`second_build`). The sandbox stops on a file that
differs. The live site shows the estimate and names the file in the machine's log.

A step keeps its answer when the request it would send now, to the same model, is the one its call record holds.
Otherwise the step is asked again, and the record it replaces moves to `calls-<time>/`. A request carries the answers
of the steps it takes, so each step that takes a changed answer is asked again too. A record that no step uses any more
also moves aside, so the result is built from every record in `calls/`, and `report.json` lists those records by their
sha256.

`rebuild(run)` builds a finished run's result from its records alone and writes nothing. It refuses a run that
another reader made, a run without a result and one whose records changed since.

While it reads a run, the process holds the run's `lock` with its pid in it, and a second process on the same run waits
until the first ends. It writes an event to `events.jsonl` when a step starts, ends, is asked again or fails, and when
the invocation starts and ends.

### Asking the model

Every request goes through `direct`. On the live site that is the attempt's connection to the private service
(`api/README.md`). The model is Flash at low thinking, and at most eight requests run at once beside eight of advice.
Before the first request that costs money the reader checks the balance of the reading. A request starts when the most
it can cost has room within `limit_usd` beside what is spent and under way.

The reader never repeats a request by itself, as an error can hide an answer already paid for. An answer that is no
JSON or that our own check refuses is asked for once more. A second such answer stops the reading, but for the plan
(`frame`), a section (`posts-<k>`) and the conflicts (`reconcile`): the reading goes on without those, and `missing`
under `integrated` in `report.json` holds the step and the check's words. Without `reconcile` only its internal notes
are left out. The posts of a missing section stand outside the total as `EXT` with no unit, and so does a percentage of
such a post. No requirement is linked to a post without a unit, and the app and the Excel file count these posts.
Without a plan the result has its requirements and no posts. The uploader can continue a stopped reading, which checks
the stored answers again and then asks that step once more (`api/README.md`, Managed jobs).

An answer may be 65,536 tokens long, its thinking included, and one about a group of pages 24,576. A segment that ends
with the finish reason `CONTINUATION` carries a token, and the reader asks the same request again with it until the
answer ends or reaches the limit, then keeps the segments as one answer, their text joined and their tokens summed. A
group of several pages whose answer reaches the limit is asked again as two halves, `list-<n>-a` and `list-<n>-b`. An
answer that is not whole, or that the check refuses, is kept in `calls/<nnn>-<step>.incomplete.json`.

### Sources during a reading

After each group of pages the reader writes `preview.json`, the requirements and the suggested counts of that group
whose quotes stand on their lines, and draws the pages they cite. The app shows them while the reading goes on. A
row without a located quote is left out, and so is a count without one outside the lines of a drawing's `guide`. If the
reader supplies a source for a count and it fails verification, the count is left out. If none was supplied, the app
labels the other passages as material for the estimator to check. The preview adds no model request, and the
calculation does not use it.

## Measure a change

A stopped reading pays again for each step whose request is another than the one its record holds. So first see which
requests a change touches. Copy a finished run, under the same two last folder names, and let the sandbox go on in the
copy:

```
.venv/bin/python -I tools/sandbox.py <the copy> <the copy>
```

It names each step it asks and ends with `this invocation: <n> requests`, 0 when every request is the stored one. The
stand-in answers a changed step with the invented tender's answer or stops, so never do this in the run itself.
`tests/test_reader.py` holds the requests about the invented tender the same way, and fails when one changes.

What a new wording reads is judged on new readings of the test tenders. Put them in `$ESTIM_DATA/runs/<slug>/`, run
`eval/label.py <slug>` and then `eval/scorecard.py --check`, which must exit 0. Under its table it prints each step's
tokens, so what the change costs shows beside what it reads. Make a new reading of a test tender only when the user
says so.

## Steps

1. Guard, on a developer's machine. Before the sandbox reads a tender, it hashes every file in the folder and in its
   zips, unpacked as intake unpacks them into a folder that is deleted after. If one matches a `role: "estimate"` entry
   in `$ESTIM_DATA/MANIFEST.json`, it refuses the tender. Without that file it says in one line that it had nothing to
   check, and goes on. The live site has no such file and no guard.
2. Intake (`intake.py`). Text, line boxes and an image per page. Intake ends once it has the text, line boxes, labels
   and Tesseract lines of every page, the pictures the duplicate check compares (below) and `intake.json`. The other
   pictures of PDF pages are drawn later, those a group of pages cites when the group is done and the rest in the step
   `check`, before it builds the result. So every picture is there before `bundle.json` is, and a picture that cannot be
   drawn fails the run. A DOCX, a spreadsheet or a picture file is read whole, its pictures with it. A file whose PDF
   header starts within its first 1024 bytes is a PDF whatever its name.
   PDF lines come from the text layer, rotation applied. A note typed over a page (a
   FreeText annotation, the one kind a PDF shows as text on the page) adds each of its lines after the printed ones,
   over the note's box, to the lines and to the page text, but to no label index. The text of a mark of another kind,
   which the page does not show (a comment in a pop-up, a stamp's name, a CAD program's hidden copy of text it drew as
   lines), is not read. A PDF page that prints fewer than 20 characters (a scan), or fewer than one for every 100 vector
   paths it draws (text drawn as outlines under a short printed title), is drawn at 300 dpi and read by Tesseract on
   this machine (`tesserocr`, the Swedish model in `tessdata/`, see `VENDORED.md`). Its printed lines and notes stay;
   each read line that they do not cover by half is added after them, and the page is marked `"ocr": true`. A picture
   on which Tesseract finds nothing, such as the blank back of a scanned sheet, adds no line, and the reading goes on. `b/manifest.json` lists such pages
   under the doc's `ocr`, and the app says under a quote from one that its text is machine-read. DOCX pages come from
   the vendored renderer (`docx_render/`, see `VENDORED.md`). If that renderer fails on a file, the text is stacked on
   plain pages and the manifest marks the doc `"approx": true`. A spreadsheet (`.xlsx`, a workbook saved under the
   old `.xls` name, `.csv`) is drawn on plain pages: each sheet from a new page that starts with its name, then its
   rows with text, each cell as its address and the text Excel shows (`B3: Vägguttag`, a row too wide for the page
   goes on below). A formula shows the value Excel saved; a number shows as its format prints it (a date as
   YYYY-MM-DD, `12,5%`, `48 500 kr`); a hidden sheet or row is read and says `(dolt)` or `(dold rad)`; an empty cell
   draws nothing. The model reads the page text and does not get the file. A file in the old binary Excel format is
   not read. An image file (`.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`) is one page: its picture, read by Tesseract as a
   scan is and marked `ocr`, its size from the resolution the file states (past A3 it is a drawing); each request
   carries the picture as intake drew it, beside the PDFs. A page is marked `duplicate_of` an earlier page when
   its text is the same and the two look the same drawn small: two drawings that share only their legend are two
   pages. The pictures of PDF pages that share their text are drawn before that check.
   A zip is unpacked a file at a time, and a file of it that would land outside the zip's folder is left out.
   A file of another kind, one that does not open (a broken PDF, DOCX, XLSX, CSV, picture or zip), a file of a zip
   that does not unpack, a zip that holds no file, or one that would take the tender's zips past 4 GiB unpacked, is
   `unread` with `why`, and the rest is read. Last, intake writes the file check, `files.json`, before any model
   request. Intake keeps what it made of each file as soon as that file is read, of a PDF once its lines are written,
   so an intake that is cut, as when its process is killed, reads only the files left when the run is continued, and
   draws only the pictures that are missing.
3. Read (`integrated.py`). First code gives each printed line of a page a number, so an answer names a source by its
   page, its lines and a quote of them. The steps are:

   - `list-<n>`: what the tender asks, before any calculation exists. Code cuts each document, in intake's order, into
     near-equal runs of at most 7 pages (`LIST_PAGES`), as few as that allows: a document of 26 pages is 1–7, 8–14,
     15–21 and 22–26. Documents of one page share a request. Each request carries the numbered text of its pages and
     their PDFs or pictures. A PDF whose every page is shown goes whole; one of which only some are goes as a PDF of
     those pages, cut once and kept in `cuts/`. The instructions differ for plain text and for drawings, scans and
     pictures (`fast_extract.py`). Each row is one obligation with a quote and a kind from a fixed list (`arbete`,
     `material`, `villkor`, `huvudentreprenör` for the main contractor when that is another party, `annans`,
     `produktdata`, `ritningsnot`). The answer also says what each document is, sums up each page, says whether it holds
     a form, and gives the counts its pages state.
   - `form-<n>`: the fields of a tender form, one request for each document with a form page, as soon as every page of
     it is listed. Each field has its heading, its label and a quote of the label, its kind (`price`, `pct`, `number`,
     `text`) and an answer with a quote when the tender itself states what goes in the field. On a table each cell to
     fill in is a field. On a row of several such cells, a cell's label is its row's and its column's, and it quotes
     both, the row first.
   - `advice`: questions to a decision model (`decisions.py`), many in one request. Is a row work or material to price?
     Do two rows ask the same? Code picks the pairs by their words and by shared sources. The answers are advice to the
     plan, never decisions. Code numbers the rows K1, K2 ... and every row keeps its own id.
   - `frame`: the plan. It sees the checked rows, counts and page summaries, and no page. It writes the outline, the
     list of every post as `{nr, sec, name, krav}` where `krav` names the rows the post takes, so the sections, asked
     side by side, cannot both write the same work. It also writes `aside`, `{id, why}` for each row of work or material
     that no post takes, a table `shared` of the figures more than one section uses or a post would otherwise guess,
     each with its level, sources and posts, `pages`, the extra pages of each section, and `tallyPlan`, the posts each
     count is proposed for.
   - `posts-<k>`: the posts, the purchases and the counts of one section, each section on its own. The request carries
     the plan, the rows its posts take, the counts proposed for them and the pages: the plan's for the section and for
     every section, those its rows and tables quote, and the original of each copy among them. A post gets a quantity
     and a time per unit. A count has its number or `null`, how it was had, `src` for the line that states that number
     (`null` for a count made on a drawing, worked out, assumed, or given two numbers), the posts that rest on it, and
     `guide` for the line where the tender says the drawing the count was taken from is only a guide.
   - `review`: the flags and the checklist, from the plan and the checked rows, beside the sections.
   - `reconcile`: only when code finds a conflict in the finished calculation, as two counts of one thing (`closing.py`).
     It writes one note for each conflict and changes no post.

4. Check (`check.py`). First code builds its own label index, `b/labels.json` (`intake.labels`): on each page of A3
   or larger, every short text run with a letter and a digit and where it stands, but the rows of a legend. A legend
   row is a label written along its line whose next run on the line is explaining text, no label and at least 9
   characters, in a column of two or more such rows whose labels and texts start at the same place. On the school each
   sheet printed every motion sensor's label once more in its legend, and code counted one too many. A label printed
   over other text, as one sensor's label over a room name, is a run of more than one line, so code reads that run's
   own line from its characters and keeps it where it stands when the whole line is a label, does not run on into a
   letter or digit, and each of its characters shows when the page is drawn. It reads the PDFs again, so a continued
   run gets the index of the code that builds its result; the request is made from `intake.json`, which lists every
   label of each page larger than A3, its legend's too, and each label printed over other text read the same way. An
   intake older than that lists none printed over other text, and a run keeps the list its own intake wrote. Building
   a result reads each tender PDF again at the path `intake.json` holds, and a run whose PDF is no longer
   there is refused (`missing`) before anything is asked.
   Then code finds the drawing pages that show one part of a floor, `b/overlaps.json` (`overlaps`): for each such
   page, the earlier page and the places of the labels that stand on both. That comes from where identical labels
   stand, never from a title. Each pair of identical labels, one on each page, gives a move of one page onto the
   other, no turn and no scale. Two pages overlap at a move that is not zero, lands places of two different labels
   each on the same label within 0.2 % of the long side, lands every place in the area both then cover, and leaves
   some place of either page on nothing, where neither page overlaps another page so. A move of zero lands what two
   sheets print at the same place, as a title block or a legend: on another tender a ground floor and an upper floor
   shared only their legend. On the school the two parts of one house both print a luminaire and a sensor; on the 32
   tenders on disk 3 pairs overlap, each two parts of one floor. The overlap changes only code's count, and so the
   marks and the counts table's `drawn` that rest on it.
   `resolve_quote` is a port of `resolveQuote` in `app/src/lib/refs.ts`. Each ref is resolved against this run's
   `b/lines/`, and its quote must start and end on the lines it names on its page. A quote of masked text matches with
   each `[belopp maskerat]` read as the amount printed in its place, and is kept as printed. A quote of a word broken over two lines of a PDF, which the page text writes with U+FFFE for
   the hyphen, is kept with the word joined. A ref that resolves nowhere is removed and listed in `report.json`. Its
   item stays. The reader checks each answer's quotes the same way as it comes, and `report.json` lists what that removed
   too, its item the request's step. A kept ref loses the `label` the model wrote on it, so the app names it by its
   document and page: on the test tenders 391 of 1,665 such labels named the document by the reading's code, as
   "D4 s. 3". The project's
   status is code's, "Under kalkyl", as the tender holds none. Hours are `q * t`. A `%` post takes its rate of the hours of
   the sections and posts it names, after all other posts and in the plan's order, so it can stand above the posts it is
   a percentage of. The app and the API follow the same order. Then each page of `docs` gets its coverage: its
   line count, the lines a checked quote covers, and the checked quotes by kind. A duplicate page
   names its original and counts nothing; its quotes count on the original. Last, the entries are joined with the posts
   by id: an entry that the outline row of a post names is taken (`kalkyl`, with those posts), one that no post takes
   and the frame set aside keeps the reason as `why` (`ej`), one of work or material with neither is open (`fraga`, no
   posts), another party's is `ej` and the rest `info`. The form's fields become `anbud.sections`, one per heading: a
   field keeps its checked label quote as `src` and is dropped without one. Only a number that a checked quote of the
   answer prints fills a field (`readonly`, `value`, `valueSrc`). Prices and percentages are the bidder's offer, and a
   text can be a choice the bidder has not made, so every other field is the estimator's to fill. A product keeps its E-nummer (`enr`) only when its digits stand in a checked quote of the
   product; `report.json` lists the ones dropped. The counts become the first table, `counts`, each row marked:
   unknown (`SM`) without a number; the reading's own (`A`) where code counts the drawing labels its quotes name, with
   its label index, and gets another number, which the row shows in a column `drawn`; otherwise stated
   (`B`) when its `src` checked and prints the number in digits, counted (`R`) when code gets its number, and `A`, for the client or the site visit to
   confirm. A quote names labels when each of its words is a label of its page. Each label that a quote of the count
   names alone is counted on every page where a quote of the count names labels: on the school a line of two
   luminaires quoted one on four sheets and the other on a fifth, and each stands on sheets quoted for the other. A
   label that no quote names alone is not counted, as one of another kind in a row of four luminaires on the school. A
   drawing page where no quote names labels, as one quoted for a note, leaves the count without code's number. Over
   two pages that overlap, a label counted on both counts the places they share once. `eval/scorecard.py` counts a
   post's quantity by the same rule, with the run's `b/labels.json` and `b/overlaps.json`. A `src` of `null` is
   removed and not counted as dropped. Then no post shows a surer mark than holds for its number: a post
   at `B` or `R` becomes `A` where code counts the labels its `qtyRefs` name and gets another number, where it is `R`
   and code has no count, where it is `B` and no quote of it prints the number, and where a count at `A` names it and
   holds its number.
   A post where code gets another number also gets a flag of kind `motstrid`, `count-<nr>`, that names it
   and both counts and carries its `qtyRefs`: it says that the two differ, not which is right. A product at `R`
   becomes `A` where a post it names is `A` or `SM`; one that names no post, and a row of the reading's own tables at
   `R` that prints a number, stay `R` only when code's count of the labels their own refs name is the product's quantity
   or every one of the row's numbers. At `B` a quote of their own must print those numbers. The hours are counted after.
   A count taken from a drawing, one with a number that quotes a drawing page and whose `src` did not check, is a guide
   count when its `guide` checked, and so is each post it names; its mark stays. On the school the frame description says the plans are a guide and the contractor
   verifies and adapts, and the sensor counts read as counted. Such a count can move either way, and
   `b/guides.json` keeps the tender's line for it and its posts. Nothing here fails a run.

   Last comes the table `drawing-counts` (`drawings.py`): how many of a post's things the drawings print. A row is one label of one post, with one source for each sheet and in it a ring, `r`, for each place. The
   labels are those in the `code` of the post's purchase rows, looked up in `b/labels.json` without the rows of a table
   or a legend. A row with another code, as a product code, has the labels its quotes name, and a post whose rows give
   none has those of its `name`. A post with labels also has those its own text names that no purchase row and no other
   post has. A label printed once on each of several sheets counts once, when no more are bought. A post has rows only
   when the drawings print at least as many as it says and no other post has one of its labels. `lvl` is `R` when the
   pieces of its purchase rows bear the drawings out, and then the app's button takes their number; it is `A` when the
   button keeps the post's own, as when only its `name` gives the labels or a row's quotes name several and the post's
   text not all of them. A sheet of the post's section that was read from its picture and not counted has a row without
   a label. The table changes no post and no hour.

## The reader's other checks

- Each extracted requirement carries its own references. A located quote still needs a check that it
  supports the requirement in context. At a break between ordinary text groups the next group can see
  a short, checked excerpt from the preceding page. A continuation must cite the first page of the new
  group too. The excerpt cannot supply a count.
- A checked table row can accompany a requirement and its linked estimate lines as `rowContext`. The app
  shows the original quotation separately. Adjacent specifications alone cannot establish supply scope.
  On drawings, the reader sees pairs of nearby labels with their positions. The quantity index counts
  coincident copies of the same printed mark once and keeps recognized legend entries separate.
- The reader can name a section as its posts are numbered (`01` beside `1.1`) and take off a purchase's link to
  anything but a sourced material requirement of its own posts. It checks the complete result again and records the
  change in `integrated.corrections`. The original answer stays bound to its receipt.
- A requirement that the plan puts on a post and also sets aside stays on the post alone. A percentage field that names
  no section and no post is taken off a post whose unit is not a percentage. A post holds the requirements that the plan
  gave it, whatever its own answer lists. A range that is of another figure than the post's quantity or does not hold it,
  often a range of its hours, becomes the quantity alone and keeps its explanation. A post without a quantity gets no
  range, and the explanation becomes its `basis` if it has none. The result mentions none of these changes.
- A requirement can hold for several posts. When it is work or material, a note under Frågor och risker names the
  posts and says that it may be counted twice. A purchase that lost a link gets a note there too.
- `integrated.tally_plan` traces observations by their one-based position in the planner input. Routing a
  count to a section or proposing a reason to set it aside gives no credit for delivery by itself.
- The quantity register also shows observations without a post. The parallel review receives the sourced
  counts without the planner's reasons. Treating a printed area or volume as background requires agreement
  on the exact heading and use, separate explanations and checks for overlapping pricing evidence. Review
  those decisions against the sources. A disputed or incomplete observation stays open.
- `qualityReview.calculations` links the proposed quantity to its contributing count rows. For example,
  three in one room and five in another give eight. A matching schedule covering both rooms checks that
  total without increasing it. The check requires complete stated quantities, compatible work and units,
  distinct locations and exact sources. A proposed nine stays open with a difference of one. Incomplete
  evidence leaves the sum blank. The estimator can review the linked counts in either case.
  A quantity that the reading marks as stated is no sum when each count linked to its post holds that number, as
  when two documents both say 14. Its own quote then decides its mark. The sum decides when two counts are to be
  added, or when a count planned for the post is left out.
- A purchase names the material requirements it covers in `materialIds`. Check `integrated.closing.missing_materials`
  for gaps. These links alone cannot verify the article, amount or responsibility for supply. For a purchase
  on a grouped post, open the supply question beside the quantity to compare the purchase and installation
  sources. A stated amount can still refer to material supplied by someone else.
- `qualityReview` in the bundle identifies work needing a decision and counts unresolved observations and
  undocumented assumptions at reading time. Editing the estimate leaves this original record intact.

### Excel forms

For an Excel form, `workbook.py` verifies the intake hash and supplies the worksheet layout only to that form's
request. The numbered text keeps the label sources. Intake masks a workbook's numeric formula results,
numeric percentages, currency-formatted numbers and amounts marked kr or SEK in the same cell. Ordinary bare
numbers can still be visible, including when a different cell holds the currency. A numeric formula can also
represent a quantity, so review calculated cells against the original. Matching quotes stay masked through
follow-up requests and quantity checks. The final check restores the printed amounts for the local bundle.
Text fields stay editable because a printed option alone cannot establish the bidder's choice. A numeric
answer can be locked only with a supporting quotation.

A run whose intake indexed a workbook before version 4 is refused, as that index can miss prices whose currency is
printed by the row or column format. Its finished result can still be rebuilt.
The answer cell has a separate address such as `2!C7`, counting hidden sheets. Repeated labels can have distinct
answer cells. Invalid destinations get one retry. The saved request and `integrated.forms` preserve the layout
for replay and for reviewing hidden inputs and controls. A valid address alone cannot establish that the bid
requires an answer there.

An Excel checkbox without a linked cell can appear as an internal question for the estimator. Its label must
match one complete, fixed cell and identify the control uniquely. The reader rejects fragments of wrapped
labels, even when a line starts with a cell address. Intake records complete cell addresses locally in
`whole_cells`. To verify a checkbox in an older reading without that index, replay needs the original
workbook and checks its hash and printed lines. Ordinary addressed fields still replay without the workbook.
The reader also compares the form with its worksheet layout. It brings overlooked unlinked checkboxes
and hidden input candidates to the estimator's attention as internal questions. A source must identify a
whole fixed label unambiguously. These checks do not select an option or add an answer cell.

### The records of a reading

`operations.py` records answers in `calls/`. Each saved answer, including an incomplete one, lists its
`attempt_ids` in order. The run's `attempts.jsonl` links starts, ends and waits by `id`, with the invocation,
step, answer retry and continuation segment, and the balance before the first request and after the last.
A refused continuation preserves the earlier segments and stops the run. `report.json` includes the page,
field and row inventories, advice, open work and attempt totals under `integrated`. A row assigned to a post
can still lack a quantity. Check `missing_quantities` for post numbers and `unresolved` for work or materials
without a quantified in-scope post or an explicit reason for setting them aside. Token totals cover known usage.
The gateway holds the bill.

## Run folder

| Path | Content |
| --- | --- |
| `run.json` | slug, settings, creation time (the bundle's `meta.addedAt`), one entry per invocation |
| `lock` | held by the process that reads the run, with its pid in it |
| `events.jsonl` | one line per event as it happens, `{at, step, event}`: `start`, `end`, `wait` with `why`, or `fail` with `why`, for the steps `intake`, each model step that is asked (see Steps; `advice` is one step for all its requests) and `check`; and for the step `run`, a `start` and an `end` with `outcome` (`done`, `stopped`, `refused`, `failed` or `cancelled`) and, but when done or cancelled, `why`. A step whose answer is kept writes none. `why` is English for a person; beside it `reason` names it in one word for an app (see Reasons). The `end` of a model step has `found`, the length of each list in the answer it passes on by the answer's key, as `{"krav": 112, "sidor": 26}` or `{"sections": 6, "tables": 2, "fill": 8, "outline": 41, "aside": 5}`, and `dropped`, how many quotes code removed from it; the `start` and `end` of `posts-<k>` have `section`, the name the frame gave that section. An event written before these were added has neither |
| `files.json` | the file check, per file `name`, `bytes`, `kind` (`pdf`, `docx`, `xlsx`, `csv`, `image`, `duplicate` or `unread`), `pages`, `duplicate_of` (the name of the file it repeats byte for byte), when unread, `why` and `reason`, `ocr_drawings`, how many of its drawing pages intake read from the picture with no label in their text layer, and `ocr_empty`, how many of its pages intake read from the picture and found no text on, each when there are any |
| `intake/<doc>.json` | while intake is unfinished: what it made of each file it has read, the file's `sha256` and its `pages` and `approx`, or `why` it does not open; a file whose bytes differ is read again. Removed once `intake.json` is written |
| `intake.json` | files with `id` (`D1`...), `name`, `sha256`, `kind`, `why` when unread, and per page `w`, `h`, `text`, `ocr`, `duplicate_of`, `drawing`, `labels` |
| `b/lines/<doc>.json` | `LinesFile`: per page, `[x, y, w, h, text]` in percent |
| `b/manifest.json` | `Manifest` |
| `b/labels.json` | code's label index, `{doc: {page: {label: [[x, y], ...]}}}`, each page of A3 or larger without its legend's rows (see Check); the check and the scorecard count with it |
| `b/overlaps.json` | the drawing pages that show one part of a floor with an earlier page, `{doc: {page: {d, p, at: {label: [[x, y], ...]}}}}`, by code's label index (see Check); a count over both pages counts the places in `at` once, in the check and the scorecard. A result built before it counted every place of each page |
| `b/guides.json` | the guide counts and the posts that rest on them, `{counts: {row id of the counts table: guide}, posts: {post nr: [guide, ...]}}`, each guide the checked line where the tender says the drawing the count was taken from is only a guide (see Check); the scorecard reads it. A result built before it shows none |
| `b/files.json` | the file check again, written with the result just before `bundle.json`. The app takes the files a result did not read only from it, so a result built before it, which names them itself in `unrendered`, shows what it showed until it is built again. In an `intake.json` made before the file check kept `why`, a file is unread only for its kind, and its reason is the kind's |
| `b/pages/<doc>-<n>.webp`, `b/thumbs/<doc>-<n>.webp` | page images, 1400 px wide (drawings 4000 px on the long side), thumbs 180 px wide |
| `cuts/<doc>-<key>.pdf` | a PDF of the chosen pages of a tender PDF, `key` from the PDF's sha256 and the pages; made once, so a continued run names the same file |
| `attempts.jsonl` | the start and the end of each request, and the balance (see The records of a reading) |
| `splits/<step>.json` | names the incomplete answer of a group that was asked again as two halves, by its sha256 |
| `preview.json` | the checked sources of the last group of pages while the reading goes on (see Sources during a reading) |
| `calls/<nnn>-<step>.incomplete.json` | an answer that was not whole, as a record holds one: paid for, and not used |
| `calls/<nnn>-<step>.json` | one answer of the model, `<nnn>` the step's number in seven digits so the names sort in the order of the steps: step, model, the model version that answered, thinking level, seconds, finish reason, the segments it came in, token usage summed over them, the answer text, and the request as sent, each PDF and picture given by its sha256 |
| `bundle.json` | `ProjectBundle` with `meta.id` = slug |
| `sources.json` | each source the result cites, with its place on the page and the sha256 of the page's picture, whether the evidence is `complete`, and else the posts without a quantity |
| `report.json` | quotes verified, moved and dropped, items without a source, hours by level and section, wall seconds, requests, `calls` (the sha256 of each record the result was built from), `tokens` (input, cached input, output and the thinking within it, summed over those records), `coverage` (pages, lines, lines used), `requirements` (entries, taken, set aside, open, ids the outline named that no entry has, entries by kind), `enr` (E-nummer kept, and those dropped), `form` (fields, filled, dropped), `counts` (stated, counted, worked out, unknown), `integrated` (see The records of a reading) and, when a step was asked again after an answer that was not whole, `asked_again`: each such answer in `calls/`, its step, finish reason, seconds and tokens, which `tokens` does not count |

## Reasons

An app tells the estimator why in its own words from `reason`, never from the English `why`.

| Where | `reason` |
| --- | --- |
| an unread file in `files.json`, `b/files.json` and `intake.json` | `zip` (it cannot be unpacked), `zip-empty` (it holds no file), `zip-large` (the tender's zips would unpack to more than an upload may hold, 4 GiB), `xls` (the old binary Excel format), `dwg` (a DWG drawing), `type` (another kind intake does not read, or no extension), `broken` (it does not open, or as a file of a zip it does not unpack) |
| a `wait` | `retry` (the answer is no JSON or our own check refused it) |
| a `fail`, and the run's `end` when `stopped` | `gateway` (the gateway refused, or the reading's balance is spent or cannot be read), `too-large` (a request is larger than the gateway takes), `request` (the answer is not one the reader can read), `cut` (an answer reached its limit), `incomplete` (an answer ended for another reason, or was refused twice), `record` (a stored answer does not fit its step), `setting` (the model has no price) |
| the run's `end` when `refused` | `settings` (another reader made the run, or its intake lacks what this one needs of a spreadsheet), `missing` (a PDF is no longer at the path `intake.json` holds) |

A run that `failed` stopped on an error in the code and has no `reason`.
