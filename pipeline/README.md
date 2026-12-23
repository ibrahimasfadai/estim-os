# pipeline

Reads one tender and writes one run folder. Code prepares the tender files. Gemini reads the whole tender and answers
in bounded pieces. Code verifies every quote and gives it a position on the page. Nothing here imports `api/`.

## The live reader

`read_tender(tender, run, direct)` in `run.py` reads a tender folder with the reader the live site uses and leaves the
result in the run folder `run`, whose last two names are the tender's id and the run's. `direct` is the connection to
the model, a `Direct` from `read.py`. The function takes no setting from the environment or the current folder. The
same call again goes on where a reading stopped and asks only for what the run folder lacks. The live site calls it in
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

## Run a tender

From the repository root:

```
.venv/bin/python -I pipeline/run.py ~/estim-os-data/projects/<slug>/tender <slug>
.venv/bin/python -I pipeline/run.py ~/estim-os-data/projects/<slug>/tender <slug> --mask-amounts
```

Each command starts a new run in `$ESTIM_DATA/runs/<slug>/<run_id>/` (`--runs` sets another folder). To continue a
stopped run, or to rerun a finished one, repeat the same command with `--run-id <run_id>`. A step keeps its answer when
the request it would send now, to the same model, is the one its call record holds. Otherwise the step is asked again,
and the record it replaces moves to `calls-<time>/`. The model and the thinking level stay the run's, because
`--run-id` and `--from` refuse other flags, unless a step names its own. A request carries the answers of the steps
it takes, so each step that takes a changed answer is asked again too. A finished run with unchanged code makes no
model request, except for a step it lacks, and writes the same `bundle.json`. A record that no step uses any more also
moves aside, so the result is built from every record in `calls/`, and `report.json` lists those records by their
sha256. Add `--fresh` to redo intake and ask every step again.
The old records move to `calls-<time>/`.

Four flags work on a stored run:

- `--from <run folder>` starts the run as a copy of the stored one, in `--runs`, and continues it. The source is not
  changed.
- `--stored` with `--from` or `--run-id` checks the records and rebuilds a finished result in memory using the run's
  saved settings. It makes no request and writes nothing.
- `--plan` prints each step that a continued run would ask, the first part of its request that differs from the
  stored one, and each later step that takes its answer. It asks nothing and writes nothing. With `--from`, it reads the
  source.
- `--only <step>` asks that one step when its request differs, keeps the new answer in `calls/`, moves the old record
  aside, and stops. The other records, `bundle.json` and `report.json` stay as they were, so `eval/scorecard.py` does
  not judge the run until it is continued.

For an older estimate, use `--stored` to check the saved result without spending. Before continuing it live,
use `--plan`. Earlier readings asked separately for requirements, terms and the form. A live continuation
uses the current requests and can ask for the entire reading again even when the tender is unchanged.
Use `--from` with a new run ID to keep the original estimate and its edits.

`--mask-amounts` is for evaluation on a tender whose input document carries the firm's own prices. It writes
`[belopp maskerat]` for each amount in kronor in the text the model reads. The model also gets each PDF, whole or as
its chosen pages, so the flag hides only the amounts of a DOCX or a spreadsheet.

