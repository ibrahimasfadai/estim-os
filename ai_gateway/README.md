# AI gateway

Every model request of estim-os goes through the AI gateway, what others call an LLM gateway: a small service on Cloud
Run. It counts what each request costs against a limit per day, a limit per month and a total that never resets, and
refuses when one is reached or when it is paused. It counts in US dollars, as Google prices the models
(`model_prices.json`), so the count is the price list times the tokens and no exchange rate comes into it. It calls
Vertex AI as its own identity. The limits hold only while no Google login and no Gemini API key are where an agent can
read them.

There is one way in. A worker proves that it holds a tender's current attempt, stages the files of one request and
dispatches that request (`api/private.py`, [api/README.md](../api/README.md)). A token, a run name or a file's sha256
alone gives no access to a file or a model. `tools/managed_service.py` runs the gateway on the live site and in `./dev`,
and `deploy/managed/reader.md` says how it is deployed.

| File | What it is |
| --- | --- |
| `serve.py` | the shape of a request, what it can cost, the call to Vertex AI and the counts |
| `model_prices.json` | USD per million tokens of input, cached input and output, per model and start date |
| `fake.py` | Firestore, Cloud Storage, the metadata server and Vertex AI, faked for the tests and `./dev`, with the answers to the invented tender in `tests/tender` |

## How a request goes

