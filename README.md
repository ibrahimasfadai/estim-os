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
| `tests/` | the Python tests |
| `setup`, `dev` | the commands below |
| `deploy/` | puts the app on its own machine in Google Cloud behind https, and `main` on it when a deploy is started by hand, see Deploy |
| `tools/as-agent.sh` | runs a command as the agents' GitHub App, see Act as the agent |
| `tools/dev-gateway.sh` | gives a developer's machine the development AI gateway's address and token, see Commands |
| `tools/check_post.py`, `tools/plain_text.py`, `.claude/settings.json` | the check before a session posts to GitHub, see Posts to GitHub |
| `.github/workflows/check.yml` | the check on every pull request and every push to main; beside it, on pull requests, the job `faults` plants faults with mutmut in the Python lines the pull request changed (`.github/scripts/faults.py`) and lists in its log and summary the ones no test caught, red when mutmut fails |
| `.github/workflows/rehearse.yml` | on every pull request, makes the server on the runner and proves it |
| `.github/workflows/deploy.yml` | started by hand on `main`, puts the commit `main` was at then on the live server, and no merge starts it; a red one opens an issue that mentions the owner |
| `.github/workflows/development.yml` | each merge to `main` puts its images on the Finland development deployment and moves it back on a failed check; a commit whose SQL, `deploy/managed/infra/` or consumer unit differs from the commit the last reviewed apply recorded in `APPLIED` stops before building; a red one opens an issue, see `deploy/managed/reader.md`, Deploys |
| `.github/workflows/rollback.yml` | started by hand on `main`, puts the version that ran before the last deploy back on the server, never beside a deploy |
| `.github/workflows/golive.yml` | started by hand on `main` and approved by the owner, runs `deploy/golive.sh` in Google Cloud as the account `estim-golive`, and keeps what it says in the project's Cloud Logging |
| `.github/workflows/review.yml` | Claude reviews each new head of a pull request from a branch of this repository and comments each fault on its line once, not again on a later head; the job's summary holds "Reviewed <head>" and every fault, and the job is red without it, and so on a pull request that changes this file, which the Claude app refuses to run |
| `.github/workflows/dev-gateway.yml` | started by `tools/dev-gateway.sh`, seals the development AI gateway's address and token with that run's key |
| `.github/workflows/discuss.yml` | `/discuss` on an issue: Claude answers from the repository, a second model attacks the answer, the owner decides |
| `.github/workflows/nightly.yml` | each night on `main`, or started by hand there: mutmut plants faults in one part of the Python code, Claude says which of those no test caught are real gaps, a probe asks the web address from outside, and the issue that the variable `NIGHTLY_ISSUE` names is rewritten with it; red when mutmut or the probe failed or Claude wrote nothing, and then it comments on that issue, mentioning the owner |

## Commands

```
./setup                                                   # once, and after a dependency changes
tools/dev-gateway.sh                                      # once: the development AI gateway in $ESTIM_DATA/.env
./dev                                                     # the API on your data and the app, until Ctrl-C
.venv/bin/python -I tools/private_dev.py                  # private mode with a finished reading and every state
.venv/bin/python -I pipeline/run.py <tender dir> <slug>   # run a tender
```

`./setup` needs `python3.12` and `bun`. It makes `.venv` with `requirements.txt`, checked against its hashes as the
server installs it, and `requirements-dev.txt`, and installs the app's packages and the browser for the app's e2e
tests.

A run asks Gemini through an AI gateway (`ai_gateway/README.md`), which counts every request against its limits and
calls Vertex AI as its own identity. A developer's machine asks the development AI gateway, `ai-gateway-dev`; only the
app on the server asks the production one, so development never uses up an estimator's limit. `tools/dev-gateway.sh`,
run once with gh signed in, writes its address and token, `AI_GATEWAY_URL` and `AI_GATEWAY_TOKEN`, to
`$ESTIM_DATA/.env`: a workflow seals them with a key the script made for that run, and the script opens them here, so
the token is never shown. It writes nothing unless that AI gateway names itself `ai-gateway-dev` to that token.

