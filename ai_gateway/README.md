# AI gateway

The managed gateway rejects file and model requests until a worker can prove access to a current attempt.
A caller token, a run name and a SHA-256 digest grant no access to managed files.
The reader protocol below applies only to the pilot bucket `<project>-ai-gateway-files`.

Every model request of estim-os goes through the AI gateway, what others call an LLM gateway: a small service on Cloud
Run. It counts what each request costs against a limit per day and a limit per month, and refuses when one is reached or
the owner has paused it. It counts in US dollars, as Google prices the models (`model_prices.json`), so the count is the
price list times the tokens and no exchange rate comes into it. It calls Vertex AI as its own identity, so no Google
login is needed where the agents work. It keeps the files of the tenders it is asked about for 7 days, so a request
names them and does not carry them. The same code runs as two AI gateways, production and development, each with its
own token and limits (Two AI gateways).

| File | What it is |
| --- | --- |
| `serve.py` | the model routes, files, owner page and counts |
| `model_prices.json` | USD per million tokens of input, cached input and output, per model and start date |
| `fake.py` | Firestore, Cloud Storage, the metadata server, Vertex AI and GitHub, faked for the tests and `./dev`, with the answers to the invented tender in `tests/tender` |
| `golive.sh` | go-live, and the one run that lets GitHub deploy the AI gateway |
| `golive-dev.sh` | makes the development AI gateway beside the production one, see Two AI gateways |
| `deploy.sh` | puts a commit's code on the live AI gateways, the one way code gets there |
| `build.sh` | builds the image of a commit's own files of this folder, the one set of build lines |
| `try.sh` | builds the image with `build.sh`, starts it with made-up settings and asks its commit, see Deploy |
| `Dockerfile` | the image `build.sh` builds from this folder |

## How a request goes

`POST /generate/<model>` takes a generateContent body. The caller sends `Authorization: Bearer <AI_GATEWAY_TOKEN>` and
names its run and step in `X-Run` and `X-Step`. The reader (`pipeline/read.py`) does this with `AI_GATEWAY_URL` and
`AI_GATEWAY_TOKEN` from `$ESTIM_DATA/.env`. The AI gateway checks the token before it reads the body, and reads no body
longer than the route takes: 4 MiB on this route, over ten times the largest request the reader had sent by 15 Dec
2026, and 16 MiB, the reader's piece, on the file routes. A longer one gets HTTP 413 unread.

