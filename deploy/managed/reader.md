# Private reading services

The supervised consumer, parts broker and gateway start from [one program](../../tools/managed_service.py).
The local proof uses a disposable PostgreSQL cluster and synthetic services on IPv4 loopback.
No hosted setting, provider or spending limit is enabled by default.

## Rehearse locally

With the repository environment installed and PostgreSQL 17 tools on PATH, run from the repository root

```sh
ESTIM_REQUIRE_POSTGRES=1 .venv/bin/python -I -m pytest -q tests/test_managed_service.py tests/test_managed_gateway.py
```

The tests sign in through the app and submit private files. They launch the three service commands
with separate database logins, `ESTIM_SERVICES=loopback`, `ESTIM_PROVIDER=standin` on the gateway,
and explicit local origins. The consumer supervises one isolated Python delivery at a time.
`consumer --once` handles at most one phase. After verification the next claim starts reading.
Each delivery has a private temporary directory, one intake worker and a 30-minute deadline.
Shutdown kills the child and clears its directory. A lost lease ends its authority immediately.
A charged step without a usable receipt requires reconciliation.

| Command after `python -I tools/managed_service.py` | PostgreSQL role | Authority |
| --- | --- | --- |
| `consumer` | `estim_consumer` | Claim only assigned firms, store checkpoints and replay answers. No original bucket credentials or authority to write bills. |
| `parts` | `estim_parts` | Resolve a 45-second permit to a single 4 MiB or smaller part. Check rights and generation again before returning bytes. |
| `gateway` | `estim_gateway` | Redeem a 60-second permit for a balance or exact request. Stage only that request's media. Reserve after admission and settle late bills. |

The broker and gateway require different bearer secrets. The consumer also requests an audience-bound
identity token for each service. Only a private Cloud Run service enforcing invoker IAM may be used for
the hosted endpoints. The gateway reconstructs the request fingerprint from the route, model, JSON
and ordered binary attachments. Replies stay in PostgreSQL. There is no model file cache.

## Reading large submissions

The existing 4 GiB upload limit applies to the tender. A model call has a separate 4 MiB JSON
limit, checked again after the gateway inserts file references. Unreadable submissions and single
pages over the staging limit stop at intake. A selected PDF, cut or rendered image can use up to 32
pieces of 4 MiB each (128 MiB), the limit for one compose operation. Larger multipage originals
can still supply smaller cuts. A larger attachment stops its request before any charge.

The consumer waits for a slot before obtaining a permit. Fast can schedule eight operations while
four dispatches run. A saturated gateway can explicitly decline before admission. Only that signal
allows a fresh permit after a wait. A lost acknowledgement requires a matching stored answer.
Managed receipts and the reader ledger use `managed-reading-v1`.

The consumer sends one authenticated piece at a time. Only the gateway can append its generated
object name and generation to the permit. Each accepted piece refreshes the 60-second window after
checking the attempt again. Sealing freezes the order. The gateway reads those exact generations,
checks each attachment digest and pins all compose sources. Provider URIs use random, create-only
names in the private staging bucket. The gateway checks the current generations after holding the
budget, then checks the attempt again at the database dispatch barrier. No name or URI from the
caller is accepted. Normal completion and refusal remove the exact generations. Abandoning a
transfer also collects expired transfers. The bucket lifecycle covers a crashed gateway or failed
deletion. Replaying a settled step needs no staging or new reservation.

## Held for separate operational approval

- Apply [the schema](../../api/schema.sql) to a fresh database as migration owner. Provision three
  disjoint non-owner roles as above, then apply [service grants](services.sql). Assign each service
  login only its matching role. Provision `worker_firms(login,firm)` for the consumer login.
  The old in-process `estim_worker` role must be absent from these logins. Existing databases
  need a reviewed migration, restore rehearsal and rollback test.
- The [image definition](Reader.Dockerfile) has targets `parts`, `gateway` and `consumer`.
  Use a private broker with the app's original-part access, a separate gateway with its own
  counters, and a reader with neither bucket nor model access. The [VM unit](estim-consumer.service)
  expects an isolated installation, a local Cloud SQL proxy and a protected runtime environment file.
  Review the scratch disk quota, process isolation, restart and failover before using it.
- Hosted configuration requires `ESTIM_SERVICES=cloud-run`, `GOOGLE_CLOUD_PROJECT` and a separate
  `DATABASE_URL` using the matching `/cloudsql/PROJECT:europe-north1:INSTANCE` socket on each service.
  The consumer uses `PROJECT_NUMBER`, `ENVIRONMENT` (development or production), `PARTS_TOKEN` and
  `AI_GATEWAY_TOKEN`. Its targets are `estim-parts` and `ai-gateway` with the development suffix
  `-dev` only in development. Each target receives only its own caller token.
- The gateway also needs its existing settings, an isolated Firestore database named for the service,
  the project staging bucket name, `VERTEX_LOCATION=eu` and explicit `ESTIM_PROVIDER=vertex-eu`.
  Verify exclusive gateway write access to staging, provider read access to that bucket only,
  lifecycle deletion and provider file-size support. Keep the consumer out of both buckets.
  The consumer and gateway must agree on `MANAGED_LIMIT_USD`, the shared cumulative ceiling.
  Day, month, pause, outstanding holds and receipt checks still apply. Keep all limits zero.
  The private service refuses a historical pilot database and never retries a request globally.
- The current Terraform release does not provision this topology. Pin the images and secret versions,
  wire private invokers and separate SQL connections, review provider permissions, processing locations
  and budget, then prove two-firm denial and recovery on the approved infrastructure before invitations.