`./dev` starts the API on `$ESTIM_DATA`, the app, which sends `/api` and `/b` to it, and the stand-in of Google's
log-in service, `tests/standin_identity.py`, which holds the accounts; then it prints the address to open and how to add
an account to the stand-in (Accounts in `api/README.md`). Ctrl-C stops all three. `API_PORT` (default 8787), `APP_PORT`
(default 5173) and `ID_PORT` (default 8785) change the ports.

`tools/private_dev.py` shows private mode as Finland runs it, with no model request. It starts PostgreSQL in a
temporary folder (`initdb` and `pg_ctl` on PATH), the API on it, the stand-in and the app, makes one invented firm
with one account, and prints how to log in and a link to each tender. One tender is a finished reading: today's code
builds it again from the answers of a stored run of the integrated reader, and it holds what a managed run keeps, the
bundle, the final citations and the cited pages. The default run is the reading of 19 Dec of the 402-page tender that
Finland read on 21 Dec; `--run` names another. The other tenders hold one reading each in every state the reading
screens tell apart: a file check or reading in the queue or running, a duplicate file, an upload not yet sent, a
cancelled reading and each kind of stop. No worker runs, the AI gateway's address is a closed local port, and the
process may reach only 127.0.0.1. Ctrl-C stops it and deletes everything it made. `--app-port` (default 5175),
`--api-port` (8777) and `--id-port` (8775) change the ports.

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
| `.env` with the production AI gateway's `AI_GATEWAY_URL` and `AI_GATEWAY_TOKEN`, `GOOGLE_CLOUD_PROJECT` and `IDENTITY_API_KEY`, on the server | `deploy/machine.sh` | `pipeline/read.py` and `api/serve.py`, for each variable not set in the environment |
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

Every pull request and every push to main runs `.github/workflows/check.yml` with no private data and no Google
login. The same commands, locally:

```
.venv/bin/ruff check . && .venv/bin/pyright && .venv/bin/vulture
.venv/bin/python -I -m pytest -q -p no:cacheprovider tests
cd app && bun run typecheck && bun run lint && bun run unused && bun run test && bun run validate && bun run e2e:live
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

The firm opens the app on the live server, one machine in Google Cloud, in the AI gateways' project and region
(`europe-north1`). The development server is a second machine there, set up the same way, at `dev.<host>`, which calls
the development AI gateway (`ai_gateway/README.md`, Two AI gateways). On each, `api/serve.py --public` listens on
127.0.0.1:8787 as the user `estim`, which cannot write the code, and starts the readings; they write on disk nothing but
their data. Caddy takes https on 80 and 443 with a certificate it gets by itself; the data is on a disk of its own and
only `estim` reaches it. In Cloud Shell, signed in as an owner of the project, with the host name the firm will use:

```
[ -d estim-os ] || git clone https://github.com/<owner>/estim-os.git
cd estim-os && git checkout main && git pull --ff-only
deploy/golive.sh --print estim.example.se    # the commands it would run, and it runs none
deploy/golive.sh estim.example.se
```

`deploy/golive.sh` puts its clone's commit on the development server, so it stops before it asks Google anything unless
that commit is `main`'s newest on GitHub; the second line brings a clone Cloud Shell kept from an earlier day there. It
asks nothing, and stops before it makes anything when either AI gateway is missing. It makes what is missing and changes
nothing that is right: the API key `estim-login`, which reaches Google's log-in service only, kept in the secret
`identity-api-key`; the log-in's settings (below); the network `estim` with two rules, 80 and 443 from anywhere and 22
only from IAP's `35.235.240.0/20`; a snapshot each night of each data disk, kept 14 days in the region; the deploy
account `estim-deploy` with its log-in from GitHub (below); the account `estim-golive` with its log-in from GitHub for
`golive.yml` (below); and the outside check (below). Google may not see a new account for a minute or more, so each
grant asks again every 5 s while Google says it does not exist, and stops the run after 5 minutes (`deploy/known.sh`);
a run again goes on from what it made. Then each server, from the same steps with its name as the only
difference, `estim` for the live one and `estim-dev` for the development one: the identity `<name>-server`, which may
read its AI gateway's caller token (copied from that AI gateway once, into the secret `ai-gateway-token` for the live
server and `ai-gateway-dev-token` for the development one) and the secret `identity-api-key`, read the accounts and the
log-in's settings, and add a file to its own bucket `<project>-<name>-backups`, and nothing else; that bucket, in the
EU, private, each file deleted after 30 days; the fixed address `<name>`; the disk `<name>-data`; and the machine
`<name>`. The development machine goes in the live one's zone. Then it runs `deploy/machine.sh` on the live server only
when that runs no version yet, so a version the live server runs stays, and on the development server each time.
`deploy/machine.sh` installs the commit it is run from and keeps the host, the repository, the bucket, the AI gateway's
address and its token's secret in `/etc/estim/deploy`, so a run changes none of those on a live server that runs a
version. To give it a new host name or repository address, set `HOST` or `SOURCE` in that file on the machine and run
`sudo bash /opt/estim/current/deploy/machine.sh $(basename $(readlink /opt/estim/current))` there: it puts the version
it runs in place again with them, as a deploy does, so not while a reading runs. `deploy/golive.sh` prints the two
addresses, the machines' zone, and the Actions secrets of the deploy and of `golive.yml` as `gh secret set` lines; none
is a key. Set them as an admin of the repository. Point the host name at the live server's address and `dev.<host>`
at the development server's, each with an A record; once a name resolves, Caddy gets its certificate. Once the script
has run in Cloud Shell, `golive.yml` runs it from GitHub (below).

The outside check is Google's uptime check `estim`, of the live server alone: each minute, from each of Google's
regions, it asks `https://<host>/api/projects` on a valid certificate and wants 401, which only the server gives; Caddy answers 502 when
the server does not. When two regions or more see it fail for 4 minutes, the alerting policy `estim` mails the owner,
and again when it answers; with Google's own delays that is about 7 minutes, and at most about 13, plus the mail's way.
A deploy's restart, under 3 minutes, mails no one. It mails `ALERT_EMAIL`, by default the account that runs the script,
and from `golive.yml` its secret: `ALERT_EMAIL=<email> deploy/golive.sh <host>`. It sees a stopped server, one that
cannot start, and Caddy down, but not a full data disk, as the server answers 401 without reading it. A run sets back
the check and the policy when they were changed in the console.

