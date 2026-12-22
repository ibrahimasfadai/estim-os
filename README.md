# estim-os

Estim reads Swedish electrical tenders and drafts an estimator's calculation basis with a clickable source for every
item. The pipeline reads a tender and writes a run folder. The API serves stored runs to the app and keeps the
estimator's changes. The app shows the result and every source.

## Layout

| Path | What it holds |
| --- | --- |
| `pipeline/` | reads a tender and writes a run folder: the answer-key guard, intake, read, check, `run.py`, the vendored DOCX renderer. See `pipeline/README.md`. |
| `api/` | serves stored runs and the app to the people the owner added in Google's console, saves estimator changes, takes a tender's upload and starts its reading, removes a project, backs up and restores the change log: `serve.py`, `store.py`, `reading.py`, `identity.py`, `backup.py`. See `api/README.md`. |
| `ai_gateway/` | the service every model request goes through: it counts each one against a day's and a month's limit, and keeps the tender's files for 7 days so a request names them. See `ai_gateway/README.md`. |
| `app/` | the web app (Vite, React, Bun). `app/src/types/bundle.ts` is the result format. See `app/README.md`. |
| `eval/` | `scorecard.py`, `label.py`, `compare.py`, `typecheck.py`, `agree.py` (how two readings of one request differ on the list of what the tender asks) |
| `tests/` | the Python tests, and in `tests/tender` the invented tender `./dev` reads |
| `setup`, `dev` | the commands below |
| `deploy/` | Finland's deployment in `deploy/managed/`: its images, infrastructure, deploy script and check; the recovery and archive drills; see Deploy |
| `tools/as-agent.sh` | runs a command as the agents' GitHub App, see Act as the agent |
| `tools/dev-gateway.sh` | gives a developer's machine the development AI gateway's address and token, see Commands |
| `tools/check_post.py`, `tools/plain_text.py`, `.claude/settings.json` | the check before a session posts to GitHub, see Posts to GitHub |
| `.github/workflows/check.yml` | the check on every pull request and every push to main; beside it, on pull requests, the job `faults` plants faults with mutmut in the Python lines the pull request changed (`.github/scripts/faults.py`) and lists in its log and summary the ones no test caught, red when mutmut fails |
| `.github/workflows/product.yml` | on every pull request and every push to main, `./dev` starts the product on a clean machine and a browser goes from log in to the downloaded calculation; the run's artifact `product-pictures` holds a picture of each step |
| `.github/workflows/development.yml` | each merge to `main` puts its images on the Finland development deployment and moves it back on a failed check; a commit whose SQL, `deploy/managed/infra/` or consumer unit differs from the commit the last reviewed apply recorded in `APPLIED` stops before building; a red one opens an issue, see `deploy/managed/reader.md`, Deploys |
| `.github/workflows/review.yml` | Claude reviews each new head of a pull request from a branch of this repository and comments each fault on its line once, not again on a later head; the job's summary holds "Reviewed <head>" and every fault, and the job is red without it, and so on a pull request that changes this file, which the Claude app refuses to run |
| `.github/workflows/dev-gateway.yml` | started by `tools/dev-gateway.sh`, seals the development AI gateway's address and token with that run's key |
| `.github/workflows/discuss.yml` | `/discuss` on an issue: Claude answers from the repository, a second model attacks the answer, the owner decides |
| `.github/workflows/nightly.yml` | each night on `main`, or started by hand there: mutmut plants faults in one part of the Python code, Claude says which of those no test caught are real gaps, a probe asks the web address from outside, and the issue that the variable `NIGHTLY_ISSUE` names is rewritten with it; red when mutmut or the probe failed or Claude wrote nothing, and then it comments on that issue, mentioning the owner |

## Commands

```
./setup                                                   # once, and after a dependency changes
tools/dev-gateway.sh                                      # once: the development AI gateway in $ESTIM_DATA/.env
./dev                                                     # the product on invented data, until Ctrl-C
.venv/bin/python -I pipeline/run.py <tender dir> <slug>   # run a tender
```

`./setup` needs `python3.12` and `bun`. It makes `.venv` with `requirements.txt`, checked against its hashes as the
server installs it, and `requirements-dev.txt`, and installs the app's packages and the browser for the app's e2e
tests.

