# Managed services for Estim

**Keep the pilot on its existing release.** This revision requires PostgreSQL. The [legacy installer](../machine.sh)
stops before changing the machine outside its simulator rehearsal. Do not use the legacy deploy or setup workflows
for this revision. The [pull request check](../../.github/workflows/check.yml) builds and tests the managed app,
parts broker, gateway and consumer. It has no deployment step.

Run `deploy/managed/check.sh` from the repository root with Docker and OpenSSL. It downloads pinned images
and dependencies. The test loads the [schema](../../api/schema.sql) and [service grants](services.sql) into
disposable PostgreSQL 17. The Linux amd64 images share a password-protected Unix socket and an isolated network
with only loopback. Each role has a separate non-owner login. The apps use the managed listener.

An assigned, verified account signs in on one instance and opens its tender state on the other. Logout there
requires `X-Estim-Session`. Both instances then reject the old cookie. The check reopens an Excel export,
loads the reader's OCR data, fonts and type contract, and probes both private listeners. The installed
consumer handles [three synthetic jobs](job_check.py) on bounded scratch. Two exceed the limit and the
third reaches the closed gateway. The check rejects any provider request, charge record or lingering lease.
Terraform checks formatting, validates the configuration and runs [mock plans](infra/isolation.tftest.hcl).

The existing Python test step also runs [membership tests](../../tests/test_membership.py) with local PostgreSQL
and Chromium. It checks `initdb` and `pg_ctl` in the directory reported by `pg_config --bindir` and sets
`ESTIM_TEST_BROWSER=1`. No shared database or Google credentials are needed.

See [private reading services](reader.md) for the offline consumer, parts broker and gateway proof.

## What must survive an instance restart

