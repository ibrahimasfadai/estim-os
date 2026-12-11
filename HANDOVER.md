# Handover, 11 Dec 2026

From the session that replaced the old pipeline, to whoever picks this up next. Written as one peer to another. I
have kept three things apart: what I measured, what the owner decided, and what I only think. Trust the first after
re-running it, treat the second as fixed, and argue with the third.

**Your first task is to verify, not to build.** Run `./setup`, the tests and the scorecard, open the app with
`./dev`, and read the three review reports. Then tell the owner where you disagree with `PLAN.md` before you start
package A. The old project failed partly because reviewers were handed a description and returned it confirmed.

## What this is

Estim reads a Swedish electrical tender and drafts an estimator's calculation basis where every item has a source
the user can click. Professional estimators at a pilot firm will get it as an MVP. They said they want it to "find
the 10 % they could have missed". The owner reads that as: everything in the documents was read and understood,
everything the documents demand is reflected, and every item shows its source without hunting. Hours may be wrong.
Everything else must be true.

`README.md` explains the layout and commands. `PLAN.md` is the approved order of work.

## Measured (re-run before you rely on it)

| Fact | How to re-check |
|---|---|
| 12 Python tests pass; the app's typecheck, 47 unit tests, validate and e2e:live pass, with no private data. | The two lines under "Check" in `README.md` |
| EV chargers (`brf-karolinagarden`, run 20261210-221051): 262 s, 1.42 USD, 9 requests, 16 lines, 191 of 191 quotes resolve, 116 h. | `.venv/bin/python -I eval/scorecard.py` |
| School lighting (`hagadalsskolan-uppsala`, run 20261210-221532): 573 s, 5.64 USD, 14 requests, 64 lines, 618 of 618 quotes, 1,678 h, luminaire counts equal to the firm's offer on 22 of 23 types. | same |
| A finished run rerun makes 0 requests and leaves `bundle.json` byte-identical. | rerun with `--run-id`, compare sha256 |
| Hand audit by a reviewer in the estimator's role: 33 of 36 (EV) and 116 of 120 (school) stated requirements fully covered. | `~/estim-os-data/reviews/2026-12-11/lens-estimator/` |
| On the one luminaire type where we differ from the firm (L9), the drawing agrees with us (15). Sensors: firm 109, drawing 72, we 71. | `reviews/2026-12-11/estimator-report.md` |
| Results vary between runs. EV gave 70 to 124 h over six runs. Two school runs gave 64 and 104 lines and agreed on half of the requirement lines they cite. Counted quantities were stable; assumed ones were not. | `reviews/2026-12-11/engineer-report.md` |
| The first request (the frame) used 38,603 to 48,884 of the 65,536 output tokens on 52 pages. A 400-page tender will not fit as built. | `calls/01-frame.json` in the run folders |
| gemini-4-neon refuses explicit context caching. Implicit caching covered 44 to 50 % of input. | call records, `usage.cached` |
| Gemini spend so far is about 25 USD. | `~/estim-os-data/runs/spend.jsonl` plus about 11 USD on the deleted prototype |

Every quote in a result is checked by code against the same page lines the app uses, so a shown source is real by
construction. **Nothing measures what was missed.** That is the gap package B closes.

Both test tenders flatter us. The EV input is the firm's own offer text (hence `--mask-amounts`), and neither has an
AF. The third tender, `kv-porten-5`, has an AF, a tender form and two versions of one description, and no offer.

## Decided by the owner (fixed)

- **Gemini** reads the tenders. A costlier Gemini model is allowed. There is no spend cap.
- **Hours are left uncorrected** on purpose, so estimators can point at them. Do not add an hours table yet.
- **The order of work** in `PLAN.md`: A to G, one tender at a time, EV first.
- **Delete, do not archive.** Old material confuses later sessions.
- **One worktree per package, removed when done.** The owner is tired of unused workspaces.
- **The estimators will mostly upload tenders nobody has priced.** So upload must work on unseen tenders, and the
  "something is missing" button is our only channel for misses.
- **The deployed sales demo is not ours to change.** It lives in `Estim-se/estim-demo` on GitHub. The app here was
  imported from its branch `live-backend`. With `VITE_ESTIM_API` unset the app still is that demo.
- **Misses are logged and classified**, in one file, five kinds to start.

## What I recommend, and where I am unsure (argue with these)

- **Package B matters most.** I would not let anything delay it. Reasoning: the estimators asked for recall, and we
  only prove precision.
- **The requirement-line count is a proxy.** The engineer's word list catches lines that are not demands, and a
  line can cover a requirement without quoting it. Have a reviewer label a hundred uncited lines once before
  trusting the percentage.
- **I am unsure the section split is right for large tenders.** The frame decides every line's name up front (the
  outline). That removed double counting on EV (31 lines became 16). On the school it cut 104 lines to 64, and I
  did not read those 64 line by line.
- **The "Inte i underlaget" label** is the worst trust killer per the estimator review. The fix is in the app and
  in what the level means, not in the reading. Check that claim before building on it.
- **The Anbud tab**: I proposed questions and reservations always, plus the form's fields when a form exists. The
  owner asked why and has not objected, but has not said yes either. Raise it at package C.
- **`app/pipeline/`** is the sales demo's own bundle maker and has nothing to do with `pipeline/`. I left the name
  because the demo's checks read it. Rename it if it trips you.
- **`app/public/b/`** holds redacted page images of three real tenders used as demo projects. They are already
  public on the demo site. They came along with the app's history.
- **Deployment (package G)**: the engineer review lists what must be true before an outsider logs in, including a
  European endpoint for the model. The owner said this is not our concern yet. Bring it back at G.

## Lessons from the project this replaces

1. Start with the plainest version and keep it as the bar. Nothing more complex ships unless it beats it on real output.
2. Measure against reality from the first day: firm offers, hand audits, estimator corrections.
3. When stuck, run an experiment. Do not order a review of a description.
4. Every part must point at a measured error it fixed.
5. Finish the easiest real job end to end before designing for the hardest.
6. Hundreds of commits with nothing a user can see means the definition of done is wrong.

The same can happen here. The scorecard, the hand audits and the miss log are the guard.

## What the wait should feel like (for package E)

I watched one build in Lovable on 11 Dec. What worked: you are inside a named project within two seconds; one plain
line says what is happening now, in the user's own words; finished steps move up into a record in the past tense;
it offers to notify you and lets you keep typing; nothing half-finished is shown; it ends by saying what it built
and what it made up; a timeline with every step is one click away. No percent bar anywhere.

## Working with the owner

- An engineer, not an electrician. Answer electrical questions with a reviewer in the estimator's role and say what
  is measured and what is judgement.
- Wants plain, short language and a recommendation, not a survey. Ask only when the work cannot go on without it.
- Runs sessions with the poteto stack (a hook loads it by itself).
- Prefers fresh sessions in isolated worktrees, on Fable, with Opus for the helpers that write code.

## Practical

- **GitHub**: commits are authored as Ibrahim Asfadai. Use the `ibrahimasfadai` login:
  `GH_TOKEN=$(gh auth token --user ibrahimasfadai) gh ...`.
- **Key**: `~/estim-os-data/.env`. Never print it. Never copy it into a checkout.
- **Tender content** never goes into git or to any outside service other than the model that reads it.
- **Browser checks**: Playwright is installed by `./setup`. The Chrome extension works for looking at outside
  sites. Screen control of the desktop lacks the macOS screen-recording permission.
- **A session's last steps**: update this file, open the pull request, remove the worktree.