1. A request of another shape than the reader's gets HTTP 400 and one sentence that says what is wrong, and nothing is
   held, counted or asked. The reader's shape: `contents` is one turn, `{"role": "user", "parts": [...]}`, each part
   `{"text": ...}` or `{"inline_data": {"mime_type": ..., "sha256": ...}}`; `generationConfig` holds `maxOutputTokens`,
   a whole number from 1 to 131072. Optional fields are `responseMimeType`, `thinkingConfig` with `thinkingLevel`,
   and `responseSchema` for `application/json`. The [Vertex schema](https://docs.cloud.google.com/gemini/platform/models/capabilities/control-generated-output)
   must describe an object with properties. The gateway checks each type and its allowed fields, requires distinct
   property names, and limits the schema to 16 levels and 64 KiB of serialized JSON.
   The reader may send lowercase thinking levels. The gateway sends `LOW`, `MEDIUM` or `HIGH` to GenerateContent.
   [Hydrogen](https://docs.cloud.google.com/gemini/platform/models/guides/gemini-4-hydrogen)
   and [Neon](https://docs.cloud.google.com/gemini/platform/models/gemini/4-neon) also accept `XHIGH`.
   Beside them a request may hold `continuationToken`, the token the last segment of an answer ended
   with. Each segment holds up to 65,536 output tokens
   ([Carbon](https://docs.cloud.google.com/gemini/platform/models/gemini/4-carbon) allows 32,768 without streaming).
   The reader asks for the next with the same
   request and that token. `tests/test_rerun.py` checks every request of a reading against it.
2. Paused: refuse.
3. The request names each file of the tender as `{"inline_data": {"mime_type", "sha256"}}`. If the AI gateway lacks one
   (see The files), it answers HTTP 409 with the header `X-AI-Gateway: missing` and a text that names each it lacks;
   it asks nothing and counts nothing. Otherwise it puts each in as `{"fileData": {"mimeType", "fileUri":
   "gs://<bucket>/<sha256>"}}`, the form Vertex AI's generateContent and countTokens take for a file in Cloud Storage.
4. The gateway holds the most one invocation can cost, including thinking. For Gemini 4 the prompt, output
   and thinking share 1,048,576 tokens. Let `n` be the smaller of `maxOutputTokens` and the non-streamed
   segment limit, 65,536 on [Neon](https://docs.cloud.google.com/gemini/platform/models/gemini/4-neon)
   and Hydrogen or 32,768 on Carbon. Each output token displaces at most one input token and costs more.
   The maximum therefore charges `n` output tokens and up to `1,048,576 − n` input tokens at the highest
   applicable input rate. Flash retains its separate input and output limits.
   Files, continuations, schemas and every pilot call use the full applicable input bound. In particular,
   each continuation can include prior output in its prompt and gets a new reservation.
   Gemini 4 pilot, schema and long requests use
   [v1beta1 support for continuations](https://docs.cloud.google.com/gemini/platform/models/gemini/4-hydrogen)
   from the first segment. Each segment has its own reservation and bill.
5. Each hold 30 minutes old lapses (see The counts). Then the AI gateway reads today's and this month's counts. If
   `spent` plus the worst case passes a limit, the request can never fit there: it refuses. If only the room `held`
   for requests under way makes it pass, it answers a plain 429 with `Retry-After`: the request fits once those are
   answered. Either way it writes no count. Otherwise it adds the worst case to `held` and writes the request's hold.
6. Vertex AI answers. The real cost from `usageMetadata` replaces the hold: uncached input, cached input, and answer
   plus thinking, each at its own price. The answer goes back unchanged.

A refusal is HTTP 429 with the header `X-AI-Gateway: refused` and a text that tells the caller to stop. It holds no
amount. Even if Firestore fails to confirm the refusal line, the caller still gets the stop.
The reader stops the run at once and tries nothing again. `--run-id` continues it later. A 429 from Google
reaches the caller as Google gave it, without the header, and the reader tries it again as before. The plain 429 with
`Retry-After` is the AI gateway's wait: the reader waits that long and asks again without counting a try, four hours
at most in all, and no notice is sent.

The day and the month are Stockholm's. Today's limit resets at midnight by itself.

Ordinary text-only first requests without a schema still use [countTokens](https://docs.cloud.google.com/gemini/platform/models/capabilities/get-token-count)
to narrow the input bound. A missing, invalid or contradictory count stops the call before dispatch.
Google explicitly describes media counts as estimates. For plain text, the gateway assumes the count covers
the submitted text. A higher actual bill would be charged in full and marked `over_hold` and could exceed
the day or month near its limit. There is no documented margin to add to that count. The pilot never uses
this assumption.

## Questions, embeddings and the reading pilot

The same caller headers, pause, day and month apply on both text routes. The gateway accepts only the named model
on its own route. Both replies include `usage` with an integer `prompt` and zero `cached`, `output` and `thoughts`.

- `POST /decisions/gemini-decision-2` accepts `{"text":"shared","questions":{"K1":"Does K1 require work?"}}`.
  The gateway sends 1 to 1,000 named `noul` questions to
  [Decisions](https://docs.cloud.google.com/gemini/platform/models/capabilities/decisions/developer-guide)
  under the project and location. Each [question ID](https://docs.cloud.google.com/gemini/platform/models/capabilities/decisions)
  matches `[A-Za-z0-9_-]{1,64}`. The whole provider body is limited locally to 262,144 UTF-8 bytes.
  `probabilities` must have the exact question IDs once each, with values from zero to one. The reservation covers
  [262,144 input tokens](https://docs.cloud.google.com/gemini/platform/models/gemini/decision), including the questions.
  A safety block in `prompt_feedback` returns HTTP 422 with no provider text or probabilities. Stop without retrying.
- `POST /embed/gemini-embedding-2` accepts `{"text":"one row"}` of up to 8,192 UTF-8 bytes. The gateway sends one
  [embedContent request](https://docs.cloud.google.com/gemini/platform/models/embeddings/get-multimodal-embeddings)
  for one `vector` of [3,072 values](https://docs.cloud.google.com/gemini/platform/models/gemini/embedding-2).
  It rejects truncated input and zero or nonfinite vectors. It holds 8,192 input tokens. Only an EU embedding
  request answered with HTTP 404 can try global, with its own reservation and line.

The [Google Cloud Standard rates](https://cloud.google.com/model-garden/pricing) in `model_prices.json` are USD per
million tokens. The EU price for Decision 2 is $0.11 for shared input and questions together. The global price is
$0.10. Embedding 2 costs $0.20 for online text input. Neither has a separate output or per-question charge.
Generation rows from 18 December 2026 use non-global rates by default, with global overrides. Earlier generation
rows stay in the table for history. Settled dollar amounts never change. The request line records the model,
location and price row's start date. From 12 January 2027, [default cache writes](https://docs.cloud.google.com/gemini/platform/models/capabilities/context-caching)
on Hydrogen and Neon cost 1.25 times standard input. The gateway does not accept a custom cache lifetime.
It reserves that higher rate and counts uncached input at that rate as an upper bound, since this receipt
does not separate writes from other uncached input. Such lines carry `cache_bound`. Cache hits keep their own rate.

For a 131,072-token request with files, the EU maximum per invocation is as follows. Four long Hydrogen
requests can reserve $8.650752 together in December. With the January cache-write rates, the fourth must wait
or stop if the other three used their full reservations.

| Model | Input tokens at the maximum | Output including thinking | 18 December 2026 | 12 January 2027 |
| --- | ---: | ---: | ---: | ---: |
| Gemini 4 Neon | 983,040 | 65,536 | $4.325376 | $5.136384 |
| Gemini 4 Hydrogen | 983,040 | 65,536 | $2.162688 | $2.568192 |
| Gemini 4 Carbon | 1,015,808 | 32,768 | $5.1904512 | $5.1904512 |

Send `X-Experiment: reading-200-v1` on every pilot request, including capability checks, retries and continuations.
All runs and all three operations share a cumulative limit in addition to the day and month. The pilot uses `DEV_PILOT_LIMIT`
when both `K_SERVICE` and `FIRESTORE_DATABASE` are `ai-gateway-dev`. It stays at $10 everywhere else, including
production. Requests without the header use only the ordinary limits. Any other experiment ID is rejected.
There is no reset or raise for the pilot.
If only pending holds prevent a reservation the caller receives 429 with `Retry-After`. If it cannot fit beside
settled spend the caller gets 429 with `X-AI-Gateway: refused` and must stop.

Stop pilot callers before the development upgrade. Verify `/version`, `/name` and authenticated
`GET /experiment/reading-200-v1` before and after deployment. Only `limit_usd` should change, from 15.50 to 30.
Require `spent_usd` 9.2642555825 and `held_usd` 0 both times. The existing counter and its copy in
`gateway/control` must agree. Never recreate or lower either copy.

The limit includes all checks, retries and outstanding holds. Keep other pilot callers
stopped. After the reading, stop pilot calls and verify zero held. Roll back only to a revision that accepts
the full balance. The previous revision rejects spend plus holds above its original ceiling.

Each known bill counts even if the answer is unusable. The prompt, answer and thinking must sum to the total.
Gemini 4 receipts must also fit the model's segment limit and the shared input and output window.
Visible answer text requires answer tokens. Missing or inconsistent receipts, unexpected response statuses and
lost connections spend the reservation and mark the line `unknown`. A successful legacy generation response
without a usable bill still goes to its caller. A safety block returns HTTP 422 and stops the reader.

When a provider HTTP 200 has an invalid reply or receipt, pilot requests receive HTTP 502 with
`X-AI-Gateway: invalid`. The JSON contains no provider text. For example, a bad answer with 100 prompt tokens
including 75 cached, 5 answer tokens and 17 thinking tokens returns
`{"error":"invalid","usage":{"prompt":100,"cached":75,"output":22,"thoughts":17}}`.
With no trustworthy receipt the whole response body is `{"error":"invalid"}`. Record the invalid attempt and
its known usage. Retry at most once as an invalid answer, and stop if usage is unknown. A connection failure
or an actual provider HTTP 5xx never carries this header. The gateway checks generation segments and complete
single-call JSON. The reader joins partial segments and validates the result against the full schema.

[Provider errors](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/api-errors)
such as HTTP 429 or 503 release the reservation. [Google can bill Gemini 4 completions over 32K tokens on timeout](https://cloud.google.com/model-garden/pricing).
For every caller, HTTP 408, 499 or 504 therefore spends the reservation for a Gemini 4 continuation or an
answer limit above 32,000 tokens. This uses the smaller interpretation of 32K for safety. A connection lost
without a provider status gives no evidence that the request failed for free, even for short answers.

## The files

The reader hands each file of a reading over once, the first time the AI gateway says it lacks it, and asks again,
once. It asks first whether the AI gateway has the file, so a file is not handed over twice, also by requests side by
side. Callers present `AI_GATEWAY_TOKEN` on these routes as on the model route:

| Route | What it does |
| --- | --- |
| `GET /files/<sha256>` | 200 when the AI gateway has the file, 404 when not |
| `PUT /files/<sha256>` | takes the file's bytes, and refuses them with 400 unless they hash to the name |
| `POST /files/<sha256>` | takes `{"pieces": [<sha256>, ...]}`, files it has, and joins them in that order into the file; 400 unless the joined bytes hash to the name |

Cloud Run takes 32 MiB a request, and the largest file of any tender here was 115.9 MiB (12 Dec 2026). So the reader
hands a file over in pieces of at most 16 MiB, each kept under its own sha256, and the AI gateway joins them.

What it keeps: each PDF of a tender, and each picture as intake drew it, under the sha256 of its bytes, and the pieces
of a file larger than 16 MiB. A request body and an answer are still never kept.

Where: the Cloud Storage bucket `<project>-ai-gateway-files` in the AI gateway's project, in the EU (multi-region),
private: uniform bucket-level access, public access prevention enforced, no soft delete.

How long: a lifecycle rule deletes each file 7 days after it was put there; Google may apply the rule up to a day
later. A reading continued after that hands its files over again.

Who can read them: the AI gateway's identity (Storage Object User on the bucket), Vertex AI's service agent
`service-<project number>@gcp-sa-aiplatform.iam.gserviceaccount.com` (Storage Object Viewer on the bucket, since it
reads the files a request names), and the project's owners. A caller with `AI_GATEWAY_TOKEN` can hand a file over and
ask whether the AI gateway has it, but cannot read one back.

## The counts

Firestore, the database `FIRESTORE_DATABASE` names, `ai-gateway` or `ai-gateway-dev` (Two AI gateways):

| Document | Fields |
| --- | --- |
| `days/<yyyy-mm-dd>`, `months/<yyyy-mm>` | `spent_usd`, `held_usd`, last checked spend in `spent_floor_units`, last checked total in `booked_units`, and for a day `raised` |
| `experiments/reading-200-v1` | `spent` and `held` as integers, 10 billion units per USD to cover every price exactly |
| `holds/<id>` | one per request under way with its line, maximum `usd`, day and month and their prior `day_floor` and `month_floor` spend |
| `gateway/control` | `paused`, most recently guarded `day` and `month`, `pilot_started` and copies of the pilot counts in `pilot_spent` and `pilot_held` |
| `lines/<id>` | one per request, named as its hold: time, model, run, step, status, tokens, cost `usd`, `refused`, `lapsed` |
| `notices/<key>` | a claim to send a warning for this level and period |

Firestore, because it keeps the counts across restarts and deploys, needs nothing run beside it, and refuses a commit
whose precondition fails. A request holds room only on the counts it has just read: the commit carries the update time
of today's, this month's and any pilot document. It also [writes the pause field](https://firebase.google.com/docs/firestore/reference/rest/v1/Write)
as false and marks any pilot as started, with a [precondition](https://firebase.google.com/docs/firestore/reference/rest/v1/Precondition) on the
control document's update time or absence. An earlier pause invalidates the entire reservation.
Each retry and each change of region checks the pause, Stockholm date, applicable location price and limits
again. If the commit crosses midnight the gateway returns the unused hold before trying the new date.
After 100 conflicts it answers the wait. So each hold is decided on counts that hold every
hold before it, and two requests side by side cannot both pass a limit. Sixteen requests sent at once to the Firestore
emulator, with room for four, held four and were told to wait twelve; with room for all, all held, and Firestore refused
at most 28 tries of one. A request told to wait or refused writes no count, so a failed write cannot leave room held for
it.

Settlement uses the day and month versions returned by the reservation commit. One conditional commit replaces
both USD balances, updates any pilot, records the receipt and deletes the hold while it still exists.
[Firestore increments can recreate missing or nonnumeric fields](https://firebase.google.com/docs/firestore/reference/rest/v1/Write).
The gateway writes both period amounts under version checks instead. A conflict retries only the bookkeeping.
On a retry or expiry, both periods must still cover the hold. Spend cannot fall below the amount at admission
or the most recent checked spend. The gateway compares each amount in units of $0.0000000001, the precision
of the price list. This admits an exact fit at the day or month limit without a floating-point allowance.
If the store fails after dispatch, the gateway preserves the provider reply. An unsettled hold remains reserved.

Cloud Run ends a request 30 minutes after it started (`golive.sh`: `--timeout=1800`), so a hold that old has no
request left: its handler stopped between the hold and the count, as when the caller went away and the instance was
stopped. Each request first lapses such holds: it counts each as spent at its worst case, since its request may have
reached Vertex AI, and writes its line with `lapsed`, so the count is never under the bill and a day can be set against
it line by line. Of all who find one hold, one counts it, and an answer that comes after its hold lapsed is not counted
again. Daily warnings include billable failures and lapsed requests. The counts hold no request body or answer.

The pilot document must have both integer counts from its first reservation. Each pilot reservation and settlement
also writes both counts to `gateway/control` in the same commit, conditional on both documents' versions.
The development pilot requires both copies to exist and agree before the first request after the upgrade.
Elsewhere, an existing pilot with two valid counts acquires the second copy on its first write. A missing pilot
after it started, an invalid count or a mismatch stops pilot spending. A failed settlement keeps its hold.

### Rolling upgrades and rollback

Ordinary traffic can overlap the earlier USD gateway, even while it is counting tokens before taking a hold.
Both versions share the USD fields. The earlier gateway can add spend and take or release holds without updating
the checkpoints. When held dollars differ from `booked_units` minus `spent_floor_units`, the gateway verifies
the sum of live USD holds for that period and retries if the period changed during the check. The next successful
write records both checkpoints. This also covers ordinary traffic during rollback and the next upgrade.
An older document with only `booked_units` must still cover that total at migration. Original USD amounts and
lines keep their historical prices. The spend floor protects only amounts observed at a checkpoint. It cannot
detect damage predating migration, the loss of new spend added by an older writer between checkpoints, or a
coordinated rewrite of both balances and checks.

1. Route pilot calls only to the revision that enforces the shared limit. The earlier production gateway can
   ignore the experiment header. Before rollback stop pilot callers, let their requests finish, then check
   `GET /experiment/reading-200-v1` on the current revision for zero held dollars.
2. After upgrading again verify the revision, pilot totals and period counts before resuming the pilot.
   The version and pilot status routes alone do not exercise day or month admission.
3. If a counter fails validation, pause and drain requests. Reconcile USD lines and outstanding holds by period
   and across all dates for the pilot. Compare both pilot copies. An earlier production gateway that expires a
   pilot hold can charge the periods while leaving its pilot amount reserved. Account for that line at the full
   reservation before correcting either copy. Restore consistent counts together and verify them before resuming.
   Never clear a counter or checkpoint to reopen spending.

Until December 2026 the AI gateway counted in kronor, at a rate the owner typed once. The documents it wrote then hold
`spent`, `held` and a line's `kr`, and the code reads none of those figures as an amount. In a month with such a count,
today and the month start from what each line of that code cost by its tokens and the price list: the dollars it
counted before it multiplied them by the rate. A line of a request that lapsed or got no answer holds no tokens, only
its worst case in kronor, so it counts nothing; the three such requests of 14 Dec 2026 are not on Google's bill. A hold
of that code lapses as above and its line counts the same way. Once none of its requests is under way that code writes
no more lines, so each process reads them once a day. From January 2027 no month holds such a count, and the code that
reads one can go.

## The page

`/` on a phone: today against today's limit, the month against its limit, in US dollars, requests of the last 15 minutes
by run and step, and whether the AI gateway is open. Pause and Resume, and Raise, which adds `DAY_STEP_USD` to today's
limit once. The page takes the cookie that signing in with `PAGE_KEY` sets; `AI_GATEWAY_TOKEN` does not open it.

## The phone

At 80 % of today's limit, at the first refusal at today's limit, at the first refusal at the month's limit, and the
first time in a day Google refuses the AI gateway's account or its permission (Vertex AI answers 401 or 403, as it did
for billing on 13 Dec 2026), the AI gateway starts the workflow `.github/workflows/ai-gateway-notify.yml` with the level:
`day-80`, `day-100`, `month-100` or `provider`, and its name, the service's `K_SERVICE` that Cloud Run sets, so a
notice of the development AI gateway says so. Google's answer still goes back to the caller unchanged, and the reader
stops the reading with the reason `provider`. The workflow comments on the pinned issue `AI_GATEWAY_ISSUE` as
github-actions[bot] and mentions the owner, and the GitHub app pushes it. The repository is public, so the comments are
public and hold no amount. Raising today's limit makes its 80 % and its refusal new levels.
Delivery is best effort. A Firestore claim normally prevents repeats across restarts. Losing the acknowledgement
of that claim can suppress the warning. Losing GitHub's acknowledgement after dispatch can lead to a second
warning when the gateway releases the claim and retries later. Neither failure repeats the model request.

## Settings

All are Cloud Run environment variables, set by `golive.sh`, and by `golive-dev.sh` for development:
`AI_GATEWAY_TOKEN`, `PAGE_KEY`, `DAY_LIMIT_USD`, `MONTH_LIMIT_USD`, `DAY_STEP_USD` (US dollars), `GOOGLE_CLOUD_PROJECT`,
`VERTEX_LOCATION` (default `eu`), `GITHUB_REPO`, `GITHUB_TOKEN` (fine-grained, this repository, Actions: read and
write), `FILES_BUCKET`, and `FIRESTORE_DATABASE`, the database of The counts (default `ai-gateway`). To change one
later, on the AI gateway of that name:

```
gcloud run services update ai-gateway --region europe-north1 --update-env-vars DAY_LIMIT_USD=<dollars>
```

Without the three limits in US dollars the AI gateway stops at its start and names them, and Cloud Run keeps the
revision before. So code that counts in dollars never starts on the limits in kronor of the code before (`DAY_LIMIT`,
`MONTH_LIMIT`, `DAY_STEP`, `SEK_PER_USD`), which it would read some ten times too high.

`FIRESTORE_HOST`, `STORAGE_HOST`, `VERTEX_HOST`, `TOKEN_URL` and `GITHUB_API` point the AI gateway elsewhere, for a
local run.

## Two AI gateways

The same image runs as two Cloud Run services: `ai-gateway`, production, which the pilot's server asked for an
estimator's reading, and `ai-gateway-dev`, development, for the work of agents and developers: a developer's machine,
which `tools/dev-gateway.sh` gives its address and token (README, Commands), and `/discuss`. So development can use
up its own limit and an estimator's upload is still read. Finland's reader asks a gateway of its own
(`deploy/managed/reader.md`). `GET /name` answers a caller with the AI gateway's token the name Cloud Run runs it as,
and anyone else 401: `tools/dev-gateway.sh` writes nothing unless it is `ai-gateway-dev`. They differ in three settings
and nothing else:
`AI_GATEWAY_TOKEN`, so each refuses the other's callers; `PAGE_KEY`; and `FIRESTORE_DATABASE`, `ai-gateway` and
`ai-gateway-dev`, so each keeps its own counts, pause and notices, and what one spends never fills the other's limit.
Each holds its own `DAY_LIMIT_USD`, `MONTH_LIMIT_USD` and `DAY_STEP_USD`, changed as under Settings with its own name;
the development AI gateway starts with the production one's. Both run as the identity `ai-gateway@<project>` and keep
the files in one bucket, under the sha256 of their bytes, so a file handed to one is there for the other. The service
name and database select the reading pilot limit. The gateway sends its name with notices (The phone) and on
`GET /name`, and `.github/workflows/ai-gateway-notify.yml` takes `ai-gateway` and `ai-gateway-dev` alone, so a service
of another name needs its name added there, or its notices are refused.

`golive-dev.sh` makes the development AI gateway, once, in Cloud Shell, signed in as an owner of the project and with
gh as an admin of the repository:

```
GOOGLE_CLOUD_PROJECT=<project> ai_gateway/golive-dev.sh
```

It makes the Firestore database `ai-gateway-dev`, then the service `ai-gateway-dev` from the production one: its image,
identity, size and settings, with a caller's token and a page key it makes and never shows, and with Cloud Run's
invoker check off, as `golive.sh` makes `ai-gateway`. Then it gives `ai-gateway-deploy` Cloud Run Developer on the new
service, so the deploy from GitHub deploys it. Last it sets the Actions variable `AI_GATEWAY_URL` and secret
`AI_GATEWAY_TOKEN` to its address and token, the token piped from the service's setting to `gh secret set`, so it is
never shown: `/discuss` asks with them, and `.github/workflows/dev-gateway.yml` seals them for `tools/dev-gateway.sh`.
It needs no docker and deploys no code of its clone, so it runs in Cloud Shell and from any commit. Run again, it keeps
what is there and sets the two again. Until it has run, a merge's deploy changes nothing and is red, with a line
that says so; a start by hand still deploys production.

## Run it locally

```
.venv/bin/python -I ai_gateway/fake.py 8812 &
FIRESTORE_HOST=http://127.0.0.1:8812 STORAGE_HOST=http://127.0.0.1:8812 VERTEX_HOST=http://127.0.0.1:8812 \
GITHUB_API=http://127.0.0.1:8812 TOKEN_URL=http://127.0.0.1:8812/computeMetadata/v1/token \
FILES_BUCKET=local-ai-gateway-files AI_GATEWAY_TOKEN=caller PAGE_KEY=page-key-for-a-local-run \
DAY_LIMIT_USD=<dollars> MONTH_LIMIT_USD=<dollars> DAY_STEP_USD=<dollars> GOOGLE_CLOUD_PROJECT=local GITHUB_REPO=o/r \
GITHUB_TOKEN=x PORT=8811 .venv/bin/python -I ai_gateway/serve.py
```

Then `AI_GATEWAY_URL=http://127.0.0.1:8811 AI_GATEWAY_TOKEN=caller .venv/bin/python -I pipeline/run.py <tender> <slug>`,
and open http://localhost:8811. The fake model answers `{}` to every step, and the fake bucket keeps the files in
memory. The bucket is named `<project>-ai-gateway-files`, which makes this the pilot gateway that `pipeline/run.py`
reads through. Under any other name the gateway is managed and refuses `/files/` and `/generate/` with 403.

## Go-live

Merge first: the workflow must be on `main` before GitHub can start it. Stop every agent. Then:

1. Make a fine-grained GitHub token: this repository only, Actions: read and write, nothing else.
2. `ai_gateway/golive.sh`, from a clone at `main`'s newest commit, which it checks first (Deploy, below), signed in with
   gcloud as an owner of the project and with gh as the owner of the repository. It switches on Cloud Run, Artifact
   Registry, Firestore, Cloud Storage and Vertex AI. It makes the Firestore database `ai-gateway`, and the identity
   `ai-gateway@<project>` with a role that holds only `aiplatform.endpoints.predict`, plus `roles/datastore.user`. It
   makes the bucket of The files with its rule and its rights. It asks for the limits in US dollars and the keys and
   makes the service with them, on Google's sample container, with Cloud Run's invoker check switched off, since the
   organisation refuses a service open to `allUsers`; the AI gateway checks the caller's token itself. It makes and
   pins the issue. Then it makes the deploy from GitHub and puts this commit's code on the service (Deploy, below). No
   developer's machine gets its caller's token.
3. Open the printed address on your phone, sign in, add it to the home screen.
4. Make the development AI gateway with `golive-dev.sh` in Cloud Shell, and give this machine its address and token
   with `tools/dev-gateway.sh` (Two AI gateways). Then check on it that a reading stops on the AI gateway's refusal.
   This checks the development AI gateway only: it runs production's image, and no developer's machine
   holds production's token. It also sends today's refusal notice to your phone, so it proves the phone too, and today
   it is not sent again:

   ```
   gcloud run services update ai-gateway-dev --region europe-north1 --update-env-vars DAY_LIMIT_USD=0
   .venv/bin/python -I pipeline/run.py <a small tender> <slug>
   ```

   It must stop at the first request with `stopped: Model requests are closed for today. Stop the work ...` and
   `rerun with --run-id ...`. countTokens is free, so this costs nothing. Set `DAY_LIMIT_USD` back to your limit.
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

## Deploy

A merge to `main` that changes `ai_gateway/` puts that code on the development AI gateway by itself, and never on the
production one: `.github/workflows/ai-gateway-deploy.yml` checks out `main`'s newest commit and runs
`ai_gateway/deploy.sh ai-gateway-dev` as the account `ai-gateway-deploy@<project>`. Started by hand (Actions,
**ai-gateway-deploy**, **Run workflow** on `main`), it runs `ai_gateway/deploy.sh ai-gateway`, which puts `main` on the
production AI gateway and leaves the development one. One deploy of each AI gateway runs at a time, and a merge's run
never takes the place of a waiting start by hand. A red run of a merge is run again from its own page in Actions.

`deploy.sh` builds the image of the commit's own `ai_gateway/` with docker on the runner, with `build.sh`: the files as
the commit has them, and with the commit in it. It pushes the image to the repository `ai-gateway` in Artifact
Registry, in the region, and deploys that one image to each AI gateway it names, production first, so development never
keeps code from production: `gcloud run deploy <name> --image=<image>` and nothing else. Cloud Run gives the new
revision every setting of the one before that the command does not name: "Subsequent revisions will also
automatically get this configuration setting unless you make explicit updates to change it" (Google, [environment
variables](https://cloud.google.com/run/docs/configuring/services/environment-variables)), and gcloud changes the
invoker check only when its flag is given. A deploy keeps the day and month limits, keys, tokens and invoker check.
`tests/test_ai_gateway_deploy.py` fails when its words name more than the image. Both service addresses stay the same.
Google says of one form "After you deploy the service, however, the URL remains stable". The other uses the
service's name, the project's number and the region (Google, [invoke
with an HTTPS request](https://cloud.google.com/run/docs/triggering/https-request)). Then it asks each AI gateway `GET /version`,
which answers anyone the commit the image was built of, and is red at the first where the new commit does not answer.

The first build and start of a change is never a deploy. `try.sh` builds the image with `build.sh`, the same lines,
starts it on the runner with made-up settings and no Google, as the AI gateway asks Google only for a request that needs
it, and is red unless `GET /version` answers the commit. The job `check` runs it on each pull request, so a red image
stops the merge, and on each push to `main`. `.github/workflows/ai-gateway-image.yml` runs it when started by hand.
Start it by hand on `main` (Actions, **ai-gateway-image**, **Run workflow**) right before the one run below, so the
base image of that day is tried too.

What `ai-gateway-deploy` may do is what Google lists for deploying an image (deploying a container image, [Required
roles](https://cloud.google.com/run/docs/deploying)), each on its one resource: Cloud Run Developer on the services
`ai-gateway` and `ai-gateway-dev`, Artifact Registry Writer on the repository `ai-gateway`, which is the Reader the page
names and the push besides, and Service Account User on `ai-gateway@<project>`, the identity both services run as.
Nothing on the project. A deploy from source would need Cloud Run Source Developer "on your project" ([deploying from
source](https://cloud.google.com/run/docs/deploying-source-code)), which reaches every Cloud Run service, Cloud Build
and buckets of the project, so the image is built on the runner instead. The account can still change a setting or
delete a service by a command of its own, and it can read the settings, the tokens among them: Cloud Run Developer
holds all three on each service. As code it deploys runs as the AI gateway, it can do all the AI gateway can.

GitHub gets the account's token through the provider `estim-os-main` of the pool `github`, whose condition gives a
token only to a push to `main` of this repository, or a start by hand on `main`. A run of another branch, a pull
request, from a fork or not, or another event gets none. The workflow takes the provider from the Actions secret
`DEPLOY_PROVIDER` and names the account by the Actions secret `DEPLOY_PROJECT`.

The pilot's setup made the pool and the provider in the project once, and they stay. To make them again, as an owner of
the project, with the repository's id from `gh api repos/<owner>/estim-os --jq .id`:

```
gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions" --project=<project>
gcloud iam workload-identity-pools providers create-oidc estim-os-main --location=global \
  --workload-identity-pool=github --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping=google.subject=assertion.sub,attribute.repository_id=assertion.repository_id \
  --attribute-condition="assertion.repository_id == '<repository id>' && assertion.ref == 'refs/heads/main' && (assertion.event_name == 'push' || assertion.event_name == 'workflow_dispatch')" \
  --project=<project>
```

`DEPLOY_PROVIDER` is then `projects/<project number>/locations/global/workloadIdentityPools/github/providers/estim-os-main`.

The workflow's log is public: `deploy.sh` shows nothing gcloud or docker says, as they name the project, the repository and the
address, and says one line of its own. A red deploy opens an issue that mentions the owner. Cloud Run keeps the
revision before when a new one does not start, so a red deploy leaves the AI gateway on the code before, unless its
line says the new code was taken and does not answer: then Cloud Run's page of the service, **Revisions**, shows where
the traffic goes.

The one run that lets GitHub deploy, once, in Cloud Shell, signed in as an owner of the project and with gh signed in
as the owner of the repository, once GitHub's log-in is there (above):

```
[ -d estim-os ] || git clone https://github.com/<owner>/estim-os.git
cd estim-os && git checkout main && git pull --ff-only
GOOGLE_CLOUD_PROJECT=<project> ai_gateway/golive.sh
```

The second line brings a clone Cloud Shell kept from an earlier day to `main`'s newest commit, as the script there may
be older than this one. `golive.sh` grants for and deploys its clone's commit, so it stops before it asks or changes
anything unless that commit is `main`'s newest on GitHub, and says how to get there. On the live AI gateway `golive.sh`
asks for the three limits in US dollars while the service holds none of them, and else asks nothing. It makes what is
missing (an API, the bucket, its rule, a right), sets back the invoker check, adds `FILES_BUCKET` and the limits it
asked for; the keys and the caller's token stay as they are. The settings in kronor stay until this
commit's code answers, as the code before reads them, and then go. It takes back Cloud Run Builder on the project from
the project's Compute Engine default identity, which the deploy from source before `deploy.sh` gave it and which let
anything that runs as it deploy to every Cloud Run service. It makes the repository `ai-gateway` with a cleanup rule:
the newest 5 images stay and Artifact Registry deletes the others, as "When an artifact matches the criteria for both a
delete policy and a keep policy, the artifact is kept" and "Changes take effect within approximately one day" ([cleanup
policies](https://cloud.google.com/artifact-registry/docs/repositories/cleanup-policy)). Cloud Run imports the image
when it deploys, and "Cloud Run keeps this copy while a serving revision uses it"
([deploying](https://cloud.google.com/run/docs/deploying)), so the AI gateway runs on when its image is deleted, and a
revision of one of the newest 5 can take the traffic back. It makes the account, grants it the three rights above and
its log-in, and sets the repository variable `AI_GATEWAY_DEPLOY` to `on`; until then the workflow's job is skipped, so
it is not red. Without GitHub's log-in it says so and leaves the variable unset: make the log-in (above) and run it
again.
Last it puts this commit's code on the AI gateway with `deploy.sh`, as the owner. Run again, it changes nothing that is
right. To see the AI gateway a developer's machine asks:

```
. ~/estim-os-data/.env
curl -s "$AI_GATEWAY_URL/version"; echo                                                     # the commit it runs
curl -s -H "Authorization: Bearer $AI_GATEWAY_TOKEN" "$AI_GATEWAY_URL/name"; echo           # ai-gateway-dev
curl -s -o /dev/null -w '%{http_code}\n' "$AI_GATEWAY_URL/files/$(printf '%064d' 0)"            # 401: no token
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $AI_GATEWAY_TOKEN" \
  "$AI_GATEWAY_URL/files/$(printf '%064d' 0)"                                                 # 404: the bucket answers
```