From then on a merge to `main` changes nothing on the live server. It changes when someone starts a deploy by hand
(Actions, **deploy**, **Run workflow** on `main`), and nobody opens Cloud Shell for it:
`.github/workflows/deploy.yml` runs `deploy/ship.sh`, which runs `deploy/machine.sh <commit>` on the machine as the
deploy account. The check is not run again: `main` takes a commit only through a pull request whose check passed. The
commit gets a folder of its own, `/opt/estim/releases/<commit>`, made while the server runs: the code, the Python
packages `requirements.txt` pins and no other, each checked against the sha256 the file holds, and the app, built
with the packages `app/bun.lock` pins, which are deleted once it is built. A failure up to there, such as a download
or a hash that does not match, leaves the server running as it was. Then the deploy backs up, stops the server, points
`/opt/estim/current` at the new folder and `/opt/estim/previous` at the one that ran, and starts it: the app is away
for that restart alone. While a reading runs it changes nothing, and its run is red and says so; once the reading has
ended, start it again by hand for `main` (Actions, **deploy**, **Run workflow**), which deploys `main` as it is. At
its end it asks the server on 127.0.0.1:8787: when that does not answer within 30 s, it points the links back, starts
the version before, and is red. Its last line names the AI gateway the app on the server reaches: the one at the address
in the server's `.env` answers the token there `GET /name`, and the deploy is red unless that is `ai-gateway`, the
production one. A 404, a 504 or no answer is asked again for 4 minutes, the time Cloud Run gives an instance to start. It keeps the two folders the links name and deletes the others. A red deploy opens an
issue that mentions the owner, so the GitHub app on the owner's phone pushes it. One deploy runs at a time, and it deploys the commit `main` was at when it was started. When a merge landed since, it
changes nothing and is red: an older commit never lands over a newer one, and the live server never takes a commit
that was not on `main` at the start. Start it again for the newer one. The run's log is public: the secrets keep the project, the zone and the account out of
it, and what the machine prints goes only to its journal (`sudo journalctl -t estim-deploy`).

