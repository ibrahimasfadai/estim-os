# Managed services for Estim

This revision requires PostgreSQL. The [pull request check](../../.github/workflows/check.yml) builds and tests the
managed app, parts broker, gateway and consumer. It has no deployment step: a merge to main deploys
([Deploys](reader.md#deploys)).

Run `deploy/managed/check.sh` from the repository root with Docker and OpenSSL. It downloads pinned images
and dependencies. The test loads the [schema](../../api/schema.sql) and [service grants](services.sql) into
disposable PostgreSQL 17. The Linux amd64 images share a password-protected Unix socket and an isolated network
with only loopback. Each role has a separate non-owner login. The apps use the managed listener.

An assigned, verified account signs in on one instance and opens its tender state on the other. Logout there
requires `X-Estim-Session`. Both instances then reject the old cookie. The check reopens an Excel export,
loads the reader's OCR data, fonts and type contract, and probes both private listeners. The installed
consumer handles [three synthetic jobs](job_check.py) on bounded scratch. Two exceed the limit and the
third reaches the closed gateway. The check rejects any provider request, charge record or lingering lease.
Terraform checks formatting and validates the configuration.

The existing Python test step also runs the [log-in](../../tests/test_login.py),
[load balancer](../../tests/test_proxy.py), [membership](../../tests/test_membership.py) and
[managed service](../../tests/test_managed_service.py) tests with local PostgreSQL. It checks `initdb` and
`pg_ctl` in the directory reported by `pg_config --bindir`. No shared database or Google credentials are needed.

See [private reading services](reader.md) for the offline consumer, parts broker and gateway proof.

## What must survive an instance restart

The estimator can close the browser once Estim has received the submission. A replacement
worker reads the recorded object generations from the firm's private bucket through the parts
broker. A fresh API instance serves the estimate and cited pages from PostgreSQL. Neither
needs the original computer. Uploading a file leaves the user's own source copy untouched.

Within 24 hours, a creator can also submit a fully stored upload from another desktop.
An incomplete upload needs the source files for its missing parts.
Test this with [two firms and an empty API disk](../../tests/test_managed_service.py).
For backup, [reconstruct the originals](../recovery.md#fetch-new-managed-originals) on an
isolated recovery host. [Historical tenders](../historical-archive.md) use a separate
operator-only path in each firm's bucket. The model staging bucket expires and cannot serve as a backup.

Paths are relative to `$ESTIM_DATA`. A run is `runs/<project>/<run>`. Cloud Run's writable filesystem is
[temporary](https://docs.cloud.google.com/run/docs/container-contract). The managed check has no SQLite fallback.

| Original disk writes | Managed storage and recovery |
| --- | --- |
| [Store](../../api/store.py) and [identity](../../api/identity.py) write `state/estim.db`, its journal and WAL. | Cloud SQL for PostgreSQL holds sessions, pins, edits, authors and removals. Identity Platform holds accounts. Discard old sessions and legacy credentials during migration. |
| [Upload](../../api/reading.py) writes `projects/.upload-*`, `projects/<project>/tender/**` and `upload.json`. | Private firm bucket for immutable originals. PostgreSQL for upload intent, manifest, owner, digest, size and accepted generation. Expire unfinished transfers. |
| [Removal](../../api/reading.py) renames projects and runs to `.removing-*` and writes a marker and `.part`. | PostgreSQL records revocation and pending deletion first. Retry object deletion by generation and retain the deletion record through restores. |
| [Runner](../../pipeline/run.py) writes `run.json`, `events.jsonl`, `lock` and `log.txt`. The API locks the runs directory. | PostgreSQL stores attempts, leases, cancellation and ordered progress. Keep process IDs and locks on one worker. Protect raw logs as tender content. Send only redacted events to Cloud Logging. |
| [Intake](../../pipeline/intake.py) writes `intake/*.json`, `intake.json`, `files.json` and `b/` including pages, thumbnails, lines and manifest. | Each attempt uses private scratch space. PostgreSQL retains the file inventory, checked previews and cited page images. |
| [Reader](../../pipeline/read.py) writes `calls/`, incomplete answers, `calls-*/` and `cuts/`. [Gateway](../../ai_gateway/serve.py) stores model copies and counts. | PostgreSQL holds saved answers, receipts, cuts and retry decisions. The gateway uses a separate seven-day staging bucket and Firestore counters. |
| [Result](../../pipeline/run.py) writes `bundle.json`, `report.json` and `b/{labels,overlaps,guides,files}.json`. | PostgreSQL publishes the result and verified sources under the current lease. Corrections and approvals remain tied to the reviewed revision. |
| [Temporary files](../../pipeline/__init__.py), `unzipped/`, archive parts, guard directories and `tmp/`. | Private scratch disk per worker attempt. Recreate from the manifest and checkpoints. Never mount a bucket over the run folder. |
| [Backup and restore](../../api/backup.py) write `state/server.lock`, `backups/estim-*.db`, parts and `state/*-replaced.db`. The pilot's VM also took disk snapshots. | Cloud SQL backups and point-in-time recovery. Copy protected objects and manifests to a separate backup bucket. Reconcile revocations and deletions before reopening an isolated restore. |
| The pilot's machine setup wrote `.env`, release folders, build caches, symlinks, Caddy and systemd configuration, journals and `/run/estim-*`. | Secret Manager, pinned images in Artifact Registry, Cloud Run revisions, managed TLS and redacted logs. Drop deployment scratch files. |
| [Browser state](../../app/src/state/sync.ts) and [exports](../../app/src/export/) write local changes and downloaded files. | Keep the outbox scoped to the current identity and firm. PostgreSQL owns accepted changes. Downloads stay on the user's device. Record the approved revision and export event. |

## Development cost

Budget **about $57–59 per month** for a private development release with eight total hours of
reader uptime. This assumes 730 hours per month in Finland and the example traffic below, at
USD list prices checked 20 December 2026 (21 December for the reader and the load balancer). Production is separate. Runtime has no monthly cutoff.
Count provisioning, startups, retries and the idle window in measured uptime.

| Expense | Monthly assumption | Estimate |
| --- | --- | ---: |
| [PostgreSQL](https://cloud.google.com/sql/pricing) | One zonal db-g1-small, 10 GiB SSD and 5 GiB of backups | $30.42 |
| [Boot disk](https://cloud.google.com/compute/disks-image-pricing) | 30 GiB balanced disk retained while stopped | $3.30 |
| [Reader](https://cloud.google.com/products/compute/pricing/general-purpose) | `n2d-standard-4`, 4 vCPUs and 16 GiB at $0.186052/hour for 8 hours | $1.49 |
| [Queue check](reader.md#on-demand-reader) | 43,800 checks, 0.1–1 billed second each, plus one schedule and one secret version | $0.40–2.39 |
| [App, parts and gateway](https://cloud.google.com/run/pricing) | 100,000 requests across all three, 10,000 active seconds per service including SQL proxies | $1.63 |
| [Load balancer](https://cloud.google.com/vpc/network-pricing#lb) | Two forwarding rules on one address, which is free while attached | $18.25 |
| [Files](https://cloud.google.com/storage/pricing), [images](https://cloud.google.com/artifact-registry/pricing), [counters](https://cloud.google.com/firestore/pricing), [DNS](https://cloud.google.com/dns/pricing) and [secrets](https://cloud.google.com/secret-manager/pricing) | 17 GiB standard, 5 GiB images, 100,000 reads and writes in eur3, 100,000 DNS queries, nine other versions | $2.00 |

[Cloud Scheduler](https://cloud.google.com/scheduler/pricing) bills per schedule. The wake service
and SQL proxy share a request, using 2 vCPUs and 1 GiB in total. Measure actual billed time,
including cold starts. One full day of continuous reader uptime adds about $4.47 in compute.
An outage that keeps the reader running all month can add about $136 in compute alone.
Exclude model usage, transfer, taxes, extra backups, telemetry, pilot overlap and public ingress
from this estimate. Verify actual usage and pricing before enabling a release.

## Browser login in development

The [development release](reader.md#development-release) is private by default. It still needs pinned
images and secret versions, a prepared database and the password policy below. Complete the private
access checks first. To allow desktop login, set `public_app = true` inside the development `release`.
Review the plan for external ingress and a disabled Cloud Run invoker IAM check on `estim-dev`
alone. Anyone can then reach that service over HTTPS. Parts, gateway and wake keep internal ingress
and IAM checks. Bucket grants and model limits stay unchanged. Production rejects the release.

Use the `development_login_url` output. Estim checks the exact `Host` on every request and the HTTPS
`Origin` on writes, so it answers one host, the demo address in the `domain` variable. `public_host` in the
release overrides it. Set to the native `estim-dev-<project-number>.europe-north1.run.app`, Terraform checks it
against Cloud Run's reported URLs. Cloud Run must allow its native URL and the project policy must permit this
ingress and invoker setting. The run.app address answers 403 while the app answers the domain.

A [global load balancer](infra/balancer.tf) serves the domain, and plain HTTP there answers 308 to HTTPS. Its
Certificate Manager certificate is proven by DNS: the CNAME record in the `public_address` output lets it become
`ACTIVE` while the A record still points elsewhere. Until then an apply that would move the app to the domain stops
before Cloud Run changes, so a new environment starts with `public_host` set to its run.app host. The deploy's check
asks `APP_URL`, a secret of the environment `development`, so it must name the host the app answers.

The commit that made the domain the default host changes `infra/`, so its development run stops before building,
and so does every later merge until `APPLIED` names it. To switch, apply from that commit's tree, point the A
record at the output's IP, set `APP_URL` to `https://` and the domain, then set `APPLIED` to the commit.
**To roll back the domain**, start the pilot VM if it was stopped and point the A record back at it. After one
TTL, set `public_host` to the run.app host in the private release file and apply, then set `APP_URL` back to
that address. A request straight to the run.app address carries one entry from Google in `X-Forwarded-For`, the
visitor's. So first change `address()` in the [app](../../api/serve.py) to read the last entry. With the second from
the end, visitors share one login limit, and one who writes an entry chooses the address it is counted by.
The same holds in a new environment until the app answers the domain, so invite nobody there before that.

The [app](../../api/serve.py) opens only its static files, login and password reset without a session.
Firms and their estimators are added with a private tool outside this repository. Before inviting
estimators, test the exact URL from a desktop with a test account. Check secure cookies, logout, denial
of anonymous file requests and login throttling from separate networks. The app counts each visitor by the
address the load balancer writes ([Behind a proxy](../../api/README.md#behind-a-proxy)), and its log names
that address when it refuses a try. Compare it with the visitor's address in Cloud Run's request log.

**To roll back**, set `public_app = false` on the same release. The URL check can fail after the service
changes, so roll back on a mismatch. Verify internal ingress, restored invoker checks and denial from
an external browser. Closing ingress leaves existing sessions intact.

## Before live use

1. Use [one state](infra/main.tf) and one deployment identity per new project. Give neither principal access to the
   other project or state. Review inherited grants and bucket names. Leave `release` unset for the first plan.
   The app may read its login key and database URL. The gateway gets its own secrets, staging bucket and counters.
   The app can create and read objects under `originals/` in each provisioned firm bucket.
   Map [each firm](../../api/README.md#private-uploads) to its unique suffix. Verify that the app cannot
   list, replace or delete objects. Only the broker gets additional read access under that prefix.
   The reader and gateway get no originals. Backup buckets get no runtime grants.
2. Provider 8.12.0 saves the Identity Platform client key in state. To keep it out of a new development
   state, first review and apply a plan with `-target=google_project_service.api` and no release.
   Initialize Identity Platform separately and configure the development host, email and password
   sign-in, and disabled user signup and deletion.
   On every subsequent plan, pass only the six [verified_development_login](infra/main.tf) fields from
   a fresh config read. Never pass the full response or import the login resource.
   Configure the password policy separately in each Identity Platform project, with Admin v2
   `projects.updateConfig` and `updateMask=passwordPolicyConfig`: `{"passwordPolicyConfig":
   {"passwordPolicyEnforcementState": "ENFORCE", "forceUpgradeOnSignin": true, "passwordPolicyVersions":
   [{"customStrengthOptions": {"minPasswordLength": 8}}]}}`. The [app](../../api/identity.py) checks it before
   each sign-in. The provider does not expose that policy. Verify forced upgrades and at least eight characters at
   sign-in. Populate secret versions outside Terraform. Never reuse login keys, tokens or passwords across projects.
3. Use the [service roles and connection settings](reader.md#development-release) for a fresh database.
   Only private IP and connector access are enabled. Test failover, pool recovery and production denial of
   every development identity.
4. With `K_SERVICE`, [startup](start.sh) requires
   `DATABASE_URL` and requests `0.0.0.0:$PORT` with the exact HTTPS origin.
   Verify login across live revisions, throttling, revocation and two firms with the same project name.
5. Test the largest planned submission against the app's 60-second timeout. Confirm the job receipt
   returns before the worker rereads the parts.
   Open transfers expire after 24 hours. Cleanup of expired or cancelled objects still needs a retention decision.
   Keep [all services](infra/services.tf) private until the access checks pass. The development gateway has
   the pilot's limits and the Vertex user role. Limit the reader to its own gateway and attempt.
6. This plan rejects production releases. A separate promotion change needs a passing development revision
   for the exact commit and image digests. Reconcile project counts, edits, pins and file
   versions. Prove restore and rollback before removing the old machines, disks, addresses, buckets or identities.
