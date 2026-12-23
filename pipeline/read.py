"""The way to the model. A request carries pages of the tender as text and names their files by the sha256 of their
bytes; its caller puts each file in (ai_gateway/README.md). Each request leaves a record in
calls/<nnnnnnn>-<step>.json with the request as sent. A step is kept when the request it would send now, to the same
model, equals the one its record holds; otherwise it is asked again and the record it replaces is moved aside to
calls-<time>/. A step's request carries the answers of the steps it takes, so a changed answer makes each step that
takes it ask again.
The model gives an answer in segments: one that ends with the finish reason CONTINUATION carries a token, and the same
request with that token asks for the next. The reader asks until the answer ends and keeps the segments as one answer,
their text joined and their tokens summed, and asks no more once they reach the request's limit. An answer that is not
whole is kept in calls/<nnnnnnn>-<step>.incomplete.json.
"""
import hashlib
import io
import json
import math
import shutil
import threading
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

import pypdfium2 as pdfium

from ai_gateway import serve
from pipeline import Refused, event, load, save
from pipeline.intake import READ
from pipeline.workbook import indexed_lines

MODEL, THINKING = "gemini-3.8-flash", "low"
OUT = 65536         # tokens of one answer, its thinking included, over all its segments
LIST_OUT = 24576    # the same for an answer over one group of pages
ROUTES = {"gemini-decision-2": "decisions"}
LIST_PAGES = 7      # pages of one document in one request of the list, each document cut in near-equal runs


class Stop(Exception):
    """The run cannot go on; the message says why and what was kept. reason names why in one word an app can name:
    setting (no price for the model, or a name the reader cannot use), gateway (the AI gateway refused, or its budget
    is used up), request (its answer could not be read), cut (the answer reached the model's answer limit), incomplete
    (the answer ended for another reason, or our check refused it when asked twice) or record (a stored answer or file
    is missing or not the one it should be). The caller of the reader gives reasons of its own."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.partial: dict | None = None


class SiblingStopped(Stop):
    """A concurrent request halted this one. Its own failure explains the stop."""

    def __init__(self):
        super().__init__("gateway", "the AI gateway has stopped this reading")


def valid_usage(value) -> bool:
    return (isinstance(value, dict) and value.keys() == {"prompt", "cached", "output", "thoughts"}
            and all(type(n) is int and n >= 0 for n in value.values())
            and value["prompt"] >= value["cached"] and value["output"] >= value["thoughts"])


def records(run: Path) -> dict:
    """{file name: sha256 of its bytes} of each record in run's calls/, an incomplete answer left out. report.json keeps
    this for the records its result was built from."""
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((run / "calls").glob("*.json"))
            if not p.name.endswith(".incomplete.json")}


def step_of(name: str) -> str:
    """The step a record's file name, <nnn>-<step>.json, names."""
    return name.split("-", 1)[1].removesuffix(".json")


def aside(run: Path) -> Path:
    """A new folder calls-<time> in run, where records that are replaced or no longer used are moved."""
    return run / f"calls-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S-%f')}"


Page = tuple[str, int]     # (document id, page number)


def spans(pages: list[int]) -> str:
    """Page numbers in rising order as runs, as "2–4, 7"."""
    runs: list[list[int]] = []
    for p in pages:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return ", ".join(f"{a}–{b}" if b > a else str(a) for a, b in runs)


def cut(path: Path, pages: list[int]) -> bytes:
    """A new PDF of these pages of the PDF at path. Two cuts of the same pages differ in their bytes."""
    whole, part = pdfium.PdfDocument(path), pdfium.PdfDocument.new()
    try:
        part.import_pages(whole, [p - 1 for p in pages])
        out = io.BytesIO()
        part.save(out)
        return out.getvalue()
    finally:
        part.close()
        whole.close()


