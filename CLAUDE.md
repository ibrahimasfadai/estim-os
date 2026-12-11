# estim-os

Estim reads Swedish electrical tenders and drafts an estimator's calculation basis with a source for every item.

The plan and the handovers are in GitHub issue #3, "Road to MVP". Before anything else, read its text and its latest
comment that starts with "Handover":

    GH_TOKEN=$(gh auth token --user ibrahimasfadai) gh issue view 3 --comments

`README.md` has the layout and the commands.

## Standing rules

- `main` always works. Work in a worktree on a short-lived branch (`claude --worktree <name>`, then `./setup`),
  open a pull request, and remove the worktree when the work is merged or dropped.
- Data lives in `~/estim-os-data`, never in git. Never print the key. Tender content goes to no outside service
  other than the model that reads it.
- A firm's offer (`projects/<slug>/estimate/`) is an answer key. Only `eval/` reads it.
- `pipeline/` and `api/` share only the run folder. The result format is `app/src/types/bundle.ts`.
- Delete what is superseded. Do not archive it.
- The plan lives in issue #3, not in files. Rewrite the issue's text when the plan or the state changes. Add a comment
  that starts with Decision, Measured or Handover for the record. End every session with a Handover comment. Add no
  plan or handover file to the repository.
- Screenshots and findings from real tenders stay in `~/estim-os-data/reviews/<date>/`. A pull request or an issue
  names the folder and shows only the invented tender `app/e2e-live/runs/brf-lonnen`.
- Hours are left uncorrected by the owner's decision.
- The owner is an engineer, not an electrician. Write plainly and briefly, lead with the recommendation, and ask
  only when the work cannot go on without an answer. Give every question its own context: never
  "point 1" or "package B" alone.
- Commits are authored as Ibrahim Asfadai. Push and open pull requests through the `ibrahimasfadai` GitHub login.
