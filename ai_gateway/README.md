# AI gateway

Every model request of estim-os goes through the AI gateway, what others call an LLM gateway: a small service on
Cloud Run. It counts what each request costs against a limit per day and a limit per month, and refuses when one is
reached or the owner has paused it. It calls Vertex AI as its own identity, so no Google login is needed where the
agents work.

| File | What it is |
| --- | --- |
| `serve.py` | the service: the model route, the page, the counts |
| `model_prices.json` | USD per million tokens of input, cached input and output, per model and start date |
| `fake.py` | Firestore, the metadata server, Vertex AI and GitHub, faked for the tests and a local run |
| `golive.sh` | go-live, run once by the owner |
| `Dockerfile` | the image Cloud Run builds from this folder |

## How a request goes

`POST /generate/<model>` takes a generateContent body. The caller sends `Authorization: Bearer <AI_GATEWAY_TOKEN>` and
names its run and step in `X-Run` and `X-Step`. The reader (`pipeline/read.py`) does this with `AI_GATEWAY_URL` and
`AI_GATEWAY_TOKEN` from `$ESTIM_DATA/.env`.

1. Paused: refuse.
2. countTokens gives the prompt's tokens. The worst case is those tokens at the input price plus the request's
   `maxOutputTokens` at the output price. The answer's thinking counts within `maxOutputTokens`.
3. The worst case is added to today's and this month's `used`, and the same commit returns `spent`. If `spent` plus
   the worst case passes a limit, the request can never fit there: the AI gateway takes the hold back and refuses. If
   only the holds of requests under way make `used` pass, it takes the hold back and answers a plain 429 with
   `Retry-After`: the request fits once those are answered.
4. Vertex AI answers. The real cost from `usageMetadata` replaces the hold: uncached input, cached input, and answer
   plus thinking, each at its own price. The answer goes back unchanged.

A refusal is HTTP 429 with the header `X-AI-Gateway: refused` and a text that tells the caller to stop. It holds no
amount. The reader stops the run at once and tries nothing again; `--run-id` continues it later. A 429 from Google
reaches the caller as Google gave it, without the header, and the reader tries it again as before. The plain 429 with
`Retry-After` is the AI gateway's wait: the reader waits that long and asks again without counting a try, four hours
at most in all, and no notice is sent.

The day and the month are Stockholm's. Today's limit resets at midnight by itself.

## The counts

Firestore, the database `ai-gateway`:

| Document | Fields |
| --- | --- |
| `days/<yyyy-mm-dd>`, `months/<yyyy-mm>` | `used` (spent plus holds), `spent`, and for a day `raised` |
| `gateway/control` | `paused` |
| `lines/<id>` | one per request: time, model, run, step, status, tokens by kind, cost, and `refused` |
| `notices/<key>` | that the phone was told this level today or this month |

Firestore, because it keeps the counts across restarts and deploys, needs nothing run beside it, and changes a count
by an increment it applies itself. A commit returns the value after the increment, so of two holds made side by
side, the one that passes the limit sees that. No count is read and then written back. Sixteen holds sent at once to
the Firestore emulator each saw a different total, 1 to 16. The AI gateway keeps no request body and no answer.

A hold whose request never settles stays in `used` for the rest of the day and of the month. That happens only when the
AI gateway stops while a request is in flight; requests that need its room then wait, and the reader stops after four
hours.

## The page

`/` on a phone: today against today's limit, the month against its limit, requests of the last 15 minutes by run and
step, and whether the AI gateway is open. Pause and Resume, and Raise, which adds `DAY_STEP` to today's limit once. The
page takes the cookie that signing in with `PAGE_KEY` sets; `AI_GATEWAY_TOKEN` does not open it.

## The phone

At 80 % of today's limit, at the first refusal at today's limit, and at the first refusal at the month's limit, the AI
gateway starts the workflow `.github/workflows/ai-gateway-notify.yml` with the level. The workflow comments on the
pinned issue `AI_GATEWAY_ISSUE` as github-actions[bot] and mentions the owner, and the GitHub app pushes it. The
repository is public, so the comments are public; they hold no amount. A level is told once, also across restarts.
Raising today's limit makes its 80 % and its refusal new levels.

