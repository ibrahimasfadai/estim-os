"""Private, explicitly invoked rehearsal. No SDK, auto-instrumentation, IO transport or global provider."""
import json
import math
from dataclasses import dataclass, field

from psycopg import Connection

MODELS = frozenset({"gemini-3.8-flash", "gemini-4-neon", "gemini-4-carbon", "gemini-4-hydrogen",
                    "gemini-decision-2", "gemini-embedding-2"})
PHASES = frozenset({"list", "embed", "decision", "form", "frame", "posts", "review", "check"})


@dataclass
class MemoryReceiver:
    payloads: list[bytes] = field(default_factory=list)

    def accept(self, payload: bytes):
        self.payloads.append(payload)


def local(db: Connection):
    if not (db.autocommit and db.info.host.startswith("/") and db.execute(
            "SHOW listen_addresses").fetchone() == ("",)):
        raise ValueError("use a disposable socket-only database in autocommit mode")


def rehearse(db: Connection, receiver: MemoryReceiver) -> int:
    """One OTLP/HTTP JSON root span per metered dispatch. Run outside all worker and gateway processes.

    Materialize a bounded snapshot before handing off any bytes. No SQL cursor, transaction, lease or delivery
    waits on this sink. Repeating the rehearsal preserves the same private step-to-trace mapping.
    """
    local(db)
    rows = db.execute("""
        SELECT trace_id, model, split_part(split_part(step,':',1),'-',1),
            (extract(epoch FROM dispatched)*1e9)::bigint, (extract(epoch FROM settled)*1e9)::bigint,
            CASE WHEN usd IS NULL THEN 'unknown' WHEN status IN (401,403) THEN 'denied'
                 WHEN status=422 THEN 'blocked' WHEN status<>200 THEN 'failed'
                 WHEN late THEN 'late' ELSE 'ok' END, input_tokens, output_tokens
        FROM estim.provider_steps WHERE settled IS NOT NULL ORDER BY settled DESC LIMIT 1000
    """).fetchall()
    received = 0
    for trace, model, phase, start, end, outcome, prompt, output in rows:
        if model not in MODELS or trace.version != 4 or start <= 0 or end < start:
            continue
        attributes = [
            {"key": "langfuse.observation.type", "value": {"stringValue": "generation"}},
            {"key": "gen_ai.request.model", "value": {"stringValue": model}},
            {"key": "langfuse.observation.metadata.outcome", "value": {"stringValue": outcome}},
        ]
        for kind, count in (("input", prompt), ("output", output)):
            if count is not None and count >= 0:
                attributes.append({"key": f"gen_ai.usage.{kind}_tokens", "value": {"intValue": str(count)}})
        span = {"traceId": trace.hex, "spanId": trace.hex[-16:], "name": phase if phase in PHASES else "reading",
                "kind": 3, "startTimeUnixNano": str(start), "endTimeUnixNano": str(end),
                "status": {"code": 1 if outcome == "ok" else 2}, "attributes": attributes}
        envelope = {"resourceSpans": [{"resource": {}, "scopeSpans": [{"scope": {}, "spans": [span]}]}]}
        try:
            receiver.accept(json.dumps(envelope, separators=(",", ":")).encode())
        except Exception:
            break  # Drop the remaining batch. Never log the exception or retry a job.
        received += 1
    return received


def _sample(service: str, phase: str, metric: str, value: float, severity: str = "INFO") -> dict:
    if type(value) not in (int, float, bool) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid health measurement")
    return {"metric": metric, "value": float(value), "severity": severity, "labels": {
        "environment": "local", "service": service, "phase": phase, "outcome": severity.lower()}}


def job_health(db: Connection) -> list[dict]:
    """Dry structured log entries for log-based metrics. No free text, identifiers or per-job dimensions."""
    local(db)
    rows = db.execute("""
        WITH phases(phase) AS (VALUES ('verification'), ('reading')), active AS (
            SELECT CASE WHEN j.state='pending_verification' THEN 'verification' ELSE 'reading' END AS phase,
                extract(epoch FROM statement_timestamp()-s.waiting_since) AS queued,
                CASE WHEN s.running THEN extract(epoch FROM statement_timestamp()-
                    coalesce(j.progress,a.started)) END AS idle,
                CASE WHEN j.first_source IS NULL THEN extract(epoch FROM statement_timestamp()-j.submitted) END AS wait,
                s.expired
            FROM estim.jobs j JOIN estim.job_status s ON s.id=j.id
            LEFT JOIN estim.job_attempts a ON (a.firm,a.job,a.id)=(j.firm,j.id,j.attempt)
            WHERE s.state NOT IN ('completed','stopped')
        )
        SELECT phase,greatest(0,max(queued)),greatest(0,max(idle)),greatest(0,max(wait)),
            count(*) FILTER (WHERE expired)
        FROM phases LEFT JOIN active USING (phase) GROUP BY phase
    """).fetchall()
    samples = []
    for phase, queue, idle, wait, expired in rows:
        for name, age in (("queue_seconds", queue), ("idle_seconds", idle), ("source_wait_seconds", wait)):
            samples.append(_sample("worker", phase, name, float(age), "WARNING" if age >= 120 else "INFO"))
        samples.append(_sample("worker", phase, "expired_leases", expired, "WARNING" if expired else "INFO"))
    bills = db.execute("""
        SELECT count(*) FILTER (WHERE p.unknown OR p.missing),
               count(*) FILTER (WHERE p.status IN (401,403) AND p.settled>=statement_timestamp()-interval '1 minute')
        FROM estim.step_billing p
    """).fetchone()
    assert bills
    for metric, count in zip(("ambiguous_bills", "provider_denials"), bills, strict=True):
        samples.append(_sample("gateway", "reading", metric, count, "ERROR" if count else "INFO"))
    return samples


def system_health(*, workers: int, cpu: float, memory: float, scratch: float, api_failures: int, sql_ok: bool,
                  backup_age: int | None, checked_ago: int | None, intact: bool) -> list[dict]:
    """Synthetic platform and independent backup probe inputs, ages in seconds. No managed checks here."""
    if type(sql_ok) is not bool or type(intact) is not bool:
        raise ValueError("invalid probe")
    missing = checked_ago is None or checked_ago >= 3600 or backup_age is None or checked_ago > backup_age
    return [
        _sample("worker", "system", "workers", workers, "INFO" if workers else "ERROR"),
        _sample("worker", "system", "cpu", cpu),
        _sample("worker", "system", "memory", memory),
        _sample("worker", "system", "scratch", scratch),
        _sample("api", "system", "api_failures", api_failures, "WARNING" if api_failures else "INFO"),
        _sample("sql", "system", "sql_available", sql_ok, "INFO" if sql_ok else "ERROR"),
        _sample("backup", "system", "backup_age_seconds", backup_age or 0,
                "ERROR" if backup_age is None or backup_age >= 86400 else "INFO"),
        _sample("backup", "system", "backup_check_missing", missing, "ERROR" if missing else "INFO"),
        _sample("backup", "system", "backup_corrupt", not intact, "INFO" if intact else "ERROR"),
    ]
