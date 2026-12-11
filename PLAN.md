# Estim MVP: from working pipeline to something estimators can trust

Approved by the owner on 11 Dec 2026, and changed the same day after the new session checked it (see "Changed on 11 Dec" at the end). Status: step 0 done, package A in review, B to G open.

## Context

The old pipeline (17,800 lines) was deleted on 11 Dec 2026. This repository replaces it:

- `pipeline/` reads a tender with Gemini and checks every quote against the page.
- `api/` serves stored results and saves estimator changes.
- `app/` is the web app. With `VITE_ESTIM_API` set it shows real results and saves changes to the API.

Three reviewers looked at it on 11 Dec (an estimator, a principal engineer, a product lead with a UX designer). Their reports are in `~/estim-os-data/reviews/2026-12-11/`.

- Reading is good on the two test tenders. An audit found 33 of 36 and 116 of 120 stated requirements fully covered. The auditor was a model in the estimator's role, and it also wrote the two requirement lists, so no person has checked these numbers. Both tests are soft. One input is the firm's own offer text, and neither tender has an AF (the administrative part).
- We prove every quote is real. We measure nothing about what was missed, and missed items are what the estimators asked for.
- The app still shows invented things on real results, and several screens contradict each other.

The bar the owner set: professionals get a proper MVP. Hours may be wrong. Everything else must be true, sourced, and easy to check.

## How the work is done

1. **`main` always works.** Nobody works on it directly.
2. **One package below = one fresh session = one worktree = one pull request.** Start the session with `claude --worktree <package>` in this repository and run `./setup` in the worktree. The check runs on the pull request. After the merge the branch and the worktree are deleted. `git worktree list` then shows one checkout.
3. **The owner tests after each merge**, on `main`, with `./dev`.
4. **Data is not code.** Tenders, results, the change log, the key and research live in `~/estim-os-data`.
5. **Each session ends by updating `HANDOVER.md`** with what changed, what was measured and what is next.

## Step 0, done on 11 Dec 2026

The old repository, its worktrees and leftovers were deleted without archives. Pipeline, API and app were joined into this one repository with `./setup`, `./dev` and the pull-request check. Kept material moved to `~/estim-os-data` (hours research, review reports, run results, key).

## The work, in order

One package at a time, the EV tender first in each, then the school. Each ends with something the owner can open.

### A. Nothing on screen is false

- Hide on real results: group overview, integrations, settings, search, the demo firm's name, and the fake upload until package E replaces it. The purchase list and the Anbud tab are hidden too, until package C makes them right.
- Labels state two separate facts, and only what code can prove: whether the line has a checked source in the documents, and where the quantity comes from (stated, counted, assumed, unknown). Today 9 of 16 EV lines say "Inte i underlaget" although the work is quoted from the tender. A checked quote proves the words are on the page. It does not prove the tender asks for the work: EV line 3.4 (load balancing) has three checked quotes and the tender never asks for it. That fact comes from the reading, in package B.
- Requirements: "Utan post" only when no line is linked. A question to the client is shown as a question.
- Remove "ready to send" and "all pages read". Count unread files in the headline. Show the share of hours that rests on assumptions beside the total.
- Unknown quantities show as unknown, and the total says how many lines it leaves out.

### B. The reading receipt (the core promise)

- **Coverage by code.** The check step already ties each quote to lines on a page. Turn it around: for every page, which lines were used and by what. Duplicated pages fold into their original. Unread files come first.
- **One extra request.** Requirement-worded lines that nothing cites go back to the model. Each gets one answer: covered by line X, a new requirement, or not electrical and why. New requirements are quote-checked like the rest. "Covered by line X" is the model grading itself, so a reviewer checks a sample of 30 such answers on each tender.
- **Does the tender ask for it.** The reading fills one new field per line: the documents ask for this work, or it is the model's own addition. This needs a new run of each tender, and the lines will differ from today's.
- **Against the firms' offers.** Eight tenders have the firm's own offer. The scorecard compares every offer row with the result, not only the school's luminaires. A row the firm priced that the result lacks is a miss. The reverse needs judgement, because firms leave things out too.
- **Do runs agree.** Each tender is run three times after this package. Today two runs of the school cite the same requirement lines only half the time.
- **On screen.** The Underlag tab becomes a page-by-page list of what each page gave, with the count of quotes checked.
- **"Something is missing" button**, saved as its own kind of change. This is the estimators' channel for misses.
- **Miss log.** One file in the data home: tender, what, where caught, kind. Five kinds to start (hidden scope, count error, contradiction, small obligation, open wording or missing document). A new kind only when three misses fit none. The scorecard prints a count per kind. Seeded with the 13 findings from the audit: 7 stated requirements that were missed or partly covered, and 6 gaps or conflicts that the result did not fully flag.