## Settings

All are Cloud Run environment variables, set by `golive.sh`: `AI_GATEWAY_TOKEN`, `PAGE_KEY`, `DAY_LIMIT`, `MONTH_LIMIT`,
`DAY_STEP` (kronor), `SEK_PER_USD`, `GOOGLE_CLOUD_PROJECT`, `VERTEX_LOCATION` (default `eu`), `GITHUB_REPO`,
`GITHUB_TOKEN` (fine-grained, this repository, Actions: read and write). To change one later:

```
gcloud run services update ai-gateway --region europe-north1 --update-env-vars DAY_LIMIT=<kronor>
```

`FIRESTORE_HOST`, `VERTEX_HOST`, `TOKEN_URL` and `GITHUB_API` point the AI gateway elsewhere, for a local run.

## Run it locally

```
.venv/bin/python -I ai_gateway/fake.py 8812 &
FIRESTORE_HOST=http://127.0.0.1:8812 VERTEX_HOST=http://127.0.0.1:8812 GITHUB_API=http://127.0.0.1:8812 \
TOKEN_URL=http://127.0.0.1:8812/computeMetadata/v1/token AI_GATEWAY_TOKEN=caller PAGE_KEY=page-key-for-a-local-run \
DAY_LIMIT=<kr> MONTH_LIMIT=<kr> DAY_STEP=<kr> SEK_PER_USD=<rate> GOOGLE_CLOUD_PROJECT=local GITHUB_REPO=o/r GITHUB_TOKEN=x \
PORT=8811 .venv/bin/python -I ai_gateway/serve.py
```

Then `AI_GATEWAY_URL=http://127.0.0.1:8811 AI_GATEWAY_TOKEN=caller .venv/bin/python -I pipeline/run.py <tender> <slug>`,
and open http://localhost:8811. The fake model answers `{}` to every step.

## Go-live

Merge first: the workflow must be on `main` before GitHub can start it. Stop every agent. Then:

1. Make a fine-grained GitHub token: this repository only, Actions: read and write, nothing else.
2. `ai_gateway/golive.sh`. It switches on Cloud Run, Cloud Build, Artifact Registry, Firestore and Vertex AI. It makes
   the Firestore database `ai-gateway`, and the identity `ai-gateway@<project>` with a role that holds only
   `aiplatform.endpoints.predict`, plus `roles/datastore.user`. It deploys this folder, asks for the limits and the
   keys, writes `AI_GATEWAY_URL` and `AI_GATEWAY_TOKEN` to `$ESTIM_DATA/.env`, and makes and pins the issue.
3. Open the printed address on your phone, sign in, add it to the home screen.
4. Check that a reading stops on the AI gateway's refusal. This also sends today's refusal notice to your phone, so it
   proves the phone too, and today it is not sent again:

   ```
   gcloud run services update ai-gateway --region europe-north1 --update-env-vars DAY_LIMIT=0
   .venv/bin/python -I pipeline/run.py <a small tender> <slug>
   ```

   It must stop at the first request with `stopped: Model requests are closed for today. Stop the work ...` and
   `rerun with --run-id ...`. countTokens is free, so this costs nothing. Set `DAY_LIMIT` back to your limit.
5. Take the Google login away from the Mac user the agents run as, and check that a direct request fails:

   ```
   gcloud auth revoke --all
   gcloud auth application-default revoke
   gcloud auth print-access-token                     # must fail
   curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' \
     -d '{"contents":[{"role":"user","parts":[{"text":"hej"}]}]}' \
     https://aiplatform.eu.rep.googleapis.com/v1/projects/<project>/locations/eu/publishers/google/models/gemini-4-neon:countTokens
   ```

   The last must print 401. From here on, change the AI gateway from Cloud Shell in the console, not from this Mac user.
   The limit holds only while no Google login and no Gemini API key are where an agent can read them.

If the deploy stops on a Cloud Build permission, grant the role the error names to the account it names, and run
`golive.sh` again.
