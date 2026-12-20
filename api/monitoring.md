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

## Offline diagnostics

[Local rehearsal](../tools/monitoring.py) requires a socket-only database. Run it independently of deliveries. It creates [OTLP JSON](https://opentelemetry.io/docs/specs/otlp/) for a memory receiver from up to 1,000 recent settled calls, using [Langfuse attributes](https://langfuse.com/integrations/native/opentelemetry). PostgreSQL retains the random trace mapping. Missing settlements appear in billing health. There is no automatic capture, endpoint or network exporter.

The [Monitoring](https://docs.cloud.google.com/monitoring/docs/monitoring-overview) and [Logging](https://docs.cloud.google.com/logging/docs/structured-logging) rehearsal returns local records only. Job measurements use database time. Provider access denials cover the preceding minute. Ambiguity persists until resolved. Platform and independent backup checks use synthetic inputs. Check after capture and hourly, escalating missed checks, corruption or age of 24 hours.

Still unproved are upgrades of existing databases and backups, live identity and operator provisioning, actual provider billing, hosted trace ingestion, managed probes, alert delivery and clearing, isolated managed restore and release latency. These require separate approval and rehearsal. This work exercises a fresh schema and makes no hosting, retention, spending or recovery-target decisions.