def tender_parts(intake: dict, run: Path, pages: frozenset[Page],
                 save_cut: Callable[[Path, Path, bytes], None]) -> tuple[list[dict], dict[str, Path]]:
    """These pages of the tender as request parts: their text, then a label and a file for each file shown, each file
    by the sha256 of its bytes; and the file each sha256 names. A document's header names its pages when they are not
    all; a file with no page, as one that cannot be read, is named beside any text. A PDF whose every page is shown
    goes whole, from the path intake.json holds. One of which only some are goes as a PDF of those pages, cut once and
    kept in run's cuts/, so a continued run names the same file. A picture goes as the page intake drew of it in run's
    b/pages/. A PDF that is no longer at its path refuses the run before anything is asked."""
    if not pages:
        return [], {}
    docs = [f for f in intake["files"] if "id" in f]
    text = []
    for f in docs:
        shown = [p for p in f["pages"] if (f["id"], p["p"]) in pages]
        if f["pages"] and not shown:
            continue
        if f["kind"] == "unread":
            text.append(f"\n=== {f['id']} | {f['name']} | ej läst (formatet kan inte läsas) ===")
            continue
        if not shown:       # an empty workbook has no page. The words are part of the request, so they stay as they are
            text.append(f"\n=== {f['id']} | {f['name']} | samma innehåll som ?, visas inte igen ===")
            continue
        some = "" if len(shown) == len(f["pages"]) else f", här visas sidorna {spans([p['p'] for p in shown])}"
        text.append(f"\n=== {f['id']} | {f['name']} | {f['kind']} | {len(f['pages'])} sidor{some} ===")
        for p in shown:
            text.append(f"\n--- {f['id']} sida {p['p']}" + (" (ritning)" if p.get("drawing") else "") + " ---")
            text.append(p["text"])
            if p.get("labels"):
                text.append(f"\n[etikettlista {f['id']} sida {p['p']}]")
                for tok, pos in sorted(p["labels"].items()):
                    text.append(f"{tok}: {len(pos)} st @ " + " ".join(f"{x},{y}" for x, y in pos))
    parts, named = [{"text": "FÖRFRÅGNINGSUNDERLAG\n" + "\n".join(text)}], {}
    for f in docs:
        seen = [p["p"] for p in f["pages"] if (f["id"], p["p"]) in pages]
        if f["kind"] not in ("pdf", "image") or not seen:
            continue
        pdf = f["kind"] == "pdf"
        path = Path(f["path"]) if pdf else run / "b" / "pages" / f"{f['id']}-1.webp"
        if pdf and not path.is_file():
            raise Refused("missing", f"refused: {f['name']} is no longer at {path}, where this run's intake.json has "
                          "it: put it back there, or read the tender again in a new run")
        with path.open("rb") as fh:
            sha = hashlib.file_digest(fh, "sha256").hexdigest()
        if pdf and sha != f["sha256"]:
            raise Stop("record", f"{f['id']}: PDF differs from intake, read the tender again in a new run")
        label = f"{f['id']} | {f['name']}"
        if len(seen) < len(f["pages"]):     # a picture is one page, so only a PDF is cut
            key = hashlib.sha256(f"{sha} {seen}".encode()).hexdigest()[:16]
            whole, path = path, run / "cuts" / f"{f['id']}-{key}.pdf"
            if path.is_file():
                raw = path.read_bytes()
            else:
                raw = cut(whole, seen)
                save(path, raw)
                save_cut(whole, path, raw)
            sha, label = hashlib.sha256(raw).hexdigest(), f"{label} | sidorna {spans(seen)} av {len(f['pages'])}"
        parts += [{"text": f"[bifogad {'PDF' if pdf else 'bild'}: {label}]"},
                  {"inline_data": {"mime_type": "application/pdf" if pdf else "image/webp", "sha256": sha}}]
        named[sha] = path
    return parts, named


def candidate(out: dict) -> dict:
    """The first candidate of a generateContent answer, or {} when it has none."""
    return (out.get("candidates") or [{}])[0]


def answer_text(out: dict) -> str:
    parts = (candidate(out).get("content") or {}).get("parts") or []
    return "".join(p.get("text") or "" for p in parts if not p.get("thought"))


