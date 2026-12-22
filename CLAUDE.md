# estim-os

Estim reads Swedish electrical tenders and drafts an estimator's calculation basis with a source for every item.

- `README.md` has the layout and the commands.
- `pipeline/` and `api/` share only the run folder. The result format is `app/src/types/bundle.ts`.

## Way of working

- Write plainly and briefly, and lead with the recommendation.
- A change to the reading is judged by the numbers from `eval/scorecard.py --check` on the test tenders.
- Build the plain version first. Add a part only for an error you measured, and remove a part that fixes none.
- Done means the check on the pull request passes and you have seen the change work in a browser on a real result.
- When something goes wrong, add the test, lint or hook that fails on it. Add a sentence here only when no check can
  catch it.
- Delete what is superseded.
- Text an estimator reads, on a screen, in a file or in a note, uses the words of `app/docs/prototype/Main.dc.html`.
  Where the prototype has none, the user approves the exact Swedish before it is built.
- No regex or word list decides what tender text means, in the pipeline or the app; ask the model and check its quote,
  and list a pattern for layout or format in tests/patterns.toml.

## Leads and workers

- A goal of the user is a milestone, and its issues are the steps. One session takes one issue from the user's words
  to a result seen working, by `.claude/skills/lead/SKILL.md`. It researches first, gets one approval of its plan and
  builds through workers. It writes no product code, and it runs the proof itself: the checks, the scorecard and a
  look at a real result.
- A worker takes one brief to one pull request. Its last message opens with three plain sentences for a reader new to
  the brief. They give the question in the product's terms, the answer, and what changes for an estimator.
- An issue follows `.github/ISSUE_TEMPLATE/issue.md`. It keeps the evidence and the reason. Cut words, not facts.
- The user hears from a session at three moments: it started, a decision is the user's, the issue is proven or handed
  over.