When `ai_gateway/` changed since the version the live server runs, put `main` on the production AI gateway first
(`ai_gateway/README.md`, Deploy): the new reader may send a request the older AI gateway refuses, and every reading
then stops.

To go back to the version before, nobody signs in to Google or to the machine: in GitHub, Actions, **rollback**, **Run
workflow** on `main`. `.github/workflows/rollback.yml` runs `deploy/rollback.sh`, which runs `sudo estim-rollback` on
the machine as the deploy account, reached as a deploy reaches it. It swaps `current` and `previous` and starts the
server on the version before, and the run's log says in one line which commit runs and which is the version before; run
again, it goes forward. It is red when there is no version before, and then changes nothing, and when the version before
does not answer within 30 s, which a run again undoes. It waits in the deploy's own group, so it never runs beside a
deploy: started while a deploy runs, it waits for it. Of the deploys and rollbacks waiting, only the one started last
runs, so a deploy started while a rollback waits takes its place, and a rollback started while a deploy waits takes that deploy's
place: `main`'s newest commit then lands with the next start of **deploy**. On the machine
(`gcloud compute ssh estim --zone <zone> --tunnel-through-iap`), `sudo estim-rollback` does the same by hand. A reading
goes on to its end on the code it started with. Every version reads the same data in `/srv/estim`, and going back leaves
it as it is, so the version before reads what the newer one wrote. A commit that changes how the data is kept, a table
of `estim.db` or a file of a run, says whether the version before still reads it; where it does not, going back needs
the data as it was too: `estim.db` from the backup the deploy made before it stopped the server (below), the runs from
the disk's snapshot, and what changed since is lost. The next deploy goes over a rollback as over any other version.

Each time a version starts and answers, by a deploy or by a rollback, the code it runs builds each finished result on
the server again from the intake and the answers its run holds, while the server answers: `deploy/rebuild.py`, as the
unit `estim-rebuild` with the server's limits. So a deployed fix in `pipeline/check.py` reaches the results already
stored; a fix that needs a new answer or a new intake does not. It asks the model nothing, also when a step's request
differs from its record. A result built the same is not written. One built otherwise is put in place a file at a time,
each in one rename, `bundle.json` last, and each file it replaces is kept in the run's `replaced-<time>/`. A result
stays as it is when the code cannot build it, as a run made before its records were kept, when it would lose a key that
an estimator's stored change points to, while a reading holds its run, and when putting it in place fails, as on a full
disk: then the files already put in place are taken back, and the other runs go on. A change sent while it checks the
keys and puts a result in place waits; an override or a sign-off is then checked against the new result, as `api/`
checks those two kinds against any result. A change of another kind is stored as sent, as before, so one from a page
loaded before the rebuild can name a part the new result lacks. The deploy's log, and the rollback's, say its counts
alone in a second line; what it did to each run is in the machine's journal (`sudo journalctl -u estim-rebuild`). A
version from before `deploy/rebuild.py` builds none, so a rollback to it leaves each result as the newer version built
it. On the machine, `sudo systemctl start estim-rebuild` runs it by hand.

