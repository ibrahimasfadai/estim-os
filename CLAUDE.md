# estim-os

Estim reads Swedish electrical tenders and drafts an estimator's calculation basis with a source for every item.

The plan is GitHub issue #3, "Road to MVP". Each package of work is an issue under it. Before anything else, read the
plan with its latest comment that starts with "Handover", then the issue of the package you work on:

    GH_TOKEN=$(gh auth token --user ibrahimasfadai) gh issue view 3 --comments
    GH_TOKEN=$(gh auth token --user ibrahimasfadai) gh issue view <package issue>

`README.md` has the layout and the commands.

## Way of working

- Check before you build. Re-run the numbers you inherit. A description that was handed over is not evidence.
- One package, one fresh session, one worktree (`claude --worktree <name>`, then `./setup`), one pull request that
  closes the package's issue ("Closes #n"). `main` always works. The owner reads the code and merges. Remove the
  worktree after the merge.
- The plainest version first. It stays as the bar: something more complex ships only when it beats the plain version
  on real output.
- Every part points at a measured error it fixed. Remove a part that cannot.
- Measure against reality: firm offers, blind audits, estimator corrections. When stuck, run an experiment.
- Finish the easiest real job end to end before designing for the hardest.
- Done means a user can see it. The check on the pull request passes, and `./walk` passes on the real results and the
  session has looked at its screenshots. After every package, run the scorecard on the test tenders.
- A lesson becomes a check. When something goes wrong, the fix carries the test or the rule in code that would have
  caught it.
- Delete what is superseded. Do not archive it.
- The plan lives in issue #3, not in files. Rewrite its text when the plan or the state changes, and state it as it
  now stands: no list of decisions, no record of what was turned down. End every session with a Handover comment on
  issue #3 that holds only what the next session should check first and what is unsure.
- The owner is an engineer, not an electrician. Write plainly and briefly, lead with the recommendation, and ask
  only when the work cannot go on without an answer. Give every question its own context: never "point 1" or
  "package B" alone.

## Data and boundaries

- Data lives in `~/estim-os-data`, never in git. Never print the key. Tender content goes to no outside service
  other than the model that reads it.
- Screenshots and findings from real tenders stay in `~/estim-os-data/reviews/<date>/`. A pull request or an issue
  names the folder and shows only the invented tender `app/e2e-live/runs/brf-lonnen`.
- A firm's offer (`projects/<slug>/estimate/`) is an answer key. Only `eval/` reads it.
- `pipeline/` and `api/` share only the run folder. The result format is `app/src/types/bundle.ts`.
- Commits are authored as Ibrahim Asfadai. Push and open pull requests through the `ibrahimasfadai` GitHub login.
