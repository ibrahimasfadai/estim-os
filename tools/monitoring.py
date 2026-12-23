"""Private, explicitly invoked rehearsal. No SDK, auto-instrumentation, IO transport or global provider."""
import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import groupby
from uuid import UUID, uuid5

from psycopg import Connection
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row

MODELS = frozenset({"gemini-3.8-flash", "gemini-4-neon", "gemini-4-carbon", "gemini-4-hydrogen",
                    "gemini-decision-2", "gemini-embedding-2"})
PHASES = frozenset({"intake", "list", "embed", "decision", "form", "frame", "posts", "review", "check"})
STOPS = frozenset({"expired", "invalid_input", "reader_failed", "cancelled", "revoked", "reconciliation",
                   "attempts_exhausted", "provider_blocked", "invalid_provider_answer", "provider_refused",
                   "recovery_hold"})


@dataclass
class MemoryReceiver:
    payloads: list[bytes] = field(default_factory=list)

    def accept(self, payload: bytes):
        self.payloads.append(payload)


def local(db: Connection):
    if not (db.autocommit and db.info.transaction_status == TransactionStatus.IDLE and db.info.host.startswith("/")
            and db.execute("SHOW listen_addresses").fetchone() == ("",)):
        raise ValueError("use an idle, disposable socket-only database in autocommit mode")


# Keep the two projections on the same ledger keys. Replaying a saved answer never
# moves its dispatch to the new ticket. Only allowlisted stage names leave SQL.
_READING = """
    WITH tickets AS (
        SELECT firm, job, id, queued, started, ended, outcome,
               CASE phase WHEN 'pending_verification' THEN 'verification' ELSE 'reading' END AS phase,
               row_number() OVER (PARTITION BY phase ORDER BY started,id) AS number
        FROM estim.job_attempts WHERE job=%(job)s
    ), calls AS (
        SELECT b.*, CASE WHEN stage=ANY(%(stages)s) THEN stage ELSE 'call' END AS stage
        FROM estim.step_billing b
        CROSS JOIN LATERAL (SELECT split_part(split_part(step,':',1),'-',1) AS stage) label
        WHERE job=%(job)s
    )
"""


def cost_breakdown(db: Connection, job: UUID) -> dict:
    """Local only. Each grouping sums PostgreSQL numerics independently, including billed failures."""
    local(db)
    with db.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(_READING + """
            SELECT c.stage, t.phase || '-' || t.number AS attempt,
                count(c.usd) AS known, coalesce(sum(c.usd),0) AS usd,
                count(c.usd) FILTER (WHERE c.status<>200) AS failed,
                coalesce(sum(c.usd) FILTER (WHERE c.status<>200),0) AS failed_usd,
                count(c.usd) FILTER (WHERE c.late) AS late,
                coalesce(sum(c.usd) FILTER (WHERE c.late),0) AS late_usd,
                count(*) FILTER (WHERE c.status IN (401,403)) AS denied,
                count(*) FILTER (WHERE c.held) AS held,
                CASE WHEN count(*) FILTER (WHERE c.held AND c.reserved_usd IS NULL)=0
                    THEN coalesce(sum(c.reserved_usd) FILTER (WHERE c.held),0) END AS reserved_usd,
                count(*) FILTER (WHERE c.unknown) AS unknown,
                count(*) FILTER (WHERE c.missing) AS missing
            FROM estim.jobs j LEFT JOIN tickets t ON j.id=t.job
            LEFT JOIN calls c ON (c.firm,c.job,c.attempt)=(t.firm,t.job,t.id)
            WHERE j.id=%(job)s
            GROUP BY GROUPING SETS ((), (t.phase,t.number), (c.stage))
            HAVING count(j.id)>0 AND (grouping(t.number)=1 OR t.number IS NOT NULL)
                AND (grouping(c.stage)=1 OR c.stage IS NOT NULL)
        """, {"job": job, "stages": list(PHASES)}).fetchall()
    if not rows:
        raise LookupError("unknown reading")
    result: dict = {"stages": {}, "attempts": {}}
    for row in rows:
        stage, attempt = row.pop("stage"), row.pop("attempt")
        if stage:
            result["stages"][stage] = row
        elif attempt:
            result["attempts"][attempt] = row
        else:
            result["total"] = row
    return result


