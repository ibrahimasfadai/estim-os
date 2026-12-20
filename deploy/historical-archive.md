# Rehearse storage for imported tenders

Run the [synthetic rehearsal](../tests/test_historical_archive.py) with the
[local recovery prerequisites](recovery.md#local-drill). It uses disposable PostgreSQL and a storage stand-in.

```sh
ESTIM_REQUIRE_POSTGRES=1 .venv/bin/python -I -m pytest -q tests/test_historical_archive.py
```

The [operator adapter](../tools/historical_archive.py) takes an injected storage client and a dedicated
owner connection to a frozen, socket-only database using `READ COMMITTED`. It has no credential loader
or command line.

1. Verify the storage project and each firm's unique `firm_buckets` mapping independently. Keep the
   migration output private and frozen. Check current `recovery_exclusions` before either pass.
2. `archive(db, objects, source)` checks the retained `projects` and `runs` trees against the private
   import inventory. It creates opaque `history/` objects in the corresponding firm buckets, reads back
   each generation in chunks of at most 4 MiB and checks each file's SHA-256. One transaction adds
   receipts to `legacy_imports.inventory.archive`. Both calls return a count of retained tenders.
3. Protect the **post-transfer database** independently. It holds the only path index and generation
   receipts. Take a new backup. Before retiring scratch, rehearse `restore(current, objects, output)`
   into a fresh private directory and run the [recovery checks](recovery.md#backup-restore-and-rollback).
   Supply managed upload data separately. Stop if current authority or deletion records are stale.

Keep all runtime identities outside `history/`. The existing app and broker grants cover only
`originals/` in firm buckets. Before live use, verify inherited IAM and separate operator create/read
access. This drill provisions nothing. A failed transfer can leave unreferenced private objects. Check
for committed receipts before retrying. Reconcile orphans and physical erasure separately. Any excluded
version withholds the whole tender. Neither pass lists, overwrites or deletes bucket objects.
