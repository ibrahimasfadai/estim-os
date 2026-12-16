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
- No regex or word list decides what tender text means, in the pipeline or the app; ask the model and check its quote,
  and list a pattern for layout or format in tests/patterns.toml.

## Leads and workers

- A goal of the user is a milestone. A lead takes one of its issues from start to closed in one thread. It splits,
  briefs, judges and reports. It writes no product code, runs no pipeline or eval, and drives no browser or screen.
  Each is a brief for a worker or a job in CI.
- A worker takes one brief to one pull request. Its last message opens with three plain sentences for a reader new to
  the brief. They give the question in the product's terms, the answer, and what changes for an estimator.
- An issue holds its goal and its done lines, never its status. A lead follows `.claude/skills/lead/SKILL.md`. The user
  hears from it at three moments: it started, a decision is the user's, the issue is closed or handed on.