A run asks Gemini through an AI gateway (`ai_gateway/README.md`), which counts every request against its limits and
calls Vertex AI as its own identity. A developer's machine asks the development AI gateway, `ai-gateway-dev`, and
Finland's reader a gateway of its own (Deploy), so development never uses up an estimator's limit. `tools/dev-gateway.sh`,
run once with gh signed in, writes its address and token, `AI_GATEWAY_URL` and `AI_GATEWAY_TOKEN`, to
`$ESTIM_DATA/.env`: a workflow seals them with a key the script made for that run, and the script opens them here, so
the token is never shown. It writes nothing unless that AI gateway names itself `ai-gateway-dev` to that token.

`./dev` starts the product as Finland runs it: PostgreSQL, the API, the AI gateway, the file service, the worker with
the live reader and the app. It needs PostgreSQL installed, and no data folder, key or network. Google and its model are
stand-ins, `ai_gateway/fake.py` and `tests/standin_identity.py`, and the API, the services and the worker may reach only
127.0.0.1. It uploads the invented tender in `tests/tender`, the worker reads it, and then the terminal shows the
address, the account to log in with and a link to the finished tender. The stand-in has answers to that tender alone:
upload it again to see a reading run. The reading of any other tender stops. Ctrl-C stops everything and deletes what
it made. The app opens on port 5173; `--port` gives another, for a second checkout beside the first. Vite runs once
per checkout.

`./dev --run <run folder>` also shows a stored reading, in a second firm with an account of its own that the terminal
prints. Today's code builds the reading again from the stored answers, so it must be one that today's reader can still
build. The firm's other tenders hold one reading each in every state the reading screens tell apart: a file check or
reading in the queue or running, a reading past its last page, a duplicate file, an upload not yet sent, a cancelled
reading and each kind of stop. The worker has no access to that firm, so they stay as they are.

A run takes the tender folder as received and a slug, which becomes the bundle's `meta.id`:

```
.venv/bin/python -I pipeline/run.py ~/estim-os-data/projects/<slug>/tender <slug>
```

It writes `$ESTIM_DATA/runs/<slug>/<run_id>/`. Repeat it with `--run-id <run_id>` to continue a stopped run. A step
is asked again only when its request changed, so a finished run with unchanged code makes no model request. See
`pipeline/README.md` for every flag, the run folder, and how to measure a change on stored readings.

## Data

Data is not code. Tenders, results, the change log and the Vertex AI project live in `$ESTIM_DATA`, default
`~/estim-os-data`, never in this repository:

| Path in `$ESTIM_DATA` | Written by | Read by |
| --- | --- | --- |
| `projects/<slug>/tender/` | you, or an upload to `api/serve.py` (`--projects`) | `pipeline/run.py` |
| `projects/<slug>/estimate/` (the firm's offer) | you | no code: the answer key in `eval/keys/` is made from it |
| `eval/jobs.json`, `eval/baseline.json`, `eval/misses.json`, `eval/false_flags.json` | you | `eval/scorecard.py` |
| `eval/keys/<slug>.json` (answer keys) | you | `eval/scorecard.py`, `eval/label.py` |
| `eval/labels/<slug>/<run_id>.json` | `eval/label.py` | `eval/scorecard.py` |
| `eval/agree/<slug>/<answer>-<answer>.json` | `eval/agree.py` | `eval/agree.py` |
| `eval/agree/<slug>/<answer>-<answer>.no-answer.json` (what the session printed on a try with no answer) | `eval/agree.py` | you |
| `MANIFEST.json` | you | the answer-key guard in `pipeline/run.py` (`--keys`) |
| `.env` with the development AI gateway's `AI_GATEWAY_URL` and `AI_GATEWAY_TOKEN` | `tools/dev-gateway.sh` | `pipeline/read.py`, for each variable not set in the environment |
| `.env` with `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION=eu` | you | `ai_gateway/golive.sh` |
| `runs/<slug>/<run_id>/` | `pipeline/run.py` (`--runs`) | `api/serve.py` (`--runs`), `eval/scorecard.py` |
| `state/estim.db`: the change log, the pins, the sessions and a line per removed project | `api/serve.py` (`--state`) | `api/serve.py` |
| `reviews/tools/github_text_guard.py`, which holds the private values | you | `tools/check_post.py` |

The flags in brackets point at another folder. Without `MANIFEST.json` the guard says in one line that it had
nothing to check, and the run goes on.

## Boundary

The run folder is the only thing `pipeline/` and `api/` share. No file under `api/` imports `pipeline`, and no file
under `pipeline/` imports `api`; `tests/test_boundary.py` fails otherwise.

The result format is defined once, in `app/src/types/bundle.ts`. The reading prompt stops before the fields the
quality pass adds. `eval/typecheck.py` checks bundles against the whole file with the app's `tsc`.

## Check

Every pull request and every push to main runs `.github/workflows/check.yml` and `.github/workflows/product.yml` with no
private data and no Google login. The same commands, locally:

```
.venv/bin/ruff check . && .venv/bin/pyright && .venv/bin/vulture
.venv/bin/python -I -m pytest -q -p no:cacheprovider tests
cd app && bun run typecheck && bun run lint && bun run unused && bun run test && bun run validate && bun run e2e:live && bun run e2e
```

The check also scans every commit of the pull request for secrets.

vulture and knip fail on code that nothing uses. Delete it, or give it an exception with its reason in `pyproject.toml`
or `app/knip.jsonc`. `tests/test_readme.py` fails on a command in a README that names a file, a `bun run` script, an
option or a command that does not exist.

No regular expression or word list may decide what tender text means. `tests/test_patterns.py` fails on any pattern
in `pipeline/`, `eval/` or `app/src` that is not in `tests/patterns.toml`, and on any entry there that matches nothing.
Each entry is format (it reads layout or format) or debt (it decides meaning today and names what removes it).

`main` is protected on GitHub: it changes only through a pull request whose check is green.

Each night `.github/workflows/nightly.yml` plants faults with mutmut in the part of the Python code covered longest
ago, asks the web address from outside, and has Claude say which faults no test caught are real gaps; the issue that
the repository variable `NIGHTLY_ISSUE` names holds the result. The parts are `PARTS` in `.github/scripts/nightly.py`,
each as big as one night allows, so a whole pass takes seven nights. One part, locally, with mutmut's record in
`mutants/` and the list in `nightly/survivors.md`:

```
PART=pipeline/check.py .venv/bin/python .github/scripts/nightly.py mutate
```

On each pull request the job `faults` in `.github/workflows/check.yml` plants faults with mutmut only in the Python
lines the pull request added or changed, in the files `[tool.mutmut]` names, and its log and summary list each one no
test caught (`gh run view --log` reads the log). mutmut runs the faults whose tests take least time first and is stopped
after 20 minutes; the list counts the faults it had not run. The same on your branch against `main`, with mutmut's
record in `mutants/`:

```
.venv/bin/python .github/scripts/faults.py origin/main
```

The Python tests build their own invented tenders. `e2e:live` starts its own API, which serves the built app, on a
copy of the invented runs in `app/e2e-live/runs`, with the stand-in AI gateway `tests/standin.py` and the stand-in of
Google's log-in `tests/standin_identity.py`, logs in an invented account, and uploads the invented tender in
`app/e2e-live/tender`. `ESTIM_E2E_PORT` moves it off ports 8797, 8796 and 8795.

`e2e` starts `./dev`, which reads the invented tender in `tests/tender`, and goes through the product in a browser: log
in, upload, wait, open the estimate, click a source and download the calculation. Its pictures are in `app/e2e/out`.
`ESTIM_E2E_PORT` moves it off port 8798. Stop a `./dev` in the same checkout first.

## Act as the agent

Agents commit, push and open pull requests as the GitHub App `estim-os-agent`, not as the owner. Put the command
after `tools/as-agent.sh`. The command holds the token in `GH_TOKEN`, so a command that prints its environment
prints the token.

```
tools/as-agent.sh git commit -m "fix(scope): subject"
tools/as-agent.sh git fetch origin
tools/as-agent.sh git merge origin/main
tools/as-agent.sh git push -u origin HEAD
tools/as-agent.sh gh pr create --title "fix(scope): subject" --body-file <body file>
```

The tool signs the app's sign-in, which lasts ten minutes, with `openssl` and the app's private key, and trades it at
GitHub for an installation token that lasts an hour. The command runs with that token: `gh` acts as the app, and
commits and merges are by `estim-os-agent[bot]`. Git gives the token to `https://github.com` and to no other host, and
asks no credential helper of the machine. Git refuses a remote that is not https. The tool prints no sign-in, token or
key.

The key is `~/.config/estim-os-agent/private-key.pem` with mode 600; `ESTIM_AGENT_KEY` names another file. The tool
refuses a key that others can read. The key never goes into the repository, a GitHub secret or a log.

The hook of Posts to GitHub refuses a push with force, a push not run under the tool, and a push of a commit that
another login made or committed. GitHub shows a commit under its author's login, whoever pushes it, so a plain
`git commit`, made with this machine's git identity, still shows under that login when the tool pushes it. It
also refuses a push from a repository it cannot tell, as after a `cd` it does not follow, to a `$` path, or with
`GIT_DIR` or `--git-dir`, and a push to a remote named by its URL or path in place of its name.

## Posts to GitHub

The hook is a net for a session that forgets the check. It is not a wall against a session that tries to get past it.

Claude Code runs `tools/check_post.py` before each shell command and each T3 tool that posts, as
`.claude/settings.json` sets. It finds each text that the call sends to GitHub with `gh issue`, `gh pr` or `gh api`,
also after a runner such as `tools/as-agent.sh` and inside `bash -c` or `eval`. It refuses the call, and gives back
each finding with its line, when:

- an issue's body or a comment on an issue breaks a rule of `tools/plain_text.py`. That is a check of form, which does
  not judge whether a text is true.
- the guard `$ESTIM_DATA/reviews/tools/github_text_guard.py` finds a private value in any text, or is missing. It holds
  the private values, so it stays out of the repository.
- it cannot find the text. Give the text as a file, `--body-file <file>` or `-F body=@<file>`. Write the file's path
  out in full, with no `$` or backtick, and write the file in an earlier command, as another part of the same command
  may change it.

The hook is off on GitHub's runners: where `GITHUB_ACTIONS` is `true` it passes every call in silence, before any
Python starts. The guard's list is not there, and `/discuss` posts its answer with `gh issue comment`. The check
there is the workflow of the next pull request, which reads each issue and comment once it is posted.

A call that posts nothing passes and prints nothing. A form of posting that no stored session command uses gets no
part in the hook. It does not catch:

- `gh` in a script file, a Python call or `ssh`, and `curl` to GitHub
- commit messages, branch names, `gh release`, `gh gist` and `gh label`
- the writing rules in the text of a GraphQL mutation, which the guard does read
- a file that a script changes without naming it in the command
- a valued flag at the end of a group of short flags, as `-cb <text>`
- `gh` inside `$(...)` or backticks within a word
- the script of `bash -lc`, `bash -ec` or `/bin/bash -c`
- a file that the command names outside `bash -c` or `eval` and posts inside it
- a flag between the group and the verb, as `gh issue -R o/r comment`
- a `cd` that ends with `&`, which the hook follows though the shell does not
- a shell that reads its script from a heredoc, a here-string or a pipe
- `pushd`, `popd`, and a `cd` after `{`, `if`, `then`, `do`, `!`, `command` or `builtin`, which the hook does not follow
  for a post
- a command that changes the posted file by naming its folder, as `cp bad.md sub`
- a glob in another part of the command, as `sed -i '' s/a/b/ *.md`
- a word with `$` that ends in a name other than the posted file's, as `cp bad.md "$F"`

The writing check by hand:

```
python3.12 -I tools/plain_text.py <file>
```

## Deploy

Estimators use the development deployment in Finland, Google Cloud's `europe-north1`: the app, the parts broker and
the reader's gateway on Cloud Run, PostgreSQL on Cloud SQL, each firm's files in a bucket of its own, and a reader
machine that starts when a reading waits. A merge to `main` builds the four images and deploys them there
(`.github/workflows/development.yml`). A change to the SQL, `deploy/managed/infra/` or the consumer unit reaches
Finland only by a reviewed apply, which the variable `APPLIED` records; until then the deploy stops before it builds.

- `deploy/managed/README.md`: the check, what each service keeps, the cost and the login
- `deploy/managed/reader.md`: the reader, the release and the deploys
- `deploy/recovery.md` and `deploy/historical-archive.md`: the recovery drills and the store of imported tenders

The AI gateways deploy on their own (`ai_gateway/README.md`, Deploy).

## Evaluate

```
.venv/bin/python -I eval/scorecard.py --check
.venv/bin/python -I eval/label.py <slug>
.venv/bin/python -I eval/compare.py ~/estim-os-data/runs/<slug>/<run_id> <step>
.venv/bin/python -I eval/typecheck.py ~/estim-os-data/runs/<slug>/<run_id>/bundle.json
```

`eval/scorecard.py` prints one table over the latest finished run of each test tender. A run is finished when its
result was built from the records now in its `calls/`. A run whose step was asked again with `--only`, or whose record
was changed by hand, is not judged until it is continued. `eval/label.py` labels no such run. The test tenders, the
baseline, the known misses, the known false flags and the answer keys are data, so they live in `$ESTIM_DATA/eval/`
and not in this repository. Only `eval/` reads them.

For each tender it prints how many E-nummer the documents print, and how many of them no product of the result
carries, with those numbers under the table. An E-nummer is a number of seven digits after an E-nr or E-nummer label.

For each tender it prints the entries of the list of what the tender asks, how many a post takes, how many the reading
set aside with a reason, and how many are open: work or material that no post takes and nothing set aside.

The same tender read twice gives another result, so the table also compares the newest three finished runs of each
tender: how many printed lines the entries of all of them cite, of those the entries of any of them cite. With one
run this row says `1 run`. It is not compared with the baseline.

For each known miss the scorecard says whether a quote of the result covers its place (cited), only the quote of an
open entry covers it (open), or neither (silent). For a tender with an answer key, made by hand from the firm's offer,
it counts the offer's rows that the result has and lacks, and the rows whose count differs from the posts that cover
them. Counts are compared only when the row and every such post are counted in pieces (`st`); other rows, lengths
among them, are not compared. Rows given the same posts agree when their sum equals the posts' sum; otherwise each row
agrees when its count equals that sum or the quantity of every one of the posts. Rows the key marks
`"overhead": true`, the firm's general cost such as its total labour, travel or fixing material, have no post in a
result: they are left out of every count. Matching rows with posts takes judgement, so `eval/label.py` asks a fresh
Claude Code session twice and stores both answers for the run, with a hash of the rows and posts it sent; the
scorecard counts a row as lacking only when both say so. `eval/label.py <slug>` asks only when the stored answers are
missing or made for other rows or posts.

For each known false flag, a contradiction that the tender does not contain, the scorecard says whether a flag of kind
`motstrid` in the result quotes each of its places. `--check` fails when more are held than in the baseline, and when
one names a tender that the test tenders do not list.

For each known hold, a place where today's results do what an estimator relies on and no other check sees, it counts the
cases the result holds, per kind: a range that a post of a count shows marked A, a contradiction flag that names a post
and quotes a stated total, and a flag that lists a missing sheet. A case is held when the quote of such an item covers
its place. Each range case needs a post of its own; one flag may list several sheets. The cases not held are listed
under the table. The known holds are data too, in `$ESTIM_DATA/eval/holds.json`. On a run built from other records than
the baseline, another reading, a range case not held fails only when it shows as a firm count: the posts that quote the
most of its lines, more than half of them, hold a count marked B. A reading that writes the work as a length, as hours
or in another post loses an estimator nothing; on 43 stored results 17 did that, and none showed a range firm.

With `--check` it exits non-zero when a count is worse than in the baseline, a count of known holds below it as above,
when a test tender has no finished run, when the newest run of a test tender with a report is not finished, when a run
has no labels, or labels made for other rows or posts, or when the known misses or holds name a tender that the test
tenders do not list; the failing line says what to do. It also compares what an estimator sees at a glance: the hours,
those marked A and R, the posts, flags, entries, contract terms, checklist, products and counted rows. The baseline
keeps the records its numbers were built from and a digest of each part of the result. A run built from the same records
must give each of these numbers exactly and each part unchanged, and a failing line names the part; a run built from
other records, another reading, fails when one of the numbers is half or less or double or more, which no reading of one
request has done. It needs the private data, so it runs on your machine and not in the check on the pull request.
