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
limit, checked again after the gateway inserts file references. Submissions with no page to read and single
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

### Scratch pressure

The [image check](check.sh) starts the default consumer with a 512 MiB memory limit and a 2 MiB tmpfs.
It uses the service's user, dropped capabilities, process limit and core dump policy. The [fixture](job_check.py)
opens and submits jobs through the app, supplying only synthetic object bytes and their generation
receipts for storage. A 3 MiB original and a small ZIP that expands to 3 MiB must each stop after one
read attempt. The same supervisor then reads a small CSV and reaches the gateway's zero balance.
The fixture checks the broker's pinned reads, the managed balance lookup and the absence of provider
requests, ledger rows, published results and outstanding leases.

The [consumer](../../tools/managed_service.py) reports `ENOSPC`, `EDQUOT` and `EFBIG` as `worker-capacity`.
The estimator is directed to Estim for help. Only a genuine size limit warrants splitting files.
An unresolved dispatch still takes precedence and requires reconciliation. If a hard kill or database
outage prevents reporting, the [claim limit](../../api/README.md#managed-jobs) allows at most two
replacement attempts per phase before stopping with `attempts_exhausted`.

**Release blocker.** The 8 GiB tmpfs can fill with 4 GiB of originals plus 4 GiB of expanded archives
before accounting for rendered pages, cuts and logs. A full tmpfs leaves at most 4 GiB of the 12 GiB
container limit for processes and other memory. Before release, validate the combined scratch and memory
budget for supported inputs under the actual container limits.

## Development release

Leave [`release`](infra/services.tf) unset. The initial plan describes project foundations, including empty
secret containers, with no runtime grants, services or VM. Production rejects any release.
Use a new project, state and provisioning identity per environment. Never point them at the pilot.

After separate approval, a development bundle would need the following inputs.

- Stage reviewed Linux amd64 images in `europe-north1-docker.pkg.dev/PROJECT/estim`. Use [Dockerfile](Dockerfile)
  for `app` and [Reader.Dockerfile](Reader.Dockerfile) targets for `parts`, `gateway` and `consumer`. Terraform
  starts a new service or reader on the newest of each and leaves the image alone after that. Supply the SHA-256
  digest of an approved Cloud SQL Auth Proxy v2 mirror as `proxy`. The pilot gateway image implements a different
  protocol.
- Supply `vm_image` as a project-local, immutable build name `estim-reader-<40 lowercase hex digits>`.
  The amd64 guest must support Secure Boot, the Compute Engine startup agent, systemd, Docker at
  `/usr/bin/docker`, gcloud with its Docker credential helper, tmpfs at `/run` and no swap or saved credentials.
  Building and attesting that guest is a separate prerequisite.
- Create the five NOLOGIN roles below on a fresh PostgreSQL 17 database. Use a distinct inheriting
  non-owner login per service. Name the consumer login `reader`.
  Load [schema.sql](../../api/schema.sql), [services.sql](services.sql) and [wake.sql](wake.sql) as
  the migration owner, in that order. Assign only approved firms to `reader` in `estim.worker_firms`.
- Populate the ten [secrets](infra/main.tf) outside Terraform. Supply `versions` keyed by secret ID
  with positive integer versions. Each database value is single-line libpq conninfo including its login,
  password and `dbname=estim host=/cloudsql/PROJECT:europe-north1:estim-dev`. Use separate high-entropy
  bearer values for the two peers. Only the matching peer shares each pinned version with the consumer.
  The gateway requires a distinct page key and a nonempty notification setting. Keep notification credentials
  inert. Release pins select versions. IAM secret access covers all enabled versions of the corresponding secret.

| Runtime identity | Inherited SQL role | Database secret | Other secret IDs |
| --- | --- | --- | --- |
| `estim-app` | `estim_app` | `database-url` | `identity-api-key` |
| `estim-parts` | `estim_parts` | `parts-database-url` | `parts-token` |
| `estim-gateway` | `estim_gateway` | `gateway-database-url` | `gateway-token`, `page-key`, `notification-token` |
| `estim-reader` | `estim_consumer` | `consumer-database-url` | `parts-token`, `gateway-token` |
| `estim-wake` | `estim_wake` | `wake-database-url` | None |

### Deploys

A merge to main deploys its images ([development.yml](../../.github/workflows/development.yml)). The job builds the
four images, pushes them to `estim` and runs [deploy.sh](deploy.sh) as `estim-dev-deploy`. The script moves parts, gateway
and wake, then the app, to the new digests and writes the consumer's digest to the reader's `consumer-image`
metadata key, which the next boot reads. A running reading finishes on the old consumer. If a service does not
start, or the app does not answer 200 on `/logga-in` and 401 on `/api/me`, every service's traffic goes back to the
revision that served before and the reader to its image. Then each service's template goes back to the image that
served and its newest revision takes the traffic, so a later apply's revision runs that image. The run stays red and
opens an issue that says whether the app answers again. The registry keeps each image's ten newest versions.

SQL, `infra/` and the consumer unit reach Finland only by a reviewed manual apply. Start an apply only while no run
of development is in progress, because a run reads `APPLIED` once, before it builds. The apply's last step records in
`APPLIED`, a variable of the GitHub environment `development`, a commit of main whose SQL, `infra/` and consumer unit
are the files it applied. When a difference needs no apply, such as a change to a comment alone, record
the commit after review.

The apply runs a migration file of `deploy/managed`, any `*.sql` file there but `services.sql` and `wake.sql`. The
check of a pull request rehearses each one it adds or changes with [upgrade_check.py](upgrade_check.py). The
database the file upgrades, once it took the file, must have a fresh build's schema, column order included, and pass
`tests/test_managed_service.py`. Finland keeps the column order an apply leaves, so a new column goes last in
`api/schema.sql` too.

```sh
gh variable set APPLIED --env development --body <the commit's full hash>
gh variable get APPLIED --env development
```

A run stops before building when its commit's SQL, `infra/` or consumer unit differs from the recorded commit's, or when
`APPLIED` names no commit. The run compares with `APPLIED`, not with the push before it. GitHub drops a waiting run when
a newer one queues behind it, and a push whose run stopped here is still not applied. A later run that saw only its own
push would then deploy code whose SQL or infrastructure is not live. After the apply, the next merge deploys the images.

Google trusts the workflow through the workload identity pool `estim-dev-github`, made outside Terraform. Its provider
takes only this file on main, in the GitHub environment `development`, for a push. That environment holds the
project, the account, the provider and `APP_URL`, the address the check asks, as secrets. `APP_URL` must name the
host the app answers, so [a switch of that host](README.md#browser-login-in-development) sets it too.

### On-demand reader

The first development release boots one dedicated VM. With no work, it stops after two minutes of
confirmed idle time. Let the guest manage shutdown. Forcing a stopped state in Terraform can cut
off a new job during provisioning. Count every boot in the [cost estimate](README.md#development-cost).

Once per minute, [Cloud Scheduler](https://docs.cloud.google.com/scheduler/docs/locations) sends an empty
authenticated POST from Belgium to the private wake service in Finland. The scheduler identity can invoke
only that service. It sends no tender data. The [wake handler](../../api/wake.py) in the parts image runs
with its own identity and database login. It can check demand and inspect or start only this VM.
The database returns one boolean. Only the consumer may claim, retry or finish a job.

A submission during shutdown stays in PostgreSQL for the next check. Allow for the polling interval and
cold starts before the first source appears. Confirm queue age, VM uptime and first-source time in
development. If the machine stays up with no work, inspect bootstrap failures and SQL connectivity.
Persistent failures can consume the full monthly VM cost.

A [Cloud Monitoring warning](infra/wake.tf) opens an incident when the reader has run continuously
for over an hour. It leaves active work alone. [Uptime](https://docs.cloud.google.com/monitoring/api/metrics_gcp_c#compute/instance/uptime_total)
resets at boot and may take a few minutes to appear.

The [development alerts](infra/alerts.tf) check scheduled requests even while the reader is off.
The deployer needs [`logging.notificationRules.create`](https://docs.cloud.google.com/logging/docs/alerting/log-based-alerts)
for the Scheduler alert.
Check the [Scheduler execution logs](https://docs.cloud.google.com/scheduler/docs/troubleshooting)
on a wake error. A rejected request can fail before it reaches Cloud Run. Scheduler error
notifications are limited to one every five minutes. Verify that the first scheduled POST returns
HTTP 204 to establish the success metric. Even an empty queue returns 204. Monitoring then alerts
if five minutes pass without a successful poll across all wake revisions. Check job progress in Estim
separately. A successful poll alone does not prove a job advanced.

The app has a separate alert for any 5xx response. [Cloud Run request counts](https://docs.cloud.google.com/monitoring/api/metrics_gcp_p_z#run/request_count)
can take minutes to appear. Idle app traffic and a stopped reader are normal. By default, check
the Monitoring console. For delivery, set `release.uptime_channel` to an existing
`projects/<development-project-id>/notificationChannels/<numeric-id>` for all four policies.
The app and wake request metrics notify on opening and closing. The Scheduler log alert only
notifies on opening. Verify alert delivery and recovery with a synthetic job in approved development.

For maintenance, pause the schedule with `release.pause_wake`, verify the queue has drained, and confirm
the VM has stopped. This mutes both wake alerts and leaves the uptime and app alerts active.
Pausing checks alone leaves running jobs intact. Resume the schedule and confirm a successful check.

### Connections and authority

The [private VPC](infra/network.tf) has no NAT, inbound firewall grants or peering with another environment.
Private services access connects PostgreSQL. Each Cloud Run revision uses direct VPC egress and its own
private-IP proxy sidecar. The VM runs the same proxy locally. Each program receives its own `DATABASE_URL`
and a Unix socket. The proxy uses its runtime identity for the instance connection. PostgreSQL then
checks the login and role.

The [dedicated VM](infra/reader.tf) has no public IP. Its [startup script](infra/reader.sh.tftpl) installs
`estim-bootstrap.service` before contacting Docker, the registry or Secret Manager. The unit checks the
pinned images, publishes the three nonempty secret files together in memory and starts the
[consumer](estim-consumer.service). A failed start retries after one minute. Each attempt has ten minutes.
Check `journalctl -u estim-bootstrap.service` for repeated failures. A successful startup script only
queues the unit. Check the bootstrap, SQL proxy and consumer separately before admitting work.

After preparation, starting Docker also starts the consumer and its SQL proxy. The link lasts for one
boot. For maintenance after bootstrap, run `systemctl disable --runtime --now estim-consumer.service`
to keep the consumer stopped across Docker restarts. Resume with
`systemctl enable --runtime --now estim-consumer.service`. A VM reboot starts a new bootstrap.

Only references appear in metadata. Docker mounts the secrets and socket read-only. Scratch is limited to
8 GiB of tmpfs within a 12 GiB container limit. A new boot script replaces the VM. The reader identity can
pull from this project's repository, access its own secrets, connect to this SQL instance and invoke
`estim-parts-dev` and `ai-gateway-dev`. It has no bucket, Firestore, identity administration or model grants.

Private DNS routes the consumer's project-number-based `run.app` audiences through Private Google Access.
All four services default to internal ingress and IAM authentication. The optional
[development login](README.md#browser-login-in-development) changes only the app. The
[bucket policies](infra/stores.tf) confine the broker to reading `originals/` in configured
firm buckets. The gateway gets staging, its own Firestore counters and the Vertex user role. It uses the
managed EU configuration with the pilot's limits: 45 dollars a day, 900 a month and a 20-dollar raise step. The
reader's `MANAGED_LIMIT_USD` is the gateway's own value, a running total that never resets. Vertex's service agent
reads staging. Create that agent once with `gcloud beta services identity create --service=aiplatform.googleapis.com`
before the first plan.

### Still held for approval

Verify image provenance, VM boot and restart, private DNS and proxy readiness, IAM denials in both directions,
two-firm isolation, cancellation, scratch limits and failover on approved infrastructure. Check provider
permissions, staging expiry, processing locations and budgets before any model use. Existing databases require
separate migration, restore and rollback rehearsals.