def distinct_keys(pairs: list) -> dict:
    """Do not let JSON overwrite a repeated field or decision ID before validation."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON key")
    return data


def tokens(out: dict) -> dict[str, int]:
    """The tokens of one generateContent answer: the prompt, the part of it cached, and the output, which is the answer
    and the thinking together, and the thinking alone."""
    usage = out.get("usageMetadata") or {}
    prompt, thoughts = int(usage.get("promptTokenCount") or 0), int(usage.get("thoughtsTokenCount") or 0)
    return {"prompt": prompt, "cached": int(usage.get("cachedContentTokenCount") or 0),
            "output": max(int(usage.get("candidatesTokenCount") or 0) + thoughts,
                          int(usage.get("totalTokenCount") or 0) - prompt),
            "thoughts": thoughts}


class Holds:
    """The room left within the caller's limit, so requests side by side never hold more than it together.

    Start from the caller's balance, reserve each request's worst case, then return the unused portion of its receipt.
    The caller still checks every dispatch against its own limits."""

    def __init__(self, state: dict):
        self.prices = load(serve.HERE / "model_prices.json")["prices"]
        self.room = round((state["limit_usd"] - state["spent_usd"] - state["held_usd"]) * serve.UNITS)
        self.active = 0
        self.changed = threading.Condition()

    def dispatch(self, model: str, body: dict, stopped: threading.Event, send: Callable[[], dict]) -> dict:
        price = serve.price(self.prices, model, datetime.now(serve.ZONE).date().isoformat())
        if not price:
            raise Stop("setting", f"no current price for {model}")
        prompt = serve.INPUT_LIMIT.get(model, serve.CONTEXT)
        limit = body.get("generationConfig", {}).get("maxOutputTokens", 0)
        hold = round(serve.reservation(price, prompt, limit) * serve.UNITS)
        with self.changed:
            # With no local request left to release room, only the caller can say whether this one fits.
            self.changed.wait_for(lambda: self.active == 0 or self.room >= hold or stopped.is_set())
            if stopped.is_set():
                raise SiblingStopped
            self.room -= hold
            self.active += 1
        usage = None
        try:
            response = send()
            usage = response.get("usage") if model in ROUTES else tokens(response)
            return response
        finally:
            paid = 0
            if usage is not None and valid_usage(usage):
                _, cost = serve.cost(price, {"promptTokenCount": usage["prompt"],
                                             "cachedContentTokenCount": usage["cached"],
                                             "candidatesTokenCount": usage["output"]})
                paid = round(cost * serve.UNITS)
            with self.changed:
                self.room += hold - paid
                self.active -= 1
                self.changed.notify_all()


class Direct(NamedTuple):
    """The reader's connection to the model, given by its caller. No HTTP, environment or file service.
    prepare takes a request (step, retry, segment, route, model, body and the files its sha256s name) and gives the
    answer, or a function that pays for one: the reader calls it once balance says there is room within limit_usd."""
    balance: Callable[[], bytes]
    prepare: Callable[[str, int, int, str, str, dict, dict[str, Path]], bytes | Callable[[], bytes]]
    save_cut: Callable[[Path, Path, bytes], None]    # each PDF cut to the pages a request shows
    checkpoint: Callable[[], None]    # after intake and after each group of pages
    limit_usd: float = 10
    extra: Mapping[str, int] = MappingProxyType({})    # how many answers beyond two each step may ask for


class Gateway:
    """The live requests of one reading. Each goes to the caller's own way to the model, once its worst case has room
    within the caller's limit, and leaves a start and an end in attempts.jsonl."""

    def __init__(self, run: Path, files: dict[str, Path], direct: Direct):
        self.run, self.files, self.direct = run, files, direct
        self.lock = threading.Lock()
        self.holds: Holds | None = None
        self.stopped = threading.Event()
        self.identity = {"run": f"{run.parent.name}/{run.name}", "run_id": run.name, "invocation": uuid.uuid4().hex}
        self.trace = threading.local()
        self.ledger_lock = threading.Lock()

    def begin(self, retry: int, inputs_sha256: str) -> dict:
        """One worker keeps one answer's ordered dispatch IDs through all its continuations."""
        self.trace.ids = []
        self.trace.answer_digest = hashlib.sha256()
        self.trace.inputs_sha256 = inputs_sha256
        self.trace.retry, self.trace.segment = retry, 0
        return {**self.identity, "retry": retry, "attempt_ids": self.trace.ids}

    def ledger(self, action: str, **fields) -> None:
        """One append per attempt boundary. A start without an end is an outstanding or interrupted request."""
        attempt = {} if action == "experiment" else self.trace.attempt
        with self.ledger_lock, (self.run / "attempts.jsonl").open("ab", buffering=0) as f:
            # The timestamps in the ledger are the endpoints of this duration, including lock contention.
            at = datetime.now(UTC)
            if action == "start":
                self.trace.started = at
            elif action == "end":
                fields["seconds"] = round((at - self.trace.started).total_seconds(), 4)
            entry = {"at": at.isoformat(), "event": action, **self.identity, **attempt, **fields}
            f.write(json.dumps(entry).encode() + b"\n")

    def budget(self, phase: str) -> None:
        """Check the caller's balance before the first paid request and after the last."""
        limit = self.direct.limit_usd
        try:
            state = json.loads(self.direct.balance(), object_pairs_hook=distinct_keys)
            if not isinstance(state, dict) or state.get("limit_usd") != limit or any(
                    not isinstance(n, int | float) or isinstance(n, bool) or not math.isfinite(n) or n < 0
                    for n in (state.get("limit_usd"), state.get("spent_usd"), state.get("held_usd"))):
                raise ValueError
            if round(state["spent_usd"] + state["held_usd"], 10) > limit:
                raise ValueError
        except (OSError, ValueError, OverflowError):
            self.ledger("experiment", phase=phase, unavailable=True)
            raise Stop("gateway", f"could not verify the {serve.MANAGED} budget") from None
        self.ledger("experiment", phase=phase, experiment=serve.MANAGED, spent_usd=state["spent_usd"],
                    held_usd=state["held_usd"], limit_usd=state["limit_usd"])
        if phase == "before":
            if state["spent_usd"] >= state["limit_usd"]:
                raise Stop("gateway", "the reading experiment budget is exhausted")
            self.holds = Holds(state)

    def waits(self, step: str, reason: str, why: str) -> None:
        """Tell the run's events that step is asked again, why, and its reason."""
        event(self.run, step, "wait", why=why, reason=reason, attempt_id=self.trace.attempt["id"])

    def post(self, body: dict, step: str, model: str) -> dict:
        """One generation or decision request. It is never repeated here: an error can hide an answer already paid."""
        self.trace.segment += 1
        kind = ROUTES.get(model, "generate")
        prepared = self.direct.prepare(step, self.trace.retry, self.trace.segment, kind, model, body, self.files)
        if isinstance(prepared, bytes):
            return self.exchange(step, kind, model, lambda: prepared)
        # Replay has already been paid for. Only new requests need a budget and a local hold.
        with self.lock:
            if not self.holds:
                self.budget("before")
            assert self.holds
        return self.holds.dispatch(model, body, self.stopped, lambda: self.exchange(step, kind, model, prepared))

    def exchange(self, step: str, kind: str, model: str, send: Callable[[], bytes]) -> dict:
        if self.stopped.is_set():
            raise SiblingStopped
        key = uuid.uuid4().hex
        self.trace.ids.append(key)
        self.trace.attempt = {"id": key, "step": step, "kind": kind, "model": model, "retry": self.trace.retry,
                              "segment": self.trace.segment, "inputs_sha256": self.trace.inputs_sha256}
        self.ledger("start")
        outcome: dict = {"status": 0}
        try:
            body = send()
            outcome = {"status": 200}
            out = json.loads(body, object_pairs_hook=distinct_keys)
            if not isinstance(out, dict):
                raise ValueError
            if kind == "generate" and isinstance(out.get("usageMetadata"), dict):
                outcome["usage"] = tokens(out)
            elif isinstance(out.get("usage"), dict):
                outcome["usage"] = out["usage"]
            # Bind the raw response to this attempt before validation can discard or expand it.
            text = answer_text(out) if kind == "generate" else json.dumps(out)
            self.trace.answer_digest.update(text.encode())
            outcome["answer_sha256"] = self.trace.answer_digest.hexdigest()
            return out
        except (ValueError, TypeError, OverflowError):
            raise Stop("request", "invalid AI gateway response") from None
        finally:
            self.ledger("end", **outcome)