Gemini is reached through the AI gateway (`ai_gateway/README.md`) at `AI_GATEWAY_URL` with the token `AI_GATEWAY_TOKEN`,
each from the environment or from `$ESTIM_DATA/.env` (never in git). The gateway uses the `eu` location by default.
In an integrated reading only, a text embedding can retry in `global` after an EU 404. Treat the
[Decisions preview](https://docs.cloud.google.com/gemini/platform/models/capabilities/decisions/developer-guide)
as having no EU data residency guarantee.
Each request names its run and step in the headers `X-Run` and `X-Step`. The AI
gateway's own refusal, a 429 with the header `X-AI-Gateway`, stops the run at once with its words, and `--run-id`
continues it later. So does Google's refusal of the AI gateway's account or its permission, which the AI gateway passes
on: a 401 or 403 that carries Google's error object, JSON with `error`; the AI gateway's own 401 is plain text. The
words of Google's answer decide nothing. Its plain 429 with `Retry-After` says that requests under way hold the room:
the request waits that long and asks again, four hours at most in all, without counting a try. A request waits 31
minutes for its answer, longer than Cloud Run lets the AI gateway take (`deploy/managed/infra/services.tf`), so
the reader never asks again while an answer is on its way. A request is tried 8 times. One that meets HTTP 429, a 5xx or
a network error waits before the next try, the delay Google's answer names or a doubling wait from 15 s to 300 s, about
18 minutes in all; a 401 after which the token changed tries again at once. When the tries are used up, the run stops on
the last failure.

The AI gateway counts what each request costs. An ordinary run keeps the token counts of each request.

While it reads a run, the process holds the run's `lock` with its pid in it, and a second process on the same run waits
until the first ends. It writes an event to `events.jsonl` when a step starts, ends, waits or fails, and when the
invocation ends; `--plan` writes none. SIGTERM, the API's cancel, ends the process at once with the event that it was
cancelled: requests under way are dropped, the folder is left as it is, and `--run-id` continues it.

### Sources during an ordinary reading

As each list finishes, the reader can publish work and material requirements whose quotations each match
one location on an acknowledged text page of that batch. The page count skips duplicates and pages that
still need visual inspection. A missing or ambiguous source withholds the row. The original answers continue to
calculation unchanged. Publication adds no model requests.

This preview skips masked runs, partial invocations and runs with a finished bundle. It withholds spreadsheet
and CSV sources and pages with detected price text. This filter cannot redact an image. With one intake
worker, the reader draws the scheduled group containing a cited page early so the source can open.

## Development reading

The normal reading uses the steps below. To try the whole reading in development, add `--integrated` or set
`ESTIM_INTEGRATED=1` for the process starting the reader, including the development API. Keep the same flags on
resume and for `--plan`. The integrated reader refuses `--mask-amounts` because numbered sources can reveal
printed text when rechecked. The reader records its model, thinking levels, experiment and form limit with the run.
`--form-limit` sets the reply form's output limit in tokens, 65,536 by default.

Before any live request the reader checks that the authenticated `GET /name` identifies `ai-gateway-dev` and that
`GET /experiment/reading-200-v1` reports the expected shared limit ($10 for the original integrated reader,
$15.50 for the fast development reader). Every generation, embedding and decision request
carries `X-Experiment: reading-200-v1`. The gateway counts reservations and settled charges across runs. Four
generations can run at once, alongside up to eight advice requests. A temporary hold can wait up to 180 seconds
per try. A gateway refusal stops pending requests. Neither a missing budget check nor a refusal changes the model
or switches to a normal reading.

`integrated.py` groups up to seven pages, packing single-page files together. Each group gets numbered text,
images where available and a response schema. Hydrogen reads the groups at low thinking and calculates at medium.
The reader checks page coverage and quotations before publishing a read-only preview or requesting advice.
After each group, the preview lists requirements and suggested counts from all completed groups in group order.
A count needs a located quote from `src` or `refs` outside the lines of a drawing's `guide`. Each occurrence
appears once per count. If the reader supplies a specific count source and it fails verification, the preview
withholds the number. If none was supplied, it labels the other passages as material for the estimator to check.
The check locates the passage and leaves the number for later verification.
The preview uses the existing replies and leaves them unchanged for calculation and replay.
Embeddings and grouped questions suggest related rows and work to price. Every row keeps its own ID.
The frame sees the originals, the checked source locations and the suggestions. Each section gets its selected
pages and shared figures, and returns posts, products and counts together. Contract review runs beside the sections.
An identified reply form gets its own request for the entire document. Conflicting counts or article units can
trigger a separate review. A possible double purchase keeps both products and asks the estimator to review them.
Internal questions about delivery, quantities and pricing stay out of proposed bid reservations and questions to
the customer. Only the final check writes the bundle.

### Fast development reader and quality checks

`--integrated --fast` selects Flash at low thinking with up to eight concurrent generation requests. The
development API can opt in with `ESTIM_INTEGRATED=1` and `ESTIM_FAST_READING=1`. Available reservations can
reduce concurrency. This path uses local similarity search and grouped advisory decisions. The planner
receives checked requirements, counts and page summaries. Sections still see the selected original pages.

Add `--quality` or set `ESTIM_QUALITY_READING=1` with fast mode to try the following changes. The saved
settings select the same checks during replay. Earlier results keep their original response schemas.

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

For an Excel form, `workbook.py` verifies the intake hash and supplies the worksheet layout only to that form's
request. The numbered text keeps the label sources. Integrated workbook intake masks numeric formula results,
numeric percentages, currency-formatted numbers and amounts marked kr or SEK in the same cell. Ordinary bare
numbers can still be visible, including when a different cell holds the currency. A numeric formula can also
represent a quantity, so review calculated cells against the original. Matching quotes stay masked through
follow-up requests and quantity checks. The final check restores the printed amounts for the local bundle.
Text fields stay editable because a printed option alone cannot establish the bidder's choice. A numeric
answer can be locked only with a supporting quotation.

Use fresh intake for any new integrated model request on a workbook indexed before version 4. Earlier
versions can miss prices whose currency is printed by the row or column format. Stored replay can still
read the old records.
The answer cell has a separate address such as `2!C7`, counting hidden sheets. Repeated labels can have distinct
answer cells. Invalid destinations get one retry. The saved request and `integrated.forms` preserve the layout
for replay and for reviewing hidden inputs and controls. A valid address alone cannot establish that the bid
requires an answer there. PDF and CSV forms use the existing label and occurrence instructions.

An Excel checkbox without a linked cell can appear as an internal question for the estimator. Its label must
match one complete, fixed cell and identify the control uniquely. The reader rejects fragments of wrapped
labels, even when a line starts with a cell address. Intake records complete cell addresses locally in
`whole_cells`. To verify a checkbox in an older reading without that index, replay needs the original
workbook and checks its hash and printed lines. Ordinary addressed fields still replay without the workbook.
Quality mode also compares the form with its worksheet layout. It brings overlooked unlinked checkboxes
and hidden input candidates to the estimator's attention as internal questions. A source must identify a
whole fixed label unambiguously. These checks do not select an option or add an answer cell.

`operations.py` records answers in `calls/`. Each saved answer, including an incomplete one, lists its HTTP
`attempt_ids` in order. The run's `attempts.jsonl` links starts, ends and waits by `id`, with the invocation,
step, answer retry, continuation segment and HTTP try. Each live invocation has its own budget snapshots.
A refused continuation preserves the earlier segments and stops the run. `report.json` includes the page,
field and row inventories, advice, open work and attempt totals under `integrated`. A row assigned to a post
can still lack a quantity. Check `missing_quantities` for post numbers and `unresolved` for work or materials
without a quantified in-scope post or an explicit reason for setting them aside. Token totals cover known usage.
The gateway holds the bill. A rejected answer with a known bill can be tried once more. A rejected answer
with an unreadable receipt stops the reading. Inspect the ledger and the outstanding holds before resuming.

When our own check rejects both answers to the plan (`frame`), to a section (`posts-<k>`) or to the conflicts
(`reconcile`), the reading goes on without it. `missing` under `integrated` holds the step and the check's words.
Without `reconcile` only its internal notes are left out. The posts of a missing
section stand outside the total as `EXT` with no unit, and so does a percentage of such a post. No requirement is
linked to a post without a unit, and the app and the Excel file count these posts. Without a plan the result has its
requirements and no posts. Every other step whose answer is rejected twice stops the reading. On the live site its
uploader can continue it, which checks the stored answers again and then asks that step once more (`api/README.md`,
Managed jobs).

Percentages are worked out after all other posts, in the plan's order, so one can stand above the posts it is a
percentage of. The app and the API follow the same order.

Each new integrated run starts with a `.replaceable` file. The API removes it before listing a finished run.
The reader protects finished runs without this file, including older results. Older API versions leave
the file in place. Use `--from` with a new run ID to change an estimate the app has served. This copies
the prior work and request history and keeps the original estimate and edits.
For an interrupted, unpublished run, continue with `--run-id` and the same settings.
An interrupted integrated copy needs its unchanged source. For copies
interrupted before this protection existed, start a new copy from the original run.
`--stored` checks a finished reading offline. Keep the saved requests,
PDF cuts, indexed lines and page images together for verification.

### Measure a whole reading offline

Use the candidate revision that wrote the run. Freeze the input manifest and commit before reading. Record
the upload start and end and the times the browser opens a highlighted preview source and a final source.
`eval/whole.py` describes the manifest and observation fields.

```sh
.venv/bin/python -I eval/whole.py <run> --manifest <manifest> --commit <sha> --observations <times> --per-request
```

One reading can show a miss. Provide three independent run directories to check repeatability. Measure the
scan separately with `--scan`. Missing proof leaves a check unknown. Compare the settled gateway charge with
the same usage at uncached rates. Inspect each retry and failed quote, including those from rejected answers.
Check the result against the original obligations and form destinations separately. The five evaluation jobs
use `eval/scorecard.py --require-fresh` for new readings and `--check` for historical comparisons.

## Measure a change

Measure a change to a request on stored readings. For each test tender in `$ESTIM_DATA/eval/jobs.json` that the change
can touch, use the job's tender, slug and args, the newest run in `$ESTIM_DATA/runs/<slug>/`, and a runs folder of your
own:

1. Run `pipeline/run.py <tender> <slug> <args> --from <newest run> --runs <your runs> --plan`. It names each step that
   the change asks again and the first part of its request that differs.
2. Run `pipeline/run.py <tender> <slug> <args> --from <newest run> --runs <your runs> --only <step>`. It copies the
   reading and asks that one step.
3. Run `eval/compare.py <the copy> <step>`. For each known miss of the tender, it says whether the old and the new
   answer quote the miss's line. For each answer, it says how many quotes fail the quote check.
4. Judge the wording. A wording is better when, on every test tender that the change can touch, the new answer loses
   no known miss, adds no failed quote, and gains the miss that the change is for. If it is not better, change the
   wording and start again at step 1.
5. Run `pipeline/run.py <tender> <slug> <args> --run-id <the copy's run id> --runs <your runs>`. It asks each later
   step that takes the new answer, once, and builds the result.
6. Run `eval/label.py <slug> --runs <your runs>`, then `eval/scorecard.py --check --runs <your runs>`. The check must
   exit 0. Under its table it prints each step's tokens, so what the change costs shows beside what it reads.

Make a whole new reading of a test tender only when the orchestrator says so.

## Steps

1. Guard. Before anything is read, `run.py` hashes every file in the folder and in its zips, unpacked as intake unpacks
   them into a folder that is deleted after. If one matches a `role: "estimate"` entry in `$ESTIM_DATA/MANIFEST.json`
   (`--keys`), the run is refused: its folder holds only its lock and its events, which end with the refusal. Without
   that file the guard says in one line that it had nothing to check, and the run goes on.
2. Intake (`intake.py`). Text, line boxes and an image per page. The pages of PDFs are read side by side in worker
   processes, one per processor thread of the machine (`ESTIM_INTAKE_WORKERS` sets another count, for a measurement),
   each taking 4 pages of a PDF at a time and opening the PDF itself: the text, line boxes, labels and Tesseract lines
   of every page. Intake ends once it has those, the pictures the duplicate check compares (below) and `intake.json`.
   The model steps start then, and the same workers draw the other pictures of PDF pages meanwhile; the step `check`
   waits for them before it builds the result, so every picture is there before `bundle.json` is, and a picture that
   cannot be drawn fails the run there. With one worker, as in the tests, `run.py` reads each PDF in its own process
   when intake keeps it, and draws a picture when the check waits for it. A DOCX, a spreadsheet or a picture file is
   read whole in intake's own process, its pictures with it. A cancel, which ends `run.py` at once, leaves no worker:
   each ends itself within 0.2 s of the process that started it. A run that stops or fails ends once its workers have
   drawn the pictures they were handed. An intake that fails cancels the text it handed the workers and they had
   not started, so the run ends without reading the pages left. A worker that dies ends the run with an error. A
   file whose PDF header starts within its first 1024 bytes is a PDF whatever its name.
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
   pages. The pictures of PDF pages that share their text are drawn before that check, the others while the model
   reads.
   A zip is unpacked a file at a time, and a file of it that would land outside the zip's folder is left out.
   A file of another kind, one that does not open (a broken PDF, DOCX, XLSX, CSV, picture or zip), a file of a zip
   that does not unpack, a zip that holds no file, or one that would take the tender's zips past 4 GiB unpacked, is
   `unread` with `why`, and the rest is read. Last, intake writes the file check, `files.json`, before any model
   request. Intake keeps what it made of each file as soon as that file is read, of a PDF once its lines are written,
   so an intake that is cut, as when its process is killed, reads only the files left when the run is continued. Each
   invocation of `run.py` draws the PDF pictures its run lacks, also when `intake.json` is there, so a run cut while
   they were drawn and then continued ends with every one, and draws none that is there. On 16 Dec 2026 two intake
   runs of the
   largest test tender, 576 files, were killed with the session that started them after 39 minutes and had kept
   nothing.
3. Read (`read.py`). The frame carries the instructions, the result format from `app/src/types/bundle.ts` and the
   whole tender in that order. It omits the fields the quality pass adds. The reader can also give a step its own
   instructions in place of the shared ones, and chosen pages instead of the whole tender: the text of
   some pages and the PDFs of some pages, or no part of the tender. A document is then shown with its chosen pages, and
   its header names them when they are not all. A PDF whose every page is chosen goes whole; one of which only some are
   goes as a PDF of those pages, cut once and kept in `cuts/`. A step can also name its own model, thinking level and
   answer limit: the frame, the posts and the closing requests ask `gemini-4-hydrogen` at high thinking for at most
   65,536 tokens, the counts at medium.
   The list of what the tender asks comes first, before any calculation exists. Code cuts each document, in intake's
   order, into near-equal runs of at most 7 pages (`LIST_PAGES`), as few as that allows: a document of 26 pages is
   1–7, 8–14, 15–21 and 22–26, and the tender of 402 pages makes 142 requests. They are asked side by side, at most 32
   at once (`LIST_AT_ONCE`), `list-1`, `list-2` ..., on `gemini-4-hydrogen` at thinking `low` for at most 24,576
   tokens (`LIST`), each with the text of its pages, no file, and instructions that name its pages and say that
   others read the rest. The reader keeps an older `minimal` list answer if its request and model are otherwise
   unchanged. A new or changed list request always uses `low`. Each answers one obligation per entry, each with a
   quote and a kind from a fixed list
   (`arbete`, `material`, `villkor`, `huvudentreprenör` for the main contractor when that is another party, `annans`,
   `produktdata`, `ritningsnot`), the contract terms among them as `villkor`: a term its page leaves open is a row
   that says so and quotes the sentence that leaves it open. It also says of each of its pages whether the page must
   be seen as a picture to be read right; a page it leaves out must be. As each answer arrives, code removes each
   quote that check finds on no page of its document and keeps the others as written; the record keeps the answer as
   given, and `report.json` counts and lists each quote removed so. No request merges the rows: the list is every
   request's rows in the requests' order, so one demand can be several rows, each with its own quotes. `listing`
   gives the list and the pages to be seen as a picture, which no later step uses yet.
   Code numbers the entries K1, K2 ... The frame request, given the list, writes the outline, the list of every post as
   `{nr, sec, name, krav}` where `krav` names the entries the post takes, so the parallel section requests cannot both
   write the same work, and rows that state the same demand go in the same post. It also writes `aside`, `{id, why}` for each entry of work or material that no post takes, a
   table `shared` in `tables` of the figures more than one section uses or a post would otherwise guess, each with its
   level, sources and posts, and `pages`, the pages of each section and the pages every section gets. Then the posts of
   each section in parallel, at most 16 at once, each post as the outline names it, with a quantity and a time per unit. A section's request
   carries the frame, the entries its posts take, the text and the PDFs of its pages. Its pages are the frame's for it
   and for every section, those its entries and the frame's tables quote, and the page each copy among them repeats. A
   page the tender does not have is left out, and check drops `pages` from the result. Then the closing requests side
   by side (`closing()`). Two review requests (flags; checklist and products) and a request for the counts the
   calculation rests on (`tallies`) each carry the calculation and no page or file of the tender. Their instructions
   say so, and that a quote in a ref must be one the calculation already holds, copied exactly. The counts are flats,
   premises, rooms of each kind, risers, stages, fixtures, sets of documents, each with its number or `null`, how it
   was had, `src` for the line that states that number in digits or in words (`null` for a count made on a drawing,
   worked out, assumed, or given two numbers), the posts that rest on it, and `guide` for the line where the tender
   says the drawing the count was taken from is only a guide (`null` when it says no such thing). Beside them, the
   pages go in piles of whole documents of at most 50 pages, a longer document cut every 50 pages, and a request
   `docs-<n>` per pile carries the text and the PDFs of its pages alone. It writes the documents (`docs`) with a
   summary of each page, so that no answer grows with the tender's pages: in the frame, the summaries of a 400-page
   tender were 62 % of an answer that reached the output limit. It also writes the fields of the tender form on its
   pages (`form`), `[]` when they hold none: each field with its heading, its label and a quote of the label, its kind
   (`price`, `pct`, `number`, `text`) and an answer with a quote when the tender itself states what goes in the field.
   On a table each cell to fill in is a field. On a row of several such cells, a cell's label is its row's and its
   column's, and it quotes both, the row first.
   The form's fields of every pile are joined in the tender's order, and check takes each page's summary by its page
   number.
   An answer may be 131,072 tokens long, its thinking included, unless its step names a lower limit. The model gives it
   in segments of at most 65,536: one that ends with the finish reason `CONTINUATION` carries a token, and the reader
   asks the same request again with it until the answer ends, then keeps the segments as one answer, their text joined
   and their tokens summed. It asks no more once the segments reach the limit. An answer that is not whole is kept in
   `calls/<nnn>-<step>.incomplete.json`, and one kept there before is moved aside. One that ends with `STOP` but is not
   JSON is asked once more, the same request, and the step's events say so with a `wait`: on the tender of 402 pages
   one request of 14 wrote an invalid escape in a quote, and asked again it answered whole (18 Dec 2026). A second such
   answer, or one that ends with another finish reason, stops the run; one that reached the limit stops it as `cut`.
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
   `resolve_quote` is a port of `resolveQuote` in `app/src/lib/refs.ts`. Each ref is resolved
   against this run's `b/lines/`, the entries' quotes as every other. A quote found on another page of the same doc
   moves there. A quote of masked text matches with each `[belopp maskerat]` read as the amount printed in its place,
   and is kept as printed. A quote of a word broken over two lines of a PDF, which the page text writes with U+FFFE for
   the hyphen, is kept with the word joined. A ref that resolves nowhere is removed and listed in `report.json`. Its
   item stays. A quote of the list that resolves nowhere is already gone (Read), and `report.json` counts and lists it
   too, its item the list request's step. A kept ref loses the `label` the model wrote on it, so the app names it by its
   document and page: on the test tenders 391 of 1,665 such labels named the document by the reading's code, as
   "D4 s. 3". The project's
   status is code's, "Under kalkyl": the tender holds no status, and every stored frame answer took one of the two the
   result format offered. Hours are
   `q * t`, and a `%` post takes its rate of the hours before it. Then each page of `docs` gets its coverage: its
   line count, the lines a checked quote covers, and the checked quotes by kind. A duplicate page
   names its original and counts nothing; its quotes count on the original. Last, the entries are joined with the posts
   by id: an entry that the outline row of a post names is taken (`kalkyl`, with those posts), one that no post takes
   and the frame set aside keeps the reason as `why` (`ej`), one of work or material with neither is open (`fraga`, no
   posts), another party's is `ej` and the rest `info`. The form's fields become `anbud.sections`, one per heading: a
   field keeps its checked label quote as `src` and is dropped without one. A checked answer fills a field (`readonly`,
   `value`, `valueSrc`) unless it is a price or a percentage, which are the bidder's offer; every other field is the
   estimator's to fill. A product keeps its E-nummer (`enr`) only when its digits stand in a checked quote of the
   product; `report.json` lists the ones dropped. The counts become the first table, `counts`, each row marked:
   unknown (`SM`) without a number; the reading's own (`A`) where code counts the drawing labels its quotes name, with
   its label index, and gets another number, which the row shows in a column `drawn`; otherwise stated
   (`B`) when its `src` checked, counted (`R`) when code gets its number, and `A`, for the client or the site visit to
   confirm. A quote names labels when each of its words is a label of its page. Each label that a quote of the count
   names alone is counted on every page where a quote of the count names labels: on the school a line of two
   luminaires quoted one on four sheets and the other on a fifth, and each stands on sheets quoted for the other. A
   label that no quote names alone is not counted, as one of another kind in a row of four luminaires on the school. A
   drawing page where no quote names labels, as one quoted for a note, leaves the count without code's number. Over
   two pages that overlap, a label counted on both counts the places they share once. `eval/scorecard.py` counts a
   post's quantity by the same rule, with the run's `b/labels.json` and `b/overlaps.json`. A `src` of `null` is
   removed and not counted as dropped. Then no post shows a surer mark than holds for its number: a post
   at `B` or `R` becomes `A` where code counts the labels its `qtyRefs` name and gets another number, where it is `R`
   and code has no count, and where a count at `A` names it and holds its number; the app shows code's number in the
   post's row. A post where code gets another number also gets a flag of kind `motstrid`, `count-<nr>`, that names it
   and both counts and carries its `qtyRefs`: it says that the two differ, not which is right. A product at `R`
   becomes `A` where a post it names is `A` or `SM`; one that names no post, and a row of the reading's own tables at
   `R` that prints a number, stay `R` only when code's count of the labels their own refs name is the product's quantity
   or one of the row's numbers. `B` is left alone. The hours are counted after. A count taken from a drawing, one with a
   number that quotes a drawing page and whose `src` did not check, is a guide count when its `guide` checked, and so is
   each post it names; its mark stays. On the school the frame description says the plans are a guide and the contractor
   verifies and adapts, and the sensor counts read as counted. Such a count can move either way, so the app shows it and
   its posts as `ca`, and a click shows the tender's line. Nothing here fails a run.

   Last, a quality reading gets the table `drawing-counts` (`drawings.py`): how many of a post's things the drawings
   print. A row is one label of one post, with one source for each sheet and in it a ring, `r`, for each place. The
   labels are those in the `code` of the post's purchase rows, looked up in `b/labels.json` without the rows of a table
   or a legend. A row with another code, as a product code, has the labels its quotes name, and a post whose rows give
   none has those of its `name`. A post with labels also has those its own text names that no purchase row and no other
   post has. A label printed once on each of several sheets counts once, when no more are bought. A post has rows only
   when the drawings print at least as many as it says and no other post has one of its labels. `lvl` is `R` when the
   pieces of its purchase rows bear the drawings out, and then the app's button takes their number; it is `A` when the
   button keeps the post's own, as when only its `name` gives the labels or a row's quotes name several and the post's
   text not all of them. A sheet of the post's section that was read from its picture and not counted has a row without
   a label. The table changes no post and no hour.

## Run folder

| Path | Content |
| --- | --- |
| `run.json` | slug, settings, creation time (the bundle's `meta.addedAt`), one entry per invocation |
| `lock` | held by the process that reads the run, with its pid in it |
| `events.jsonl` | one line per event as it happens, `{at, step, event}`: `start`, `end`, `wait` with `why`, or `fail` with `why`, for the steps `guard`, `intake`, each model step that is asked (`list-<n>`, `frame`, `posts-<k>`, `review-a`, `review-b`, `antal`, `docs-<n>`) and `check`; and for the step `run`, a `start` and an `end` with `outcome` (`done`, `stopped`, `refused`, `failed` or `cancelled`) and, but when done or cancelled, `why`. A step whose answer is kept writes none. `why` is English for a person; beside it `reason` names it in one word for an app (see Reasons). The `end` of a model step has `found`, the length of each list in the answer it passes on by the answer's key, as `{"krav": 112, "sidor": 26}` or `{"sections": 6, "tables": 2, "fill": 8, "outline": 41, "aside": 5}`; the `found` of `list-<n>` has `dropped`, how many quotes code removed from its answer; the `start` and `end` of `posts-<k>` have `section`, the name the frame gave that section. An event written before these were added has neither |
| `files.json` | the file check, per file `name`, `bytes`, `kind` (`pdf`, `docx`, `xlsx`, `csv`, `image`, `duplicate` or `unread`), `pages`, `duplicate_of` (the name of the file it repeats byte for byte), when unread, `why` and `reason`, `ocr_drawings`, how many of its drawing pages intake read from the picture with no label in their text layer, and `ocr_empty`, how many of its pages intake read from the picture and found no text on, each when there are any |
| `log.txt` | what the process printed, when the API started it |
| `intake/<doc>.json` | while intake is unfinished: what it made of each file it has read, the file's `sha256` and its `pages` and `approx`, or `why` it does not open; a file whose bytes differ is read again. Removed once `intake.json` is written, and by `--fresh` |
| `intake.json` | files with `id` (`D1`...), `name`, `sha256`, `kind`, `why` when unread, and per page `w`, `h`, `text`, `ocr`, `duplicate_of`, `drawing`, `labels` |
| `b/lines/<doc>.json` | `LinesFile`: per page, `[x, y, w, h, text]` in percent |
| `b/manifest.json` | `Manifest` |
| `b/labels.json` | code's label index, `{doc: {page: {label: [[x, y], ...]}}}`, each page of A3 or larger without its legend's rows (see Check); the app draws a count's marks from it |
| `b/overlaps.json` | the drawing pages that show one part of a floor with an earlier page, `{doc: {page: {d, p, at: {label: [[x, y], ...]}}}}`, by code's label index (see Check); a count over both pages counts the places in `at` once, in the check, the app and the scorecard. A result built before it counted every place of each page |
| `b/guides.json` | the guide counts and the posts that rest on them, `{counts: {row id of the counts table: guide}, posts: {post nr: [guide, ...]}}`, each guide the checked line where the tender says the drawing the count was taken from is only a guide (see Check); the app and the scorecard read it. A result built before it shows none |
| `b/files.json` | the file check again, written with the result just before `bundle.json`. The app takes the files a result did not read only from it, so a result built before it, which names them itself in `unrendered`, shows what it showed until it is built again. In an `intake.json` made before the file check kept `why`, a file is unread only for its kind, and its reason is the kind's |
| `b/pages/<doc>-<n>.webp`, `b/thumbs/<doc>-<n>.webp` | page images, 1400 px wide (drawings 4000 px on the long side), thumbs 180 px wide |
| `cuts/<doc>-<key>.pdf` | a PDF of the chosen pages of a tender PDF, `key` from the PDF's sha256 and the pages; made once, so a continued run names the same file |
| `calls/<nnn>-<step>.incomplete.json` | an answer that was not whole, as a record holds one: paid for, and not used |
| `calls/<nnn>-<step>.json` | one answer of the model, `<nnn>` the step's number in three digits so the names sort in the order of the steps, also past 99: step, model, the model version that answered, thinking level, seconds, finish reason, the segments it came in, token usage summed over them, the answer text, and the request as sent, each PDF and picture given by its sha256 |
| `bundle.json` | `ProjectBundle` with `meta.id` = slug |
| `report.json` | quotes verified, moved and dropped, items without a source, hours by level and section, wall seconds, requests, `calls` (the sha256 of each record the result was built from), `tokens` (input, cached input, output and the thinking within it, summed over those records), `coverage` (pages, lines, lines used), `requirements` (entries, taken, set aside, open, ids the outline named that no entry has, entries by kind), `enr` (E-nummer kept, and those dropped), `form` (fields, filled, dropped), `counts` (stated, counted, worked out, unknown) and, when a step was asked again after an answer that was not whole, `asked_again`: each such answer in `calls/`, its step, finish reason, seconds and tokens, which `tokens` does not count |

## Reasons

An app tells the estimator why in its own words from `reason`, never from the English `why`.

| Where | `reason` |
| --- | --- |
| an unread file in `files.json`, `b/files.json` and `intake.json` | `zip` (it cannot be unpacked), `zip-empty` (it holds no file), `zip-large` (the tender's zips would unpack to more than an upload may hold, 4 GiB), `xls` (the old binary Excel format), `dwg` (a DWG drawing), `type` (another kind intake does not read, or no extension), `broken` (it does not open, or as a file of a zip it does not unpack) |
| a `wait` | `held` (requests under way hold what is left of the AI gateway's limit), `retry` (it answered with an error, or the model's answer ended with `STOP` and is not JSON), `no-answer` (it did not answer) |
| a `fail`, and the run's `end` when `stopped` | `gateway` (the AI gateway refused), `provider` (Google refused the AI gateway's account or its permission), `held` (it kept a request waiting four hours), `request` (an error that is not tried again), `tries` (every try failed), `handover` (a file could not be handed over), `cut` (an answer reached the model's answer limit), `incomplete` (an answer ended for another reason, or was no JSON when asked twice), `setting` (no address or token), `only` (`--only` met a step with no record) |
| the run's `end` when `refused` | `answer-key` (the folder holds an answer key), `settings` (the run was made with other flags), `missing` (a PDF is no longer at the path `intake.json` holds) |

A run that `failed` stopped on an error in the code and has no `reason`.

## Context caching

Gemini 4 models do not support explicit context caches. The API answers
`Explicit caching is not supported for models/gemini-4-neon.` Requests that share an identical prefix can use
implicit caching. Each call record shows `usage.cached`.