GitHub gets the deploy account's token without a key, by Workload Identity Federation: Google trades GitHub's token of
a run for it only when the run is a push to `main` of this repository, or a start by hand on `main`, by the condition
on the provider `estim-os-main` of the pool `github`. It names the repository by its id, which stays when the
repository is renamed or moves to another owner, as its secrets do. The account may log in to the machines `estim` and
`estim-dev` as root through IAP, granted on each machine, act as `estim-server` and `estim-dev-server`, which a log-in
to a machine with that identity needs, and read the project's settings, the one grant on the project, as `gcloud
compute ssh` reads them. It reads no secret, bucket or account itself. As root on a machine it can do all that server
can: read its two secrets, the accounts and the data, add to its bucket, and change the code that takes the passwords.
When the repository moves to the firm's organisation, run `deploy/golive.sh` once from a clone of its new address, so
the development server fetches from there, set the live server's `SOURCE` as above, and allow
`google-github-actions/auth` if the organisation limits actions. The deploy, like the machine, reads the repository
without a login, so it must stay public.

A change in Google, a new step of `deploy/golive.sh` or a setting it sets back, needs no Cloud Shell:
`.github/workflows/golive.yml` runs the script from GitHub once the owner approves. In GitHub: Actions, **golive**,
**Run workflow** on `main`; then on the run's page **Review deployments**, tick **golive**, **Approve and deploy**. It
starts by hand only and runs only on `main`. Its first job stops the run unless the environment `golive` waits for the
owner's approval alone and takes `main` alone, as GitHub makes an environment a job names anew, with no rules, when it
is gone. Only an admin of the repository sets those rules, once, before its secrets. The owner both starts and approves,
so the owner's own approval counts. `<owner-id>` is the owner's number, which `gh api users/<owner> --jq .id` gives:

```
echo '{"prevent_self_review": false, "reviewers": [{"type": "User", "id": <owner-id>}], "deployment_branch_policy":
  {"protected_branches": false, "custom_branch_policies": true}}' |
  gh api -X PUT repos/<owner>/estim-os/environments/golive --input -
