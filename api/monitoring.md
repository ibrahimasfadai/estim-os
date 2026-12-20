# Reading progress and cost checks

Run `ESTIM_REQUIRE_POSTGRES=1 ESTIM_TEST_BROWSER=1 .venv/bin/python -I -m pytest -q tests/test_operations.py tests/test_jobs.py tests/test_managed_reader.py tests/test_managed_service.py` with PostgreSQL tools and Chromium installed. Use synthetic fixtures only.

## Where to look

Open the reading in Estim. PostgreSQL measures verification wait from submission, reading wait from sealing, and replacement wait from lease expiry or return to the queue. A ticket or heartbeat alone never advances progress. First source measures time to the first saved checked citation with its page, in milliseconds from submission. Browser and network time are separate.

- After two minutes in queue, check assignment and worker capacity. For a live worker without progress, check the last saved file, page group or settled answer. If pages advance without a source, inspect evidence coverage. Keep incomplete totals blocked.
- After lease loss check worker exit, storage and SQL. Leave reclaim to the existing scheduler. Each phase allows three tickets. Contact support after exhaustion or scratch failure. Another submission can incur fresh charges.
- Check pause, day, month or cumulative budget on admission refusal. Only the existing explicit temporary delay can trigger an admission retry.
- A missing reply or unknown bill blocks replay. The recovery owner must match the independent bill and saved answer before any resumption. Never infer a zero charge from silence.

## Private operator view

For the local rehearsal only, the schema owner records a separate firm admin's approval in `operator_grants` for one tender and login session, a finite expiry and a reason (`billing`, `recovery` or `progress`). No runtime role can provision this. The operator also needs ordinary assignment and visibility. Open **Visa driftvy** to request `operations=1` on that run. Each inspection reaching the authorized tender records actor, approver, reason when available, time, action and outcome privately. Earlier session and assignment denials return no tender data. Reassignment, logout or loss of the approving role removes the grant. Recovery retains tender audit rows and omits grants.

The firm subtotal covers only this session's visible, individually approved tenders. Each logical step contributes its known USD once, including failures and late receipts. A live reservation shows the amount at dispatch. Missing usage stays unknown. No cancellation or retry permissions are added.

## Offline reading trace and cost

Run `ESTIM_REQUIRE_POSTGRES=1 .venv/bin/python -I -m pytest -q tests/test_operations.py -k 'not browser'` with PostgreSQL 17 tools on PATH. The fixtures use a disposable socket-only cluster and synthetic submissions. The [rehearsal](../tools/monitoring.py) runs separately from deliveries. Use an idle autocommit connection as the local schema owner and a synthetic job UUID.

```python
from tools.monitoring import MemoryReceiver, cost_breakdown, rehearse

receiver = MemoryReceiver()
assert rehearse(db, receiver, job=run) == 1
payload, = receiver.payloads
costs = cost_breakdown(db, run)
```

Each reading has a private random trace ID from submission. Omit `job` to take one snapshot per reading in submission order. Each [OTLP JSON](https://opentelemetry.io/docs/specs/otlp/) payload uses [Langfuse attributes](https://langfuse.com/integrations/native/opentelemetry). Span IDs stay stable across snapshots. The receiver runs after the query closes. A receiver error drops the remaining batch silently. There is no automatic capture, endpoint or network exporter.

- The root starts at submission. Queue spans include the cold wait before the first verification ticket and later waits for reading or replacement. The database cannot separate startup time from other queue time. Open work runs to the snapshot time with unset status.
- Verification and reading tickets are numbered separately. Each dispatch belongs to its original ticket, even on replay. Retry and continuation flags come from the managed step format. Admission waits without durable records cannot be reconstructed. A dispatch without a settlement time is a point unless still held. A late bill may extend beyond the stop.
- `first_checked_source` measures submission to the first saved checked source. Publication and stop are points. A refusal or failure uses the recorded stop time and fixed codes only. No raw labels, identity, paths, prompts, answers, settings, exception messages or amounts enter the payload. Unknown stages become `call` and unknown models are omitted.

Inspect `costs["total"]`, `costs["stages"]` and `costs["attempts"]` locally. These are separate groupings of the same PostgreSQL billing ledger. Each logical dispatch counts once. Known USD includes failed and late bills, which can overlap. Never add those subtotals to the total. `held` counts live reservations and `reserved_usd` is `None` if any hold lacks an amount. `unknown` counts unpriced steps outside a hold. `missing` flags unresolved replies even when the bill is known. Trace and cost queries are independent snapshots. Repeat both after settlement.

### Schema transition

Recreate disposable databases with [schema.sql](schema.sql). For an existing installation, plan a separate offline migration into the new schema with explicit column lists. Omit the new `jobs.trace_id` on import so each old job gets an independent random UUID. Keep the existing per-dispatch IDs. Adding the column alone leaves the old `authorized_jobs` row shape out of sync with `claimed_job` and omits the private step and ticket keys in `step_billing`. Restore older binary backups under their matching schema before conversion and take a fresh backup afterward. No runtime grant changes are required.

## Offline health

The [Monitoring](https://docs.cloud.google.com/monitoring/docs/monitoring-overview) and [Logging](https://docs.cloud.google.com/logging/docs/structured-logging) rehearsal returns local records only. Job measurements use database time. Provider access denials cover the preceding minute. Ambiguity persists until resolved. Platform and independent backup checks use synthetic inputs. Pass the number of readings needing a worker as `demand` to `system_health`. Zero workers is expected when the development reader is powered off and demand is explicitly zero. Positive or unknown demand, including an omitted probe, keeps the zero-worker alert. Check after capture and hourly, escalating missed checks, corruption or age of 24 hours.

Still unproved are upgrades of existing databases and backups, live identity and operator provisioning, actual provider billing, hosted trace ingestion, managed probes, alert delivery and clearing, isolated managed restore and release latency. These require separate approval and rehearsal. This work exercises a fresh schema and makes no hosting, retention, spending or recovery-target decisions.