def _snapshot(db: Connection, job: UUID) -> list[dict]:
    # One statement per reading. Do not select amounts, raw labels, ticket IDs, content or failure messages.
    with db.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(_READING + """
            SELECT j.trace_id, j.submitted, j.sealed, j.requeued, j.first_source, j.refusal,
                s.state, s.reason, s.expired, j.lease_until, statement_timestamp() AS observed,
                CASE WHEN j.failure->>'reason' IN ('worker-capacity','record','gateway','provider','request',
                     'tries','handover','cut','incomplete','too-large','unsupported','input-unavailable')
                     THEN j.failure->>'reason' END AS failure,
                CASE WHEN split_part(j.failure->>'step','-',1)=ANY(%(stages)s)
                     THEN split_part(j.failure->>'step','-',1) END AS failed_stage,
                coalesce(j.finished, CASE WHEN s.state='stopped' AND s.reason='expired' THEN u.expires
                     WHEN s.state='stopped' AND s.expired THEN j.lease_until END) AS finished,
                t.phase, t.number, t.queued, t.started, t.ended, t.outcome,
                p.trace_id AS dispatch, p.dispatched, p.settled, p.model, p.input_tokens, p.output_tokens,
                c.stage, c.late, p.retry > min(p.retry) OVER (PARTITION BY p.step)
                    OR (c.stage<>'call' AND p.step ~ '^[^:]+:[1-9][0-9]*:[1-9][0-9]*$') AS retry,
                c.stage<>'call' AND p.step ~ '^[^:]+:[0-9]+:([2-9]|[1-9][0-9]+)$' AS continuation,
                CASE WHEN c.held THEN 'held' WHEN c.unknown THEN 'unknown'
                     WHEN c.status IN (401,403) THEN 'denied' WHEN c.status=422 THEN 'blocked'
                     WHEN c.status<>200 THEN 'failed' WHEN c.late THEN 'late'
                     WHEN c.missing THEN 'missing' ELSE 'ok' END AS result
            FROM estim.jobs j JOIN estim.job_status s ON s.id=j.id
            JOIN estim.uploads u ON u.tender=j.tender
            LEFT JOIN tickets t ON j.id=t.job
            LEFT JOIN calls c ON (c.firm,c.job,c.attempt)=(t.firm,t.job,t.id)
            LEFT JOIN estim.provider_steps p ON (p.firm,p.job,p.step,p.retry)=(c.firm,c.job,c.step,c.retry)
            WHERE j.id=%(job)s ORDER BY t.started,t.id,p.dispatched,p.trace_id
        """, {"job": job, "stages": list(PHASES)}).fetchall()


def _attribute(key: str, value: str | int | bool) -> dict:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    kind = "intValue" if isinstance(value, int) else "stringValue"
    return {"key": key, "value": {kind: str(value)}}


def _attributes(outcome: str, phase: str | None, number: int | None, call: dict | None) -> list[dict]:
    attributes = [_attribute("langfuse.observation.type", "generation" if call else "span")]
    if call and call["model"] in MODELS:
        attributes.append(_attribute("gen_ai.request.model", call["model"]))
    attributes.append(_attribute("langfuse.observation.metadata.outcome", outcome))
    if phase:
        attributes.append(_attribute("langfuse.observation.metadata.phase", phase))
    if number:
        attributes.append(_attribute("langfuse.observation.metadata.attempt", number))
    if call:
        for flag in ("retry", "continuation", "late"):
            if call[flag]:
                attributes.append(_attribute(f"langfuse.observation.metadata.{flag}", True))
        for kind in ("input", "output"):
            count = call[f"{kind}_tokens"]
            if count is not None and count >= 0:
                attributes.append(_attribute(f"gen_ai.usage.{kind}_tokens", count))
    return attributes


def _nano(stamp: datetime) -> str:
    return str((stamp - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1) * 1000)


