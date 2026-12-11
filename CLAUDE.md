# estim-os

Estim reads Swedish electrical tenders and drafts an estimator's calculation basis with a source for every item.

- `README.md` has the layout and the commands.
- The plan is GitHub issue #3, "Road to MVP". Work starts from an issue, and a pull request closes it.
- `pipeline/` and `api/` share only the run folder. The result format is `app/src/types/bundle.ts`.

## Way of working

- Write plainly and briefly, and lead with the recommendation.
- A change to the reading is judged by the numbers from `eval/scorecard.py` on the tenders in `eval/jobs.json`.
- Build the plain version first. Add a part only for an error you measured, and remove a part that fixes none.
- Done means the check on the pull request passes and you have seen the change work in a browser on a real result.
- When something goes wrong, add the test, lint or hook that fails on it. Add a sentence here only when no check can
  catch it.
- Delete what is superseded.