Paths are relative to `$ESTIM_DATA`. A run is `runs/<project>/<run>`. Cloud Run's writable filesystem is
[temporary](https://docs.cloud.google.com/run/docs/container-contract). The managed check has no SQLite fallback.

| Current writer and files | Destination |
| --- | --- |
| [Store](../../api/store.py) and [identity](../../api/identity.py) write `state/estim.db`, its journal and WAL. | Cloud SQL for PostgreSQL holds sessions, pins, edits, authors and removals. Identity Platform holds accounts. Discard old sessions and legacy credentials during migration. |
| [Upload](../../api/reading.py) writes `projects/.upload-*`, `projects/<project>/tender/**` and `upload.json`. | Private firm bucket for immutable originals. PostgreSQL for upload intent, manifest, owner, digest, size and accepted generation. Expire unfinished transfers. |
| [Removal](../../api/reading.py) renames projects and runs to `.removing-*` and writes a marker and `.part`. | PostgreSQL records revocation and pending deletion first. Retry object deletion by generation and retain the deletion record through restores. |
| [Runner](../../pipeline/run.py) writes `run.json`, `events.jsonl`, `lock` and `log.txt`. The API locks the runs directory. | PostgreSQL stores attempts, leases, cancellation and ordered progress. Keep process IDs and locks on one worker. Protect raw logs as tender content. Send only redacted events to Cloud Logging. |
| [Intake](../../pipeline/intake.py) writes `intake/*.json`, `intake.json`, `files.json` and `b/` including pages, thumbnails, lines and manifest. | Firm bucket by version and attempt. Replace local paths with authorized references when materializing a run. |
| [Reader](../../pipeline/read.py) writes `calls/`, incomplete answers, `calls-*/` and `cuts/`. [Gateway](../../ai_gateway/serve.py) stores model copies and counts. | Protect answers in the firm bucket. Keep provider receipts and retry decisions in PostgreSQL. Rebuild cuts locally. Give model copies a separate seven-day staging bucket. Keep gateway limits in Firestore. |
| [Result and rebuild](../../pipeline/run.py) write `bundle.json`, `report.json`, `b/{labels,overlaps,guides,files}.json` and `replaced-*/`. | Store immutable revisions in the firm bucket. Publish one revision pointer in PostgreSQL after checking the active lease. |
| [Temporary files](../../pipeline/__init__.py), `unzipped/`, archive parts, guard directories and `tmp/`. | Private scratch disk per worker attempt. Recreate from the manifest and checkpoints. Never mount a bucket over the run folder. |
| [Backup and restore](../../api/backup.py) write `state/server.lock`, `backups/estim-*.db`, parts and `state/*-replaced.db`. [The VM](../golive.sh) also takes disk snapshots. | Cloud SQL backups and point-in-time recovery. Copy protected objects and manifests to a separate backup bucket. Reconcile revocations and deletions before reopening an isolated restore. |
| [Machine setup](../machine.sh) writes `.env`, release folders, build caches, symlinks, Caddy and systemd configuration, journals and `/run/estim-*`. | Secret Manager, pinned images in Artifact Registry, Cloud Run revisions, managed TLS and redacted logs. Drop deployment scratch files. |
| [Browser state](../../app/src/state/sync.ts) and [exports](../../app/src/export/) write local changes and downloaded files. | Keep the outbox scoped to the current identity and firm. PostgreSQL owns accepted changes. Downloads stay on the user's device. Record the approved revision and export event. |

## Monthly planning estimate

The original **$154 per month** estimate covers the baseline below. It excludes the new consumer VM, broker,
proxy sidecars, DNS, additional secrets, model calls, transfer, taxes and overlap with the pilot.
Reprice the full topology before approval. The table uses an illustrative workload. Prices are USD for Finland
(`europe-north1`) on 20 December 2026, except Firestore in `eur3`. Use 730 hours and list prices before shared credits.

| Store or service and monthly assumption | Development | Production |
| --- | ---: | ---: |
| [Cloud SQL Enterprise](https://cloud.google.com/sql/pricing) compute. Zonal `db-g1-small` at $0.0385/hour. Regional HA with 1 vCPU at $0.0909/hour and 3.75 GiB at $0.0154/GiB-hour. | $28.11 | $108.51 |
| [SQL storage](https://cloud.google.com/sql/pricing) with 10 GiB SSD at $0.187 or 20 GiB HA SSD at $0.374. Add 5 or 10 GiB of used backups at $0.088. | $2.31 | $8.36 |
| [Standard Cloud Storage](https://cloud.google.com/storage/pricing) at $0.02/GiB. Firm files, staging and retained copies average 10 + 2 + 5 GiB or 100 + 10 + 50 GiB, including soft deletes. | $0.34 | $3.20 |
| [Object operations](https://cloud.google.com/storage/pricing#operations-pricing) with 10,000 class A and 100,000 class B requests at $0.005 and $0.0004 per thousand. | $0.09 | $0.09 |
| [Firestore](https://cloud.google.com/firestore/pricing) with 0.1 GiB at $0.18/GiB and 100,000 reads and writes each at $0.06 and $0.18 per 100,000. | $0.26 | $0.26 |
| [Secret Manager](https://cloud.google.com/secret-manager/pricing) with five active versions at $0.06 and 10,000 accesses at $0.03. | $0.33 | $0.33 |
| [Artifact Registry](https://cloud.google.com/artifact-registry/pricing) with 2 GiB at $0.10/GiB. | $0.20 | $0.20 |
| [Cloud Run](https://cloud.google.com/run/pricing) with 100,000 total requests, 10,000 active seconds each for app and gateway. 20,000 vCPU-seconds at $0.000024, 25,000 GiB-seconds at $0.0000025 and $0.40/million requests. | $0.58 | $0.58 |
| [Email login](https://cloud.google.com/identity-platform/pricing) for 100 active users and [logging](https://cloud.google.com/stackdriver/pricing) below 50 GiB/project. | $0 | $0 |
| **Total** | **$32.22** | **$121.53** |

## Before live use

1. Use [one state](infra/main.tf) and one deployment identity per new project. Give neither principal access to the
   other project or state. Review inherited grants and bucket names. Leave `release` unset for the first plan.
   The app may read its login key and database URL. The gateway gets its own secrets, staging bucket and counters.
   The app can create and read objects under `originals/` in each provisioned firm bucket.
   Map [each firm](../../api/README.md#private-uploads) to its unique suffix. Verify that the app cannot
   list, replace or delete objects. Only the broker gets additional read access under that prefix.
   The reader and gateway get no originals. Backup buckets get no runtime grants.
2. Configure the [password policy](../golive.sh#L197) separately in each Identity Platform project. The provider
   does not expose that policy. Verify forced upgrades and at least eight characters at sign-in. Populate secret
   versions outside Terraform. Never reuse login keys, tokens or passwords across projects.
3. Use the [service roles and connection settings](reader.md#development-release) for a fresh database.
   Only private IP and connector access are enabled. Test failover, pool recovery and production denial of
   every development identity.
4. With `K_SERVICE`, [startup](start.sh) requires
   `DATABASE_URL` and requests `0.0.0.0:$PORT` with the exact HTTPS origin.
   Verify login across live revisions, throttling, revocation and two firms with the same project name.
5. Test the largest planned submission against the app's 60-second timeout. Confirm the job receipt
   returns before the worker rereads the parts.
   Open transfers expire after 24 hours. Cleanup of expired or cancelled objects still needs a retention decision.
   Keep [all services](infra/services.tf) private until the access checks pass. The gateway has zero limits
   and no model grants. Before enabling it, require scoped object access, separate gateway tokens, reviewed
   Vertex permissions, processing locations and a budget. Limit the reader to its own gateway and attempt.
6. This plan rejects production releases. A separate promotion change needs a passing development revision
   for the exact commit and image digests. Reconcile project counts, edits, pins and file
   versions. Prove restore and rollback before removing the old machines, disks, addresses, buckets or identities.
