# estim-os

Estim reads Swedish electrical tenders and drafts an estimator's calculation basis with a source for every item.

Read `HANDOVER.md` first, then `PLAN.md`. `README.md` has the layout and the commands.

## Standing rules

- `main` always works. Work in a worktree on a short-lived branch (`claude --worktree <name>`, then `./setup`),
  open a pull request, and remove the worktree when the work is merged or dropped.
- Data lives in `~/estim-os-data`, never in git. Never print the key. Tender content goes to no outside service
  other than the model that reads it.
- A firm's offer (`projects/<slug>/estimate/`) is an answer key. Only `eval/` reads it.
- `pipeline/` and `api/` share only the run folder. The result format is `app/src/types/bundle.ts`.
- Delete what is superseded. Do not archive it.
- Hours are left uncorrected by the owner's decision.
- The owner is an engineer, not an electrician. Write plainly and briefly, lead with the recommendation, and ask
  only when the work cannot go on without an answer.
- Commits are authored as Ibrahim Asfadai. Push and open pull requests through the `ibrahimasfadai` GitHub login.