1. A request of another shape than the reader's gets HTTP 400 and one sentence that says what is wrong, and nothing is
   held, counted or asked. The reader's shape: `contents` is one turn, `{"role": "user", "parts": [...]}`, each part
   `{"text": ...}` or `{"attachment": <its position among the staged files>}`. `generationConfig` holds
   `maxOutputTokens`, a whole number from 1 to 131072, and may hold `responseMimeType`, `thinkingConfig` with
   `thinkingLevel`, and `responseSchema` for `application/json`. The
   [Vertex schema](https://docs.cloud.google.com/gemini/platform/models/capabilities/control-generated-output)
   must describe an object with properties, at most 16 levels deep and 64 KiB long. The body holds at most 4 MiB.
   [Hydrogen](https://docs.cloud.google.com/gemini/platform/models/guides/gemini-4-hydrogen)
   and [Neon](https://docs.cloud.google.com/gemini/platform/models/gemini/4-neon) also take the level `XHIGH`.
   A request may hold `continuationToken`, the token the last segment of an answer ended with.
2. Paused: refuse.
3. Each hold 30 minutes old lapses (see The counts).
4. The gateway works out the most the request can cost (see What a request can cost) and reads today's, this month's
   and the total count. If what is spent plus that cost passes a limit, it refuses. If only the room held for requests
   under way makes it pass, it answers 429 with `Retry-After`: the request fits once those are answered. Either way it
   changes no count. Otherwise it holds the cost against all three counts, and the attempt's own ledger in PostgreSQL
   takes the same hold.
5. Vertex AI answers. The real cost from the answer's usage replaces the hold: uncached input, cached input, and answer
   plus thinking, each at its own price. The answer goes back unchanged.

A refusal is HTTP 429 with one word in the header `X-Estim-Admission`: `paused`, `day`, `month`, or `experiment` for the
total. The reading stops and asks nothing more. A 429 from Google comes back without the header.

When Google answers with another status than 200, the gateway writes one line to its log:
`Vertex AI answered 429: reading <run ID>, model gemini-4-neon`. Google's own words stay out of it, as they can hold the
tender's. To see why a reading stopped, search the gateway's log for the run ID.

The day and the month are Stockholm's. Today's limit resets at midnight by itself. If a hold is written as midnight
passes, the gateway gives it back and starts again with the new day's price and room.

## Questions and embeddings

Both take the same holds and limits, and their replies include `usage` with an integer `prompt` and zero `cached`,
`output` and `thoughts`.

- `gemini-decision-2` takes `{"text": "shared", "questions": {"K1": "Does K1 require work?"}}` with 1 to 1,000
  [questions](https://docs.cloud.google.com/gemini/platform/models/capabilities/decisions/developer-guide), each ID
  matching `[A-Za-z0-9_-]{1,64}`, at most 262,144 bytes in all. `probabilities` holds one value from zero to one per ID.
- `gemini-embedding-2` takes `{"text": "one row"}` of up to 8,192 bytes and gives one `vector` of
  [3,072 values](https://docs.cloud.google.com/gemini/platform/models/gemini/embedding-2). No step of the reader asks
  for one today.

## What a request can cost

A [count of the prompt's tokens](https://docs.cloud.google.com/gemini/platform/models/capabilities/get-token-count) is
only an estimate for pictures, so the gateway holds the model's whole input window. For Gemini 4 the prompt, output and
thinking share 1,048,576 tokens. Let `n` be the smaller of `maxOutputTokens` and what one answer holds without
streaming, 65,536 on Neon and Hydrogen or 32,768 on
[Carbon](https://docs.cloud.google.com/gemini/platform/models/gemini/4-carbon). The hold is `n` output tokens and
`1,048,576 − n` input tokens at the highest input rate. Flash has separate input and output limits, and the hold covers
both. A longer answer comes in
[segments](https://docs.cloud.google.com/gemini/platform/models/gemini/4-hydrogen), each with its own hold and bill.

For a request of 131,072 output tokens:

| Model | Input tokens at the maximum | Output including thinking | 18 December 2026 | 12 January 2027 |
| --- | ---: | ---: | ---: | ---: |
| Gemini 4 Neon | 983,040 | 65,536 | $4.325376 | $5.136384 |
| Gemini 4 Hydrogen | 983,040 | 65,536 | $2.162688 | $2.568192 |
| Gemini 4 Carbon | 1,015,808 | 32,768 | $5.1904512 | $5.1904512 |

`model_prices.json` holds the [standard rates](https://cloud.google.com/model-garden/pricing) of the EU location, the
only one the gateway asks. A row counts from its start date, and earlier rows stay for history. From 12 January 2027,
[cache writes](https://docs.cloud.google.com/gemini/platform/models/capabilities/context-caching) on Hydrogen and Neon
cost 1.25 times standard input. A bill does not tell them from other uncached input, so all of it counts at that rate
and the line carries `cache_bound`.

## What an answer costs

Each known bill counts, also when the answer is unusable. The prompt, answer and thinking must sum to the total, and fit
the model's window and segment. An answer that is no whole JSON value of its kind gives HTTP 502, one Google blocked
HTTP 422, neither with any provider text.

[An error of Google's](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/api-errors) such
as HTTP 429 or 503 costs nothing and gives the hold back.
[Google can bill Gemini 4 answers over 32K tokens on timeout](https://cloud.google.com/model-garden/pricing), so HTTP
408, 499 and 504 count the whole hold for a continuation or an answer limit above 32,000 tokens. A missing or
inconsistent bill, an unexpected status and a lost connection also count the whole hold. Such a line is marked
`unknown`, and the attempt's ledger gets no cost for it.

## The counts

Firestore, the database `FIRESTORE_DATABASE` names, `ai-gateway-dev` for the live site:

| Document | Fields |
| --- | --- |
| `days/<yyyy-mm-dd>`, `months/<yyyy-mm>` | `spent_usd` and `held_usd`, and in exact units `spent_floor_units`, what was spent, and `booked_units`, spent and held together |
| `experiments/managed-reading-v1` | the total: `spent` and `held` in units |
| `gateway/control` | `paused`, the last `day` and `month` held against, and a copy of the total in `managed_started`, `managed_spent` and `managed_held` |
| `holds/<id>` | one per request under way: its line, the `usd` held, its day and month, and what they had spent before it |
| `lines/<id>` | one per request, named as its hold: time, model, run, step, status, tokens, cost `usd`, `refused`, `lapsed` |

A unit is $0.0000000001, the precision of the price list. The counts hold no request body and no answer.

Firestore keeps the counts across restarts and deploys and refuses a commit whose
[precondition](https://firebase.google.com/docs/firestore/reference/rest/v1/Precondition) fails. A request holds room
only on counts it has just read: the commit carries the update time of all four count documents, so two requests side by
side cannot both pass a limit, and a pause that came first stops the hold. After 100 conflicts it answers the wait.
Sixteen requests at once on the Firestore emulator, with room for four, held four and told twelve to wait. At most 28
tries of one failed.

One commit replaces the hold by the real cost, writes the line and deletes the hold while it still exists. A conflict
retries only the bookkeeping, never the paid request. If the store fails after the answer, the answer still goes back and
the hold stays.

Cloud Run ends a request 30 minutes after it started (`deploy/managed/infra/services.tf`), so a hold that old has no
request left. The next request counts it as spent at its worst case, since it may have reached Vertex AI, and writes its
line with `lapsed`. Of all who find one hold, one counts it, and an answer that comes later is not counted again.

### Counts that do not agree

A missing document or field, a value of another kind, a day or a month whose dollars and units differ, a spend below
what a request has seen, or a total that differs from its copy stops every request before it is sent. Pause and let the
requests under way end. Work out the counts from the lines and the holds, per day and month, and for the total across
all dates. Restore all fields together, check them, and then resume. Never clear a count to reopen spending.

### Pause

Set `paused` to `true` in `gateway/control`, in the Firestore console. The next request is refused. Requests under way
end and are counted. Set it to `false` to resume. A reading that stopped on the pause goes on when its uploader
continues it. Only a [reviewed apply](../deploy/managed/reader.md) changes a limit.

## Settings

`tools/managed_service.py` takes `DAY_LIMIT_USD`, `MONTH_LIMIT_USD`, `GOOGLE_CLOUD_PROJECT`, `FIRESTORE_DATABASE` and
`FILES_BUCKET`, the staging bucket, and does not start without them. `MANAGED_LIMIT_USD` is the total, 0 when unset.
`deploy/managed/infra/services.tf` holds the live site's values. `FIRESTORE_HOST`, `STORAGE_HOST`, `VERTEX_HOST` and
`TOKEN_URL` point the gateway at a stand-in, as `./dev` does.