class Reader:
    """A run's intake, the answers its records hold and its way to the model. Without direct it asks nothing and gives
    every step the answer its record holds, also when its request differs."""

    def __init__(self, run: Path, intake: dict, direct: Direct | None = None):
        self.run, self.intake, self.direct = run, intake, direct
        self.stored = direct is None
        self.files: dict[str, Path] = {}       # the file each sha256 in a request names
        self.pages = [(f["id"], p["p"]) for f in intake["files"] for p in f.get("pages") or []]
        self.found = {step_of(name): run / "calls" / name for name in records(run)}
        self.used: set[Path] = set()           # the records this reading keeps or writes
        self.moved: Path | None = None
        self.gateway: Gateway | None = None
        self.live = 0
        self.lock = threading.Lock()

    def chosen(self, pages: frozenset[Page]) -> list[dict]:
        """The parts of the tender that carry these pages. The files they name join the ones a request may hand over."""
        assert self.direct
        with self.lock:     # one cut of the same pages at a time, so every request names the one that is kept
            parts, named = tender_parts(self.intake, self.run, pages, self.direct.save_cut)
            self.files.update(named)
        return parts

    def answer(self, gateway: Gateway, step: str, request: dict, model: str) -> tuple[dict, dict | list | None]:
        """Ask model once, in segments until the answer ends or reaches the request's answer limit: the record of the
        answer, and the answer, or None when it ends with another finish reason than STOP or is not JSON. A Stop
        between two segments carries the record of those before it."""
        print(f"{step}: asking {model}", flush=True)
        t0 = datetime.now(UTC)
        with self.lock:
            self.live += 1
        most = request["generationConfig"]["maxOutputTokens"]
        outs = [gateway.post(request, step, model)]
        continued = set()
        interrupted = None
        while ((last := candidate(outs[-1])).get("finishReason") == "CONTINUATION" and last.get("continuationToken")
               and sum(tokens(out)["output"] for out in outs) < most):
            token = last["continuationToken"]
            if not isinstance(token, str) or token in continued or tokens(outs[-1])["output"] <= 0:
                break
            continued.add(token)
            try:
                outs.append(gateway.post(request | {"continuationToken": token}, step, model))
            except Stop as error:
                interrupted = error
                break
        text = "".join(answer_text(out) for out in outs)
        counts = [tokens(out) for out in outs]
        usage = {k: sum(c[k] for c in counts) for k in counts[0]}
        finish = last.get("finishReason") or f"none ({outs[-1].get('promptFeedback')})"
        if usage["output"] > most and not interrupted:
            finish = "MAX_TOKENS"
        record = {"step": step, "model": model, "version": outs[-1].get("modelVersion"), "thinking": THINKING,
                  "started": t0.isoformat(timespec="microseconds"),
                  "seconds": round((datetime.now(UTC) - t0).total_seconds(), 4),
                  "finish": finish, "segments": len(outs), "usage": usage, "answer": text, "request": request}
        if interrupted:
            interrupted.partial = record
            raise interrupted
        try:
            answer = json.loads(text, object_pairs_hook=distinct_keys) if finish == "STOP" else None
        except ValueError:
            joined = f" joined from {len(outs)} segments" if len(outs) > 1 else ""
            answer, record["finish"] = None, f"STOP, but the answer{joined} is not JSON"
        print(f"  {step}: {record['seconds']} s, {record['finish']}, prompt {usage['prompt']} (cached "
              f"{usage['cached']}), output {usage['output']}", flush=True)
        return record, answer

    def put_aside(self, record: Path) -> None:
        """Move a record to this invocation's calls-<time>/."""
        with self.lock:
            self.moved = self.moved or aside(self.run)
            self.moved.mkdir(parents=True, exist_ok=True)
            shutil.move(record, self.moved / record.name)

    def put_aside_unused(self) -> None:
        """Move aside each record in calls/ that this reading neither kept nor wrote, so its result is built from
        every record there."""
        for name in records(self.run):
            if self.run / "calls" / name not in self.used:
                self.put_aside(self.run / "calls" / name)