### C. Sources and lists

- **Source panel.** Show the quoted sentence as text with document and page. Open zoomed on the highlight. Name chips so they can be told apart.
- **Drawings.** Intake already stores the position of every label. A counted line marks every counted symbol, with a sum per sheet and the code's own count beside the model's.
- **Purchase list** from the product list the pipeline already extracts, with E-nummer where the documents give one. Shown again when it is right.
- **Anbud tab.** Shown again when it is right. Always: questions and reservations from the flags, ready to copy. With a tender form in the documents: its fields with source, filled or marked as the estimator's to fill.

### D. Third tender: Kv Porten 5 (AF, tender form, two versions of one description)

Kv Porten 5 is a pipe replacement (stambyte) of 9 files and 70 pages. Electrical work is one chapter of a 16-page description. It tests the AF and work that sits among other trades. It does not test size. It was run once on 11 Dec, unchanged, so that package B is designed against a tender with an AF.

- A fresh reviewer audits it blind against the documents. Every miss goes into the miss log, then gets fixed at its cause.
- Make reading hold for larger tenders: page summaries move out of the first request into one request per document; a token count before the first paid request stops a run that cannot fit. The proof is one finished run of `lss-skyttorp` (26 files, 407 pages), which also has a firm offer.
- Read spreadsheets. Flag pages that are images without text.
- Bar: no missed scope section, at least 95 % of stated requirements, every count exact or flagged.

### E. Real upload and a wait you can follow

- **Backend:** upload; a file check before any cost (pages, duplicates, unreadable files with the reason, drawing-list sheets that were not uploaded); the run starts in the background and writes one event at each real step; the app polls for events. State is read from the run folder. Cancel and retry use the existing resume.
- **App**, in the current upload style and after the Lovable pattern: the project opens at once; one plain line says what is being read now; finished steps stay as a record; project facts appear first, then lines section by section; the end states what is assumed. No percent bar. Closing the tab loses nothing.

### F. The school tender, finished

- Counts shown with all marks. The one count that is off by one is fixed at its cause. A required count is never a range without a flag. DWG files are listed as unread with what to do. Blind audit as in D.

### G. Deploy

- Named logins, files served privately, a backup of the change log that has been restored once, a way to delete a tender, a spend limit per run, a preview address per pull request. Where it is hosted is the owner's decision at that point.

## Measured after every package

The scorecard, on the three tenders: time, cost, quotes checked, lines, hours, counts against the firm's offer where one exists, share of requirement lines that are sourced, misses per kind. Each tender is run three times before D, F and G close, with the spread shown.

## Not in this plan

Correcting hours. Adding own lines to the estimate. OCR for scanned tenders. Tenders too large for one request (3 of 30). A trained symbol detector. Voting across several runs. Settings and search.

## How each package is verified

- The check on the pull request passes (Python tests, app type check, unit tests, browser tests).
- The change is seen in a real browser on real results with Playwright, against the bar "nothing on screen is invented and no two screens disagree". Screenshots of real results stay in `~/estim-os-data/reviews/<date>/` and the pull request names the folder. Pictures in a pull request show only the invented test tender.
- For B, D and F: a blind hand audit by a fresh reviewer, with its misses logged.
- The session's worktree is gone and `git worktree list` shows one checkout.

## Changed on 11 Dec

The session that took over re-ran every measured number in `HANDOVER.md` (all held) and then changed this plan. The owner agreed to the early run of Kv Porten 5 and turned down an early hour with a real estimator: feedback comes from estimators using the MVP.

- A: labels claim only what code can prove; the purchase list, the Anbud tab and the demo firm's name are hidden.
- B: a field for "the tender asks for this work", a row-by-row comparison with the eight firm offers, a sampled check of "covered by" answers, and three runs per tender.
- D: Kv Porten 5 described as it is; the size fix gets `lss-skyttorp` as its proof.
- Verification: no screenshot of a real tender leaves the machine.

