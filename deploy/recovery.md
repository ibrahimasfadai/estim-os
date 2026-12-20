# Rehearse recovery in isolation

Keep the pilot frozen. Never point the old shared-access server at a restored copy. A rollback uses a
compatible **PostgreSQL** API with the same access checks. Normal startup on the VM still requires
`DATABASE_URL`. Stop if the previous release cannot run against the recovered schema.

## Local drill

Use synthetic inputs, Python 3.12, Node 24+ and PostgreSQL 17 on a private Unix socket. From the repository
root with `initdb` and `pg_ctl` on PATH, run the [recovery drill](../tests/test_recovery.py) and the
[two-firm bucket drill](../tests/test_original_mirror.py).

```sh
ESTIM_REQUIRE_POSTGRES=1 .venv/bin/python -I -m pytest -q -s tests/test_recovery.py tests/test_original_mirror.py
```

The drill creates disposable databases and uses loopback identity, private file and model stand-ins.
Only the [operator tool](../tools/recover.py)'s explicit `mirror` command makes storage requests.
The tests intercept those requests and the machine identity lookup. For manual drills use a dedicated
socket-only cluster, a mode 0700 socket directory and the local postgres user. Use a fresh database for
each output, with [the schema](../api/schema.sql) and [service roles](managed/services.sql) installed
as in the tests. Keep all clients off each target. All directories must be private and frozen.
Protect the archive as tender data. Keep its returned digest separately in trusted storage.

## Pilot inventory and map

Copy the frozen pilot's `state/estim.db` with its SQLite journal, `projects/<slug>/tender`, optional
`upload.json` and all of `runs/<slug>`. For a path whose contents changed, supply each retained original at
`projects/<slug>/versions/<sha256>/<path>`. Keep each original ZIP and its run's `unzipped` tree.
Every expanded member must match the archive under the full intake path. Retain a replaced ZIP as a
whole archive in `versions`. A standalone member cannot replace it. Preserve genuine directories named
with a `.zip` suffix in the tender tree. If intake lacks the archive's
own digest, member checks cannot prove the original ZIP packaging. Verify provenance separately and
resolve ambiguous copies, broken entries and missing originals before import. Leave credentials,
answer keys and unrelated directories outside. Resolve unfinished removals, reused slugs, missing versions,
unattributed edits and incomplete or unpinned runs before import. Never infer a pin, owner or author.

```sh
umask 077
.venv/bin/python -I tools/recover.py inventory "$pilot"
.venv/bin/python -I tools/recover.py migrate "$pilot" --mapping "$map" --socket "$sock" --target candidate --output "$data"
```

Review each inventory and identity independently. In a private JSON file replace F, P and T with fixed UUIDs.
Use a verified issuer and subject per person. List every historical author per project, including former staff
who need no membership or assignment. An admin needs a separate assignment to read a tender.

```json
{
  "inventory": "<reviewed digest>",
  "people": {"P": {"issuer": "<identity project>", "uid": "<verified subject>"}},
  "firms": {"F": {"name": "<firm>", "members": {"P": "admin"}}},
  "tenders": {"<slug>": {"id": "T", "firm": "F", "assignments": {"P": "owner"},
                         "authors": {"<historical who>": "P"}}}
}
```

When inventory returns `unindexed`, review the reports missing a calls index and the exact saved reply
sets separately. After review, include that object (run count, reply count and digest) as a top-level
`unindexed` field in the map. A stale acknowledgement or a mismatched existing index blocks import.
The import reports unverified counts. Each affected run keeps `unverifiedReplies` in the private
`legacy_imports.inventory` alongside the frozen file hashes. This proves only what was copied.
No provider receipt, charge, attempt, approval or verification is inferred. Reconcile billing separately.

Member roles are `admin` and `member`. Tender roles are `owner`, `editor` and `viewer`. Keep at least one
mapped owner per tender. The import checks every input against intake, keeps the full run and replacement
history, and compares reported hours and the app's recalculated totals after replaying ordered edits.
Resolve duplicate numbers, changed override targets (including older runs), inconsistent page lines
and missing evidence against the original records before proceeding. Never silently reassign an edit.
`pilot-bundle.json` preserves the old bytes. The served copy uses the tender UUID in `meta.id`.
Old estimates remain inspectable with their original evidence. No managed approval or verified citation
is inferred. A managed approval requires a new checked reading and an explicit decision.

Use a fresh schema and rerun the checked import for a pilot migrated with an earlier rehearsal build.
For each historical run the importer writes a summary, file hashes and only the estimate screen's
assets to `legacy_runs` and `legacy_assets`. The app sees only the assigned, pinned run. Its database
role cannot read the private inventory, raw replies or tender originals. An empty API disk is sufficient.
Treat HTTP 503 on an imported estimate as a recovery incident. Compare the database assets with the
protected tree before reopening. Never mount a fallback directory to conceal a missing asset.

## Backup, restore and rollback

Freeze writers and dispatch first. Use an independently verified, current socket-only PostgreSQL copy
with `READ COMMITTED` isolation. An older snapshot could miss a deletion even after locking the tables.
In the **current** independent authority copy, record every deleted tender or original in
`estim.recovery_exclusions(firm,tender,version)` before purge. Version can be null for whole tenders.
One deleted file excludes the entire tender including derived pages, results and job data. Retain the
deletion record beyond every affected backup. This table gates recovery only. It does not erase live data.
Format 2 binds tender, firm and version IDs from the live rows, submitted inputs and deletion records.
Recreate older backups from a verified frozen source. Resolve conflicting bindings before retrying.

### Fetch new managed originals

Use a private recovery host with temporary encrypted storage. The estimator's computer can stay empty.
The host needs a separately approved machine identity with object read access to the relevant firm buckets.
The command uses the fixed metadata endpoint and takes no keys, object names or bucket names. It needs no
list, write or delete permission. Keep the application, worker and part broker grants unchanged.

For managed uploads alone, start with an empty private `$data` directory. For a mixed backup, first
[restore the historical archive](historical-archive.md) into a fresh `$data` directory, or use a
scratch copy of the importer's full private `projects` and `runs` output. Keep an independent backup of
the post-transfer database with its generation receipts. The mirror only creates `$data/objects`.
Keep the same database frozen through backup.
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
discard the scratch copy. Backup and restore also verify the legacy database projection against its trees.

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

Only unchanged current memberships and assignments survive. Sign in again. Check project access, current
pins, drawings, quantities, totals, approval history and Excel with the candidate and fallback builds in
isolation. Confirm a revoked user cannot see either copy. Leave the failed target offline. Never reuse
a partial directory or database. No command changes routing or starts a service.
The earlier PostgreSQL API needs the rollback tool's isolated `runs` and `projects` trees.
The current build reads the imported estimates from the restored database alone.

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