def named(pages) -> str:
    """Pages, each document's in a run from its first to its last, as the text that names them: "D1 sida 1–3, D2 sida
    1"."""
    out = []
    for d, run in groupby(pages, key=lambda dp: dp[0]):
        ps = [p for _, p in run]
        out.append(f"{d} sida {ps[0]}" + (f"–{ps[-1]}" if len(ps) > 1 else ""))
    return ", ".join(out)


Batch = tuple[Page, ...]    # the pages of one document that one request of the list reads, in intake's order


def batches(intake: dict) -> list[Batch]:
    """Every page of the tender once, in intake's order, each document cut in near-equal runs of at most LIST_PAGES
    pages, as many as it takes. A file with no page is in no batch."""
    out: list[Batch] = []
    for f in intake["files"]:
        pages = [(f["id"], p["p"]) for p in f.get("pages") or []] if "id" in f else []
        if not pages:
            continue
        size = -(-len(pages) // -(-len(pages) // LIST_PAGES))
        out += [tuple(pages[i:i + size]) for i in range(0, len(pages), size)]
    return out


def tender_lines(run: Path, intake: dict) -> dict:
    """The printed lines of every page of each document intake read, b/lines/<doc>.json in run, by document id."""
    return {f["id"]: indexed_lines(f, load(run / "b" / "lines" / f"{f['id']}.json"))
            for f in intake["files"] if f["kind"] in READ}


def pages_of(items) -> frozenset[Page]:
    """The pages items name, each item {"d": a document id, "p": a page number or a list of them}, as a ref names its
    page and the frame its sections' pages."""
    out = set()
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and isinstance(it.get("d"), str):
            ps = p if isinstance(p := it.get("p"), list) else [p]
            out |= {(it["d"], n) for n in ps if isinstance(n, int)}
    return frozenset(out)


def quoted(items: list) -> frozenset[Page]:
    """The pages the refs of items quote."""
    return pages_of([r for it in items if isinstance(it, dict) for r in it.get("refs") or []])