def _payload(rows: list[dict]) -> bytes:
    job = rows[0]
    trace = job["trace_id"]
    spans = []
    end = job["finished"] or job["observed"]

    def add(key, name, start, stop, outcome, parent=None, *, phase=None, number=None, call=None):
        span_id = uuid5(trace, key).hex[-16:]
        code = (1 if outcome in {"ok", "sealed", "completed"} else
                0 if outcome in {"pending_verification", "queued", "reading", "waiting", "running", "held"} else 2)
        span = {"traceId": trace.hex, "spanId": span_id, "name": name, "kind": 3 if call else 1,
                "startTimeUnixNano": _nano(start), "endTimeUnixNano": _nano(max(start, stop)),
                "status": {"code": code}, "attributes": _attributes(outcome, phase, number, call)}
        if parent:
            span["parentSpanId"] = parent
        spans.append(span)
        return span_id

    root = add("root", "reading", job["submitted"], end, job["state"])
    parent = root
    for (phase, number), group in groupby(rows, key=lambda row: (row["phase"], row["number"])):
        if not phase:
            continue
        ticket = list(group)
        t = ticket[0]
        key = f"{phase}-{number}"
        add("queue-" + key, "queue", t["queued"], t["started"], "ok", root, phase=phase, number=number)
        outcome = t["outcome"] or ("expired" if job["expired"] else
                                   "stopped" if job["state"] == "stopped" else "running")
        if outcome not in {"sealed", "expired", "completed", "stopped", "running"}:
            outcome = "failed"
        stop = t["ended"] or (job["lease_until"] if job["expired"] else end)
        parent = add(key, "verification" if phase == "verification" else "attempt",
                     t["started"], stop, outcome, root, phase=phase, number=number)
        for call in ticket:
            if call["dispatch"]:
                # An absent settlement time does not measure provider latency, even after reconciliation.
                finish = call["settled"] or (end if call["result"] == "held" else call["dispatched"])
                add(str(call["dispatch"]), call["stage"], call["dispatched"], finish, call["result"], parent, call=call)

    # A queue can exist before a first ticket, after sealing, or while waiting for replacement.
    queued = job["requeued"] or job["sealed"] or job["submitted"]
    last = rows[-1]
    replacement = job["expired"] and job["state"] != "stopped"
    if replacement or not last["started"] or last["started"] < queued:
        phase = "reading" if job["sealed"] else "verification"
        number = last["number"] + 1 if last["phase"] == phase else 1
        add(f"queue-{phase}-{number}", "queue", job["lease_until"] if replacement else queued, end,
            "stopped" if job["state"] == "stopped" else "waiting", root, phase=phase, number=number)
    if job["first_source"]:
        add("source", "first_checked_source", job["submitted"], job["first_source"], "ok", root)
    if job["finished"]:
        if job["state"] == "completed":
            add("publication", "publication", end, end, "ok", root)
        else:
            reason = job["reason"] if job["reason"] in STOPS else "stopped"
            if job["refusal"] in {"paused", "day", "month", "experiment", "busy"}:
                add("refusal", "refusal", end, end, job["refusal"], parent, phase=job["failed_stage"])
            elif reason not in {"cancelled", "revoked"}:
                add("failure", "failure", end, end, job["failure"] or reason, parent, phase=job["failed_stage"])
            add("stop", "stop", end, end, reason, root)
    envelope = {"resourceSpans": [{"resource": {}, "scopeSpans": [{"scope": {}, "spans": spans}]}]}
    return json.dumps(envelope, separators=(",", ":")).encode()


def rehearse(db: Connection, receiver: MemoryReceiver, *, job: UUID | None = None) -> int:
    """Deliver one complete local OTLP snapshot per reading. No open transaction or cursor touches the sink."""
    local(db)
    jobs = [(job,)] if job else db.execute("SELECT id FROM estim.jobs ORDER BY submitted,id").fetchall()
    received = 0
    for run, in jobs:
        rows = _snapshot(db, run)
        if not rows or rows[0]["trace_id"].version != 4:
            continue
        payload = _payload(rows)
        try:
            receiver.accept(payload)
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
                  backup_age: int | None, checked_ago: int | None, intact: bool,
                  demand: int | None = None) -> list[dict]:
    """Synthetic platform and independent backup probe inputs, ages in seconds. No managed checks here."""
    if (type(sql_ok) is not bool or type(intact) is not bool
            or (demand is not None and (type(demand) is not int or demand < 0))):
        raise ValueError("invalid probe")
    missing = checked_ago is None or checked_ago >= 3600 or backup_age is None or checked_ago > backup_age
    return [
        _sample("worker", "system", "workers", workers, "INFO" if workers or demand == 0 else "ERROR"),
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