gh api -X POST repos/<owner>/estim-os/environments/golive/deployment-branch-policies -f name=main -f type=branch
```

Its second job runs `deploy/golive-run.sh` as the account `estim-golive`, which Google gives only to a job of this
repository, by its id, on `main`, of `golive.yml` on `main`, started by hand, in the environment `golive`: the condition
on the provider `golive`, in a pool of its own, and a grant to the one subject such a job has. A push, a pull request, a
fork, another workflow or branch, or a job outside the environment gets nothing, and the deploy account's runs reach
nothing in that pool. `estim-golive` may do all that the script does, and as that includes granting roles on the
project, it may give itself any other: it is an owner of the project in all but the name. It is not Owner itself, which
Google grants only in its console to a project that is in no organization. The owner's approval is what holds it. A run
that reaches a step whose role it lacks stops there, red, and says the step; what the steps before it made stays, and a
run again changes nothing that is right. Add the role to `RUNNER_ROLES` in `deploy/golive.sh`: the next run grants it in
step 2, before the step that needs it, but Google takes typically 2 minutes and at times 7 or more to apply a grant, so
that run may stop at the same step once more. The run's log is public and the script names the project, the zone, the
address, the accounts and the email, so `golive-run.sh` shows none of it. All the script says goes to the project's
Cloud Logging, the log `golive` (Logs Explorer, `logName="projects/<project>/logs/golive"`), which only those who may
see the project read, and the run's log says one line of its own. It reads the Actions secrets `DEPLOY_PROJECT` and
`PROBE_HOST`, and in the environment `GOLIVE_PROVIDER`, `GOLIVE_ACCOUNT` and `ALERT_EMAIL`, and stops at once, having
changed nothing, when one is empty. It asks GitHub's API with the run's own token, which only reads, as GitHub answers a
runner's address 60 calls an hour without one. When Google gives the run no token for `estim-golive`, it says so in its
own line and runs nothing; look then at the provider's condition, its grant to the job's subject and the two secrets of
the environment. The key a runner makes to reach the machine ends on `estim-golive` after an hour, as the deploy's does;
the owner's key in Cloud Shell keeps no end. A run approved after `main` moved on changes nothing and says to start it
again, as the script puts its commit on the development server. While a reading runs there, its last step changes
nothing on it and the run is red; its steps in Google are done, so start it again once the reading has ended. One runs at a time. Like
a run in Cloud Shell, it does not wait for a deploy that runs at the same time.

The live machine and its disk go in one zone, the first of `europe-north1-a`, `-b` and `-c` that has a machine to give,
and the development machine and its disk in the same zone. When Google answers that a zone has none
(`ZONE_RESOURCE_POOL_EXHAUSTED`), the script says so, leaves the blank disk it made there unused, as it deletes nothing,
and tries the next zone the machine may go to. Any other failure stops it. Once a machine is made, every run goes to it
in its zone and labels its disk `estim=data`. If a machine is gone, the script makes it again only in the zone of its
disk with that label, which holds the data, and it stops if two zones have one; made again, it runs no version, so it
takes the commit. It does not go by the disk's last attach: Google stamps that on the disk a create names even when it
refuses the create for a full zone.

The log-in is Google's: Firebase Authentication, which Google Cloud calls Identity Platform (Accounts in
`api/README.md`). `deploy/golive.sh` sets it up through Google's API as the one who runs it, whose access token goes to
`curl` on stdin and is never printed. Where Google has no log-in for the project it switches Identity Platform on; then,
in one request (Admin v2 `projects.updateConfig`), it turns on email and password as the one way in, turns off sign-up
and deletion by the user in the same step, so there is no moment when anyone could make an account of their own, and
sets the password policy: at least 8 characters, required, also at sign-in. What the request leaves out stays as it
is, and a run that finds these settings so changes nothing and says so; one changed in the console is set back at the
next run. `deploy/machine.sh` writes the project's id and the API key into `/srv/estim/.env`. Before each log-in the
server checks that sign-up is off and the policy holds; while it does not, it sends no password to Google, refuses
every log-in, and its log says what is missing (`sudo journalctl -u estim` on the machine).

What is left is the people, in a browser, signed in as an owner of the project. The owner adds, blocks and removes them
in the Google Cloud console, Identity Platform, **Users**: **Add user** with the person's email and a password no one
is told, disable to block, **Delete** to remove. Tell a new person to open the app and choose "Första gången, eller
glömt lösenordet?": Google mails them a link to its page, where they choose a password of at least 8 characters. A
person blocked or deleted is out within a minute. Optional: the name Google's emails are sent under, the public-facing
name in the Firebase console's project settings, which is the firm's to choose and so not the script's.

Every day, and before each deploy, `estim-backup.timer` runs `deploy/backup.sh`: a backup in `/srv/estim/backups` and a
copy in the bucket, each deleted after 30 days. The bucket's copy brings back `estim.db` as it was that day, every
change the estimators made, for 30 days and even with the machine and its disk gone, but not the uploaded tenders or
their readings; no one stays logged in, and the accounts are Google's. The disk's snapshot brings back the whole disk
as it was that night, the tenders, the readings and `estim.db` together, for 14 days: make a disk from it
(`gcloud compute disks create`, `--source-snapshot`) and put it in place of `estim-data`. The development server's
backups go to its own bucket, `<project>-estim-dev-backups`, and each of its snapshots names its own disk,
`estim-dev-data`, as its source, so nothing it writes is in the live server's. To restore the live server's `estim.db` from the bucket, in Cloud Shell
and then on the machine:

```
gcloud storage cp gs://<project>-estim-backups/estim-<time>.db .
gcloud compute scp estim-<time>.db estim:. --zone <zone> --tunnel-through-iap
sudo install -o estim -m 600 estim-<time>.db /srv/estim/backups/ && sudo systemctl stop estim
sudo estim restore /srv/estim/backups/estim-<time>.db && sudo systemctl start estim
```

Every pull request rehearses the machine on a runner of its own, a fresh Ubuntu machine:
`.github/workflows/rehearse.yml` runs `main`'s own `deploy/machine.sh --rehearse`, which uses Caddy's own certificate
for `localhost`, the invented runs and no Google, and `deploy/rehearse.sh` deploys the pull request's commit over it
as a deploy will, proves the server through `https://localhost`, with the stand-ins of the AI gateway and Google's
log-in, and deploys again with `deploy/ship.sh` as `deploy.yml` does: under a reading, after a rollback, a commit whose
server does not start, a lock with a hash changed, and a commit after it whose check builds each result otherwise,
which must build the stored results again. It rolls back with `deploy/rollback.sh` as `rollback.yml` does: under a
reading, with no version before, to a version whose server does not start, and from that last commit, which must build
the results back byte for byte. It says
how many seconds each deploy left the server without an answer, by a probe each second. A second runner installs the
pull request's commit on a machine that has nothing yet, as `deploy/golive.sh` does on a new one.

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
