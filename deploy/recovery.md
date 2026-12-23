# Rehearse recovery in isolation

Never point the old shared-access server at a restored copy. A rollback uses a
compatible **PostgreSQL** API with the same access checks. Normal startup on the VM still requires
`DATABASE_URL`. Stop if the previous release cannot run against the recovered schema.

## Local drill

Use synthetic inputs, Python 3.12 and PostgreSQL 17 on a private Unix socket, with `initdb` and
`pg_ctl` on PATH. Only the [operator tool](../tools/recover.py)'s explicit `mirror` command makes storage requests.
Use a dedicated socket-only cluster, a mode 0700 socket directory and the local postgres user. Use a fresh
database for each output, with [the schema](../api/schema.sql) and [service roles](managed/services.sql)
installed. Keep all clients off each target. All directories must be private and frozen.
Protect the archive as tender data. Keep its returned digest separately in trusted storage.

## Backup, restore and rollback

Freeze writers and dispatch first. Use an independently verified, current socket-only PostgreSQL copy
with `READ COMMITTED` isolation. An older snapshot could miss a deletion even after locking the tables.
In the **current** independent authority copy, record every deleted tender or original in
`estim.recovery_exclusions(firm,tender,version)` before purge. Version can be null for whole tenders.
A tender deleted in the app is recorded in the same transaction.
One deleted file excludes the entire tender including derived pages, results and job data. Retain the
deletion record beyond every affected backup. This table gates recovery only. It does not erase live data.
Format 2 binds tender, firm and version IDs from the live rows, submitted inputs and deletion records.
Recreate older backups from a verified frozen source. Resolve conflicting bindings before retrying.
A tender that is not managed stops the mirror, the backup and the restore: its files are in no bucket.

### Fetch new managed originals

Use a private recovery host with temporary encrypted storage. The estimator's computer can stay empty.
The host needs a separately approved machine identity with object read access to the relevant firm buckets.
The command uses the fixed metadata endpoint and takes no keys, object names or bucket names. It needs no
list, write or delete permission. Keep the application, worker and part broker grants unchanged.

Start with an empty private `$data` directory. Keep an independent backup of the database with its
generation receipts. The mirror only creates `$data/objects`. Keep the same database frozen through backup.
Set `$project` to the verified Google project of the uploaders and firm buckets.

```sh
umask 077
.venv/bin/python -I tools/recover.py mirror --socket "$sock" --current candidate --bucket-project "$project" --output "$data/objects"
```

The [mirror](../tools/originals.py) checks deletion bindings and skips excluded tenders before any
object read. It checks each retained upload against the firm's bucket mapping and reads metadata and
bytes at the exact recorded generation. It checks sizes, part SHA-256 values and any recorded whole-file
hashes, then hashes the written files again. Only a checked tree appears at the fresh destination.

An open or cancelled upload without a job counts once in `incomplete`. The mirror keeps each part with
a receipt and checks the metadata of every remaining part. Only an explicit absence permits a gap.
Exit 2 flags these uploads for manual review. Continue the backup with the checked tree. Restore keeps
these uploads cancelled and creates no job.

If a stored part lacks a receipt, a metadata check fails or a submitted upload lacks any part, stop
and reconcile before retrying. Never substitute a newer generation or drop a project to pass the check.

### Archive and restore

Keep the archive in independent protected storage. Budget for both copies. The mirror digest covers
only `objects`. Use the **backup** command's digest for the checks below. After checking the archive,
discard the scratch copy.

```sh
.venv/bin/python -I tools/recover.py backup "$data" --socket "$sock" --current candidate --output "$archive"
.venv/bin/python -I tools/recover.py check "$archive" --digest "$digest" --max-age-hours 24
.venv/bin/python -I tools/recover.py restore "$archive" --digest "$digest" --socket "$sock" --current candidate --target drill --output "$restored"
.venv/bin/python -I tools/recover.py rollback "$archive" --digest "$digest" --socket "$sock" --current candidate --target fallback --output "$rollback"
```

Restore and rollback apply the same checks. Both need a separately verified current database or up-to-date
point-in-time copy, including all revocations, deletions, edits, decisions and provider receipts. **Stop if
it is unavailable or stale.** Never use the archive as its own authority. Use the same PostgreSQL major,
schema and time zone. JSON timestamps enter review hashes. A changed history or later bill blocks rollback.
Reconcile from the latest protected copy and take another backup before retrying.

Only unchanged current memberships and assignments survive. Sign in again. Check project access,
drawings, quantities, totals, approval history and Excel with the candidate and fallback builds in
isolation. Confirm a revoked user cannot see either copy. Leave the failed target offline. Never reuse
a partial directory or database. No command changes routing or starts a service.

## Alerts and release gates

- Exit 1 means recovery failed. Alert on a missing, damaged or overdue copy. Run `check` with the approved
  age limit after each backup and independently on a timer. The example uses 24 hours.
- Exit 2 means the isolated copy needs manual review. Resolve missing owners, cancelled transfers, held
  jobs and unknown bills. Inspect `provider_steps` by request key against an independent billing ledger.
  Never retry a charge to learn its outcome. Restored jobs cannot dispatch, even after worker grants return.
- Exit 0 means the local check passed. A custodian must separately approve any new service grants, cutover
  and live testing. No sessions, invitations, worker leases, creation, reading or service grants carry over.

Before production, test independent backup storage, point-in-time recovery, object generation remapping,
deletion capture and alert delivery. Monitor the backup process itself for missed runs. No live alert
destination, recovery identity, archive upload, retention period or recovery-time commitment is configured here.
