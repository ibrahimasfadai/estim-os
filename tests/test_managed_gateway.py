"""What the AI gateway does with money, through the one way in that readings use: Gateway.ask for one paid step, as
api/private.py calls it. The stand-in ai_gateway/fake.py answers for Google, so no request leaves this machine.
tests/test_managed_service.py goes the whole way, from an upload to its estimate."""
import json
import threading
import time
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from functools import reduce

import pytest

from ai_gateway import fake, serve

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)
YEAR_END = datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC)    # a second before midnight in Stockholm
FLASH, HYDROGEN, NEON, CARBON = "gemini-3.8-flash", "gemini-4-hydrogen", "gemini-4-neon", "gemini-4-carbon"
DECIDE, EMBED = "gemini-decision-2", "gemini-embedding-2"
DAY, MONTH, TOTAL = "days/2026-12-18", "months/2026-12", serve.TOTAL
LIMIT = {"day": 45, "month": 450, "experiment": 100}    # by the word a refusal gives
ENV = {"GOOGLE_CLOUD_PROJECT": "p", "FILES_BUCKET": "p-staging", "FIRESTORE_DATABASE": "ai-gateway-dev",
       "DAY_LIMIT_USD": "45", "MONTH_LIMIT_USD": "450", "MANAGED_LIMIT_USD": "100"}
SCHEMA = {"type": "OBJECT", "properties": {"rows": {"type": "ARRAY", "items": {
    "type": "OBJECT", "properties": {"text": {"type": "STRING"}, "page": {"type": "INTEGER", "minimum": 1}},
    "required": ["text", "page"]}}}, "required": ["rows"]}
CONFIG = {"maxOutputTokens": 65536, "responseMimeType": "application/json", "responseSchema": SCHEMA,
          "thinkingConfig": {"thinkingLevel": "LOW"}}
TEXT = {"text": "PRIVATE: Installera två uttag."}
TURN = [{"role": "user", "parts": [TEXT]}]
BODY = {"contents": TURN, "generationConfig": CONFIG}
ASK = {DECIDE: TEXT | {"questions": {"a": "Is it an order?", "b": "Does it name a row?"}}, EMBED: TEXT}
WORST = 1.1354112    # dollars BODY can cost on Flash on 18 Dec: 1,048,576 tokens in and 65,536 out


class Stopped(Exception):
    """The gateway's process ends while Google has the request."""


class Clock:
    def __init__(self, at=NOW):
        self.at = at

    def __call__(self):
        return self.at


class Step:
    """The attempt's side of one paid step, as private.Dispatch is, without PostgreSQL."""
    def __init__(self, *files):
        self.files = files
        self.reserved, self.bills = [], []

    def reserve(self, model, hold):
        self.reserved.append((model, hold))

    def receive(self, receipt, status, usd, answer, prompt, output):
        self.bills.append((status, usd, answer, prompt, output))


@pytest.fixture
def cloud(monkeypatch):
    c = fake.Cloud()
    monkeypatch.setattr(urllib.request, "urlopen", c.urlopen)
    return c


def gateway(clock=None, **limits):
    return serve.Gateway(ENV | limits, clock or Clock())


def ask(g, model=FLASH, body=None, step=None):
    """What the reading is told: a status, "wait", or the word of the limit that refused."""
    raw = body if isinstance(body, bytes) else json.dumps(ASK.get(model, BODY) if body is None else body).encode()
    step = step or Step()
    route = {DECIDE: "decisions", EMBED: "embed"}.get(model, "generate")
    status, headers, said = g.ask(route, model, raw, {"x-run": "r1", "x-step": "s1"}, scope=step)
    told = headers.get("X-Estim-Admission") or ("wait" if "Retry-After" in headers else status)
    if told != status:
        assert status == 429 and not step.reserved and not step.bills
        assert told != "wait" or (headers["Retry-After"], said) == (str(serve.WAIT), serve.BUSY.encode())
    return told


def most(n, **extra):
    return BODY | {"generationConfig": CONFIG | {"maxOutputTokens": n}} | extra


def units(usd):
    return round(usd * serve.UNITS)


def counts(g):
    """Spent and held, in units, of the day, the month and the total."""
    total = g.store.read(TOTAL)
    return [(units(d.get("spent_usd", 0)), units(d.get("held_usd", 0))) for d in map(g.store.read, (DAY, MONTH))] + [
        (total.get("spent", 0), total.get("held", 0))]


def put(g, doc, fields):
    """Set these fields by hand, as an operator does in Firestore."""
    g.store.commit([g.store.replace(doc, fields, g.store.snapshot(doc)[1])])


def seed(g, day=0, month=0, experiment=0):
    """Counts as earlier requests left them, in units spent."""
    for doc, paid in ((DAY, day), (MONTH, month)):
        put(g, doc, {"spent_usd": paid / serve.UNITS, "held_usd": 0.0, "spent_floor_units": paid, "booked_units": paid})
    put(g, TOTAL, {"spent": experiment, "held": 0})
    put(g, serve.CONTROL, {"managed_started": True, "managed_spent": experiment, "managed_held": 0})


def stored(cloud, collection):
    return [{k: serve.decode(v) for k, v in fields.items()} for doc, fields in cloud.docs.items()
            if f"/documents/{collection}/" in doc]


def bill(prompt=1000, answer=100, cached=0, thinking=0, **more):
    return {"promptTokenCount": prompt, "cachedContentTokenCount": cached, "candidatesTokenCount": answer,
            "thoughtsTokenCount": thinking, "totalTokenCount": prompt + answer + thinking} | more


def answers(usage):
    return lambda body: (200, fake.answer(body)[1] | {"usageMetadata": usage})


def everywhere(cloud, reply):
    cloud.model = cloud.decide = cloud.embed = reply


# The money rules


@pytest.mark.parametrize(("model", "body", "worst"), [
    (FLASH, most(1), 0.865079325), (FLASH, BODY, WORST), (HYDROGEN, most(32768), 1.9464192),
    (HYDROGEN, most(131072), 2.162688), (HYDROGEN, most(131072, continuationToken="t"), 2.162688),
    (NEON, most(131072), 4.325376), (CARBON, most(131072), 5.1904512), (DECIDE, None, 0.02883584),
    (EMBED, None, 0.0016384)])
def test_a_request_is_held_at_the_most_it_can_cost_before_it_is_sent(cloud, model, body, worst):
    """In the day, the month, the total and the attempt's own ledger, all before Google has it."""
    g, step, sent = gateway(), Step(), []

    def look(req):
        sent.append((counts(g), step.reserved.copy(), [h["usd"] for h in stored(cloud, "holds")]))
        return 503, {}

    everywhere(cloud, look)
    assert ask(g, model, body, step) == 503
    assert sent == [([(0, units(worst))] * 3, [(model, pytest.approx(worst))], [pytest.approx(worst)])]


def test_the_real_cost_is_counted_once_and_each_kind_of_token_at_its_own_price(cloud, capsys):
    cloud.model = answers(bill(1000, 100, cached=600, thinking=300))
    usd = (400 * 0.825 + 600 * 0.0825 + 400 * 4.125) / 1e6
    g, step = gateway(), Step()
    assert ask(g, step=step) == 200
    assert step.bills == [(200, pytest.approx(usd), json.dumps(cloud.model(BODY)[1]).encode(), 1000, 400)]
    assert counts(g) == [(units(usd), 0)] * 3 and not stored(cloud, "holds")
    [line] = stored(cloud, "lines")
    assert line == {"at": NOW.isoformat(), "model": FLASH, "location": "eu", "price_date": "2026-12-18", "run": "r1",
                    "step": "s1", "input": 400, "cached": 600, "answer": 100, "thinking": 300, "status": 200,
                    "usd": pytest.approx(usd), "experiment": serve.MANAGED}
    again = gateway()    # started anew, it counts on
    assert ask(again) == 200 and counts(again) == [(2 * units(usd), 0)] * 3
    out = capsys.readouterr()
    assert "PRIVATE" not in str(cloud.docs) + out.out + out.err


def test_a_hold_that_is_never_settled_lapses_once_at_its_worst_cost(cloud):
    """Google may have billed it. Until no request can hold it any more, others wait for it."""
    clock = Clock()
    g = gateway(clock, DAY_LIMIT_USD=str(1.9 * WORST))

    def dies(body):
        raise Stopped

    cloud.model = dies
    with pytest.raises(Stopped):
        ask(g)
    cloud.model = fake.answer
    clock.at = NOW + timedelta(minutes=30, seconds=-1)    # Cloud Run lets a request run for 30 minutes
    assert ask(g) == "wait" and counts(g) == [(0, units(WORST))] * 3
    clock.at = NOW + timedelta(minutes=30)
    for _ in range(2):
        assert ask(g) == "day" and len(cloud.asked) == 1
        assert json.loads(g.experiment()[2]) == {"spent_usd": WORST, "held_usd": 0, "limit_usd": 100}
    assert counts(g) == [(units(WORST), 0)] * 3 and not stored(cloud, "holds")
    [dead] = [line for line in stored(cloud, "lines") if line.get("lapsed")]
    assert dead["usd"] == pytest.approx(WORST) and dead["status"] == 0 and dead["at"] == NOW.isoformat()


def test_two_that_find_the_same_old_hold_count_it_once(cloud, monkeypatch):
    clock = Clock()
    g = gateway(clock)

    def dies(body):
        clock.at += timedelta(minutes=20)
        raise Stopped

    cloud.model = dies
    for _ in range(2):    # the second is still under way when the first is 30 minutes old
        with pytest.raises(Stopped):
            ask(g)
    find = g.store.holds
    monkeypatch.setattr(g.store, "holds", lambda until: (find(until), gateway(clock).experiment())[0])
    assert g.experiment()[0] == 200 and counts(g) == [(units(WORST), units(WORST))] * 3


def test_an_old_hold_that_is_not_the_gateways_own_stops_every_request(cloud):
    g = gateway()
    put(g, "holds/x", {"at": "2026-12-01T00:00:00+00:00", "usd": 1.0, "day": DAY, "month": MONTH,
                       "experiment": "another"})
    with pytest.raises(serve.StoreError):
        ask(g)
    assert not cloud.asked and len(stored(cloud, "holds")) == 1


def test_an_attempt_that_lost_its_lease_gets_its_hold_back_and_sends_nothing(cloud):
    class Lost(Step):
        def reserve(self, model, hold):
            raise PermissionError

    g = gateway()
    with pytest.raises(PermissionError):
        ask(g, step=Lost())
    assert counts(g) == [(0, 0)] * 3 and not stored(cloud, "holds") and not cloud.asked


def test_an_answer_that_comes_after_its_hold_lapsed_is_not_counted_again(cloud, capsys):
    clock, step = Clock(), Step()
    g = gateway(clock)

    def late(body):
        clock.at = NOW + timedelta(seconds=serve.LAPSE)
        assert g.experiment()[0] == 200
        return fake.answer(body)

    cloud.model = late
    assert ask(g, step=step) == 200 and step.bills[0][0] == 200
    assert counts(g) == [(units(WORST), 0)] * 3 and [line["lapsed"] for line in stored(cloud, "lines")] == [True]
    assert "its hold had lapsed" in capsys.readouterr().err


@pytest.mark.parametrize("limit", ["DAY_LIMIT_USD", "MONTH_LIMIT_USD", "MANAGED_LIMIT_USD"])
def test_requests_at_once_never_pass_a_limit_together(cloud, monkeypatch, limit):
    """Four requests read the same counts before any of them writes, with room for one. One is sent and three are told
    to wait, and each of them fits once the first has its real cost."""
    g, handle = gateway(**{limit: str(1.5 * WORST)}), cloud.handle
    together, read, answered, held = threading.Barrier(4), set(), threading.Event(), []

    def reading(method, url, body):
        out = handle(method, url, body)
        if url.endswith(TOTAL) and threading.get_ident() not in read:
            read.add(threading.get_ident())
            together.wait(5)
        return out

    def slow(body):
        held.append(counts(g))
        answered.wait(5)
        return fake.answer(body)

    cloud.model = slow
    monkeypatch.setattr(cloud, "handle", reading)
    with ThreadPoolExecutor(4) as pool:
        calls = [pool.submit(ask, g) for _ in range(4)]
        told, running = [], set(calls)
        while len(running) > 1:
            done, running = wait(running, timeout=4, return_when=FIRST_COMPLETED)
            if not done:
                break
            told += [call.result() for call in done]
        answered.set()
        told += [call.result() for call in running]
    assert told == ["wait"] * 3 + [200] and held == [[(0, units(WORST))] * 3]
    monkeypatch.setattr(cloud, "handle", handle)
    assert [ask(g) for _ in range(3)] == [200] * 3
    assert counts(g) == [(sum(units(line["usd"]) for line in stored(cloud, "lines")), 0)] * 3


@pytest.mark.parametrize("over", [0, 1])
@pytest.mark.parametrize("why", LIMIT)
def test_a_limit_reached_stops_the_next_request(cloud, why, over):
    """A request that takes a limit exactly to its end is sent. One unit more, a ten-billionth of a dollar, is
    refused."""
    clock = Clock()
    g = gateway(clock)
    seed(g, **{why: LIMIT[why] * serve.UNITS - units(WORST) + over})
    cloud.model = lambda body: (200, {})    # no bill, so the whole hold is spent
    assert [ask(g), ask(g)] == [why if over else 502, why]
    assert len(cloud.asked) == 1 - over and not stored(cloud, "holds")
    refusal = stored(cloud, "lines")[-1]
    assert (refusal["refused"], refusal["status"], refusal["usd"]) == (why, 429, 0)
    cloud.model = fake.answer
    clock.at = NOW + timedelta(days=1)
    assert ask(g) == (200 if why == "day" else why)
    clock.at = NOW + timedelta(days=31)
    assert ask(g) == (why if why == "experiment" else 200)


# What else keeps the counts right


def test_requests_at_once_that_all_fit_are_all_answered(cloud, monkeypatch):
    """Firestore takes its time, so one request's hold often fails on another's write. It reads again and holds."""
    g, handle = gateway(), cloud.handle
    monkeypatch.setattr(cloud, "handle", lambda *request: time.sleep(0.002) or handle(*request))
    with ThreadPoolExecutor(12) as pool:
        assert list(pool.map(lambda _: ask(g), range(12))) == [200] * 12
    assert counts(g) == [(sum(units(line["usd"]) for line in stored(cloud, "lines")), 0)] * 3


@pytest.mark.parametrize("fits", [True, False])
@pytest.mark.parametrize("conflict", [True, False])
def test_a_hold_that_crosses_midnight_is_given_back_and_taken_at_the_new_days_price(cloud, monkeypatch, conflict, fits):
    """Flash costs twice as much from 1 January, so what fitted in December may not."""
    clock = Clock(YEAR_END)
    g, handle = gateway(clock), cloud.handle
    seed(g, experiment=LIMIT["experiment"] * serve.UNITS - units(WORST) * (2 if fits else 1))

    def midnight(method, url, body):
        if clock.at == YEAR_END and url.endswith(":commit") and b"/holds/" in body:
            clock.at += timedelta(seconds=2)
            if conflict:
                return 409, {"error": {"status": "ABORTED"}}
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", midnight)
    held = []
    cloud.model = lambda body: held.append(g.store.read("days/2027-01-01")["held_usd"]) or fake.answer(body)
    assert ask(g) == (200 if fits else "experiment")
    assert held == ([pytest.approx(2 * WORST)] if fits else []) and not stored(cloud, "holds")
    [line] = stored(cloud, "lines")
    assert line["price_date"] == "2027-01-01" and line["at"] == clock.at.isoformat()
    assert [g.store.read(doc).get("held_usd", 0) for doc in g.periods(YEAR_END)] == [0, 0]


def test_a_pause_stops_requests_also_when_it_comes_while_one_takes_its_hold_or_settles(cloud, monkeypatch):
    g = gateway()
    commit, late = g.store.commit, []

    def pausing(writes):
        if late and any(late[0] in str(w) for w in writes):
            late.clear()
            put(gateway(), serve.CONTROL, {"paused": True})
        return commit(writes)

    monkeypatch.setattr(g.store, "commit", pausing)
    put(g, serve.CONTROL, {"paused": True})
    assert ask(g) == "paused"
    put(g, serve.CONTROL, {"paused": False})
    late.append("'update': {'name': '" + g.store.root + "/holds/")
    assert ask(g) == "paused" and not cloud.asked and counts(g) == [(0, 0)] * 3
    put(g, serve.CONTROL, {"paused": False})
    late.append("'delete'")
    assert ask(g) == 200 and ask(g) == "paused" and len(cloud.asked) == 1
    [paid] = [line["usd"] for line in stored(cloud, "lines") if line["status"] == 200]
    assert counts(g) == [(units(paid), 0)] * 3


@pytest.mark.parametrize(("model", "body", "code", "free"), [
    *((FLASH, BODY, code, True) for code in (400, 401, 403, 404, 408, 429, 500, 503, 504)),
    (HYDROGEN, most(4096), 504, True), (HYDROGEN, BODY, 503, True), (DECIDE, None, 504, True), (EMBED, None, 404, True),
    *((HYDROGEN, BODY, code, False) for code in (408, 499, 504)),
    (HYDROGEN, most(4096, continuationToken="t"), 504, False),
    *((FLASH, BODY, code, False) for code in (201, 204, 206, 302)), (FLASH, BODY, None, False),
    (DECIDE, None, None, False), (EMBED, None, None, False)])
def test_only_a_failure_google_does_not_bill_gives_the_hold_back(cloud, model, body, code, free):
    """Google can bill a long Gemini 4 answer that timed out. An answer of another kind, or none at all, says nothing
    about the bill."""
    def fails(req):
        if code is None:
            raise ConnectionResetError
        return code, {"error": {"message": "PRIVATE"}}

    everywhere(cloud, fails)
    g, step = gateway(), Step()
    told = ask(g, model, body, step)
    assert told == (code if code and code >= 400 else 502)
    assert step.bills == [(told, 0 if free else None, None, None, None)]
    assert counts(g) == [(0 if free else units(step.reserved[0][1]), 0)] * 3
    assert "PRIVATE" not in str(cloud.docs)


def test_the_code_google_refused_with_is_in_the_servers_log_beside_the_reading_and_nothing_else(cloud, capsys):
    """An operator finds a stopped reading by its id. Google's own words can hold the tender's."""
    everywhere(cloud, lambda req: (429, {"error": {"message": "PRIVATE"}}))
    assert ask(gateway()) == 429
    out = capsys.readouterr()
    assert out.out + out.err == f"Vertex AI answered 429: reading r1, model {FLASH}\n"


def modal(field, *parts):
    return bill(950_000, 1, cached=940_000) | {field: [{"modality": kind, "tokenCount": n} for kind, n in parts]}


@pytest.mark.parametrize(("model", "reply"), [
    *((FLASH, reply) for reply in (
        b'{"bad"', [], {}, {"usageMetadata": "no"}, {"usageMetadata": bill(0, 1)}, {"usageMetadata": bill(-1, 2)},
        {"usageMetadata": bill(True, 1)}, {"usageMetadata": bill(1_048_577)}, {"usageMetadata": bill(4, cached=5)},
        {"usageMetadata": bill(4, cached=-1)}, {"usageMetadata": bill(1, 65_537)},
        {"usageMetadata": bill(totalTokenCount=1700)}, {"usageMetadata": bill(toolUsePromptTokenCount=1)},
        {"usageMetadata": bill(1000, 0)}, {"usageMetadata": bill(1000, 0, thinking=10)},    # a text no token paid for
        {"usageMetadata": modal("promptTokensDetails", ("TEXT", 949_999))},
        {"usageMetadata": modal("promptTokensDetails", ("TEXT", 950_001), ("IMAGE", -1))},
        {"usageMetadata": modal("candidatesTokensDetails", ("TEXT", 2))},
        {"usageMetadata": modal("cacheTokensDetails", ("TEXT", 1))},
        {"usageMetadata": modal("toolUsePromptTokensDetails", ("TEXT", 1))},
        {"usageMetadata": modal("promptTokensDetails", ("TEXT", 100), ("IMAGE", 949_900))
         | {"cacheTokensDetails": [{"modality": "TEXT", "tokenCount": 940_000}]}},
        b'{"usageMetadata": {"promptTokenCount": 9, "promptTokenCount": 1}}')),
    (NEON, {"usageMetadata": bill(100, 65_537)}), (NEON, {"usageMetadata": bill(983_041, 65_536)}),
    (CARBON, {"usageMetadata": bill(100, 32_769)}),
    *((DECIDE, {"usage": {"total_input_tokens": n, "total_output_tokens": out, "total_tokens": total} | more})
      for n, out, total, more in ((4, 0, 1, {}), (4, 1, 5, {}), (262_145, 0, 262_145, {}),
                                  (4, 0, 4, {"input_tokens_by_modality": [{"modality": "text", "tokens": 5}]}))),
    (EMBED, {"usageMetadata": {"promptTokenCount": 8193, "totalTokenCount": 8193}})])
def test_a_bill_that_cannot_be_right_spends_the_whole_hold_and_is_never_reported_as_a_cost(cloud, model, reply):
    def answer(body):
        whole = {DECIDE: fake.decide, EMBED: fake.embed}.get(model, fake.answer)(body)[1]
        return 200, whole | reply if isinstance(reply, dict) and reply else reply

    everywhere(cloud, answer)
    g, step = gateway(), Step()
    assert ask(g, model, None if model in ASK else most(131_072 if model in (NEON, CARBON) else 65_536), step) == 502
    assert step.bills == [(502, None, None, None, None)]
    assert counts(g) == [(units(step.reserved[0][1]), 0)] * 3 and stored(cloud, "lines")[0]["unknown"]


def test_a_bill_that_counts_a_kind_in_several_parts_is_right(cloud):
    cloud.model = answers(modal("promptTokensDetails", ("TEXT", 100), ("IMAGE", 500_000), ("IMAGE", 449_900)) | {
        "cacheTokensDetails": [{"modality": "IMAGE", "tokenCount": 500_000}, {"modality": "IMAGE",
                                                                               "tokenCount": 440_000}]})
    g = gateway()
    assert ask(g) == 200 and counts(g)[0] == (units((10_000 * 0.825 + 940_000 * 0.0825 + 4.125) / 1e6), 0)


def said(text="{}", finish="STOP", **more):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish} | more]}


def decided(**given):
    return {"answers": {"a": {"type": "noul", "noul": 0.1}} | {k: {"type": "noul", "noul": n}
                                                              for k, n in given.items()}}


@pytest.mark.parametrize(("model", "reply", "told"), [
    *((FLASH, reply, 502) for reply in (
        said('{"PRIVATE":'), said("[]"), said(" "), said(finish="OTHER"), said(finish="CONTINUATION"),
        {"candidates": []}, {"candidates": said()["candidates"] * 2}, said(content={"parts": [{"text": 1}]}),
        *(said('{"rows":[{"page":' + n + "}]}") for n in ("NaN", "Infinity", "-Infinity", "1e500")))),
    *((FLASH, said("PRIVATE", finish), 422) for finish in ("SAFETY", "MODEL_ARMOR", "PROHIBITED_CONTENT")),
    (FLASH, {"promptFeedback": {"blockReason": "SAFETY", "blockReasonMessage": "PRIVATE"}}, 422),
    (FLASH, said('{"PRIVATE":', "MAX_TOKENS"), 200),
    (FLASH, said("", "CONTINUATION", continuationToken="PRIVATE"), 200),
    *((DECIDE, reply, 502) for reply in (
        decided(), decided(b=1, c=1), decided(b=None), decided(b=True), decided(b=1.1), decided(b=-0.1),
        decided(b=float("nan")), {"answers": decided()["answers"] | {"b": {"type": "score", "noul": 0.1}}})),
    (DECIDE, decided(b=1) | {"prompt_feedback": {"block_reason": "PRIVATE"}}, 422),
    *((EMBED, {"embedding": {"values": vector}}, 502) for vector in (
        [1], [True] * 3072, [0] * 3072, [float("inf")] * 3072)),
    (EMBED, {"embedding": {"values": [1] * 3072}, "truncated": True}, 502)])
@pytest.mark.parametrize("known", [True, False])
def test_an_answer_that_cannot_be_used_still_costs_what_its_bill_says(cloud, model, reply, told, known):
    """Blocked, cut or wrong, Google bills it. Without a bill it spends the hold."""
    receipt = {DECIDE: {"usage": {"total_input_tokens": 50, "total_output_tokens": 0, "total_tokens": 50}},
               EMBED: {"usageMetadata": {"promptTokenCount": 50, "totalTokenCount": 50}},
               FLASH: {"usageMetadata": bill(50, 10)}}[model]
    everywhere(cloud, lambda body: (200, reply | (receipt if known else {})))
    g, step = gateway(), Step()
    usd = {DECIDE: 50 * 0.11, EMBED: 50 * 0.2, FLASH: 50 * 0.825 + 10 * 4.125}[model] / 1e6
    assert ask(g, model, step=step) == (told if known or told == 422 else 502)
    [(_, paid, _, prompt, _)] = step.bills
    assert (paid, prompt) == ((pytest.approx(usd), 50) if known else (None, None))
    assert counts(g) == [(units(usd if known else step.reserved[0][1]), 0)] * 3
    assert "PRIVATE" not in str(cloud.docs)


def test_a_segment_that_neither_wrote_nor_thought_is_no_progress(cloud):
    cloud.model = lambda body: (200, said("", "CONTINUATION", continuationToken="t") | {"usageMetadata": bill(50, 0)})
    assert ask(gateway()) == 502


def test_a_continued_answer_is_no_whole_json(cloud):
    cloud.model = lambda body: (200, said('"end": 1}') | {"usageMetadata": bill()})
    assert ask(gateway(), body=most(65536, continuationToken="t")) == 200 and ask(gateway()) == 502


@pytest.mark.parametrize(("doc", "damage"), [
    *((doc, {field: value}) for doc in (DAY, MONTH)
      for field, value in (("spent_usd", -10), ("spent_usd", False), ("spent_usd", 1.0), ("spent_usd", None),
                           ("held_usd", -10), ("held_usd", "NaN"), ("held_usd", None), ("booked_units", None),
                           ("booked_units", 0), ("booked_units", 3 * serve.UNITS), ("spent_floor_units", 0.5))),
    *((TOTAL, {field: value}) for field in ("spent", "held") for value in (None, -1, 0.5, True, 7)),
    *((serve.CONTROL, {field: value}) for field in ("managed_started", "managed_spent", "managed_held")
      for value in (None, 7)), (TOTAL, None), (serve.CONTROL, None)])
def test_counts_that_do_not_agree_stop_every_request(cloud, doc, damage):
    """None deletes a field, or the document."""
    g = gateway()
    seed(g, 2 * serve.UNITS, 2 * serve.UNITS, 2 * serve.UNITS)
    put(g, serve.CONTROL, {"day": DAY, "month": MONTH})
    if damage is None:
        g.store.commit([g.store.remove(doc)])
    else:
        fields = g.store.read(doc) | damage
        g.store.commit([g.store.write(doc, {k: v for k, v in fields.items() if v is not None})])
    with pytest.raises(serve.StoreError):
        ask(g)
    assert not cloud.asked


@pytest.mark.parametrize(("doc", "damage"), [
    *((doc, damage) for doc in (DAY, MONTH) for damage in (None, {"spent_usd": 0.0}, {"held_usd": 0.0},
                                                           {"spent_usd": "damaged"})),
    (TOTAL, None), (TOTAL, {"spent": 0}), (TOTAL, {"held": 0})])
def test_counts_damaged_while_google_works_keep_the_hold_until_they_are_put_right(cloud, doc, damage):
    clock, saved = Clock(), {}
    g = gateway(clock)
    seed(g, *[2 * serve.UNITS] * 3)

    def damaged(body):
        saved.update(g.store.read(doc))
        g.store.commit([g.store.remove(doc) if damage is None else g.store.write(doc, saved | damage)])
        return fake.answer(body)

    cloud.model = damaged
    assert ask(g) == 200 and len(stored(cloud, "holds")) == 1 and not stored(cloud, "lines")
    clock.at += timedelta(seconds=serve.LAPSE)
    for _ in range(2):
        with pytest.raises(serve.StoreError):
            ask(gateway(clock))
    assert len(cloud.asked) == 1 and not stored(cloud, "lines")
    put(g, doc, saved)
    assert g.experiment()[0] == 200 and counts(g) == [(units(2 + WORST), 0)] * 3
    assert [line["lapsed"] for line in stored(cloud, "lines")] == [True]


def test_a_reset_during_anothers_settlement_cannot_hide_what_was_spent(cloud):
    g = gateway()

    def older(body):
        cloud.model = fake.answer
        assert ask(gateway()) == 200
        put(g, DAY, {"spent_usd": 0.0})    # as it was when this request took its hold
        return fake.answer(body)

    cloud.model = older
    assert ask(g) == 200 and len(stored(cloud, "lines")) == len(stored(cloud, "holds")) == 1
    with pytest.raises(serve.StoreError):
        ask(g)


def test_a_settlement_between_two_reads_of_the_counts_is_no_damage(cloud, monkeypatch):
    g = gateway()
    assert ask(g) == 200
    snapshot, seen = g.store.snapshot, []

    def interleave(doc):
        if doc == TOTAL and not seen:
            seen.append(doc)
            assert ask(gateway()) == 200
        return snapshot(doc)

    monkeypatch.setattr(g.store, "snapshot", interleave)
    assert ask(g) == 200 and len(stored(cloud, "lines")) == 3
    assert counts(g) == [(sum(units(line["usd"]) for line in stored(cloud, "lines")), 0)] * 3


@pytest.mark.parametrize("taken", [True, False])
def test_a_settlement_firestore_does_not_confirm_is_counted_once(cloud, monkeypatch, taken):
    """Taken, its reply is lost and the real cost stands. Not taken, the hold stays and lapses."""
    clock, handle = Clock(), cloud.handle
    g = gateway(clock)

    def lost(method, url, body):
        if url.endswith(":commit") and b"/lines/" in body:
            if taken:
                handle(method, url, body)
            raise ConnectionResetError
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", lost)
    assert ask(g) == 200
    monkeypatch.setattr(cloud, "handle", handle)
    clock.at += timedelta(seconds=serve.LAPSE)
    assert g.experiment()[0] == 200
    [line] = stored(cloud, "lines")
    assert bool(line.get("lapsed")) != taken and (line["usd"] == pytest.approx(WORST)) != taken
    assert counts(g) == [(units(line["usd"]), 0)] * 3


def test_a_refusal_holds_when_its_line_cannot_be_written(cloud, monkeypatch):
    handle = cloud.handle
    monkeypatch.setattr(cloud, "handle", lambda method, url, body: (503, b"<html>") if url.endswith(":commit")
                        else handle(method, url, body))
    assert ask(gateway(DAY_LIMIT_USD="0")) == "day" and not cloud.asked


def test_a_price_counts_from_its_first_day(cloud):
    """From 12 January 2027 Hydrogen's uncached input can cost a quarter more, and the bill does not say when."""
    clock = Clock(datetime(2027, 1, 11, 22, 59, 59, tzinfo=UTC))
    g, steps = gateway(clock), [Step(), Step()]
    cloud.model = answers(bill(1000, 100))
    for step in steps:
        assert ask(g, HYDROGEN, most(131072), step) == 200
        clock.at += timedelta(seconds=2)
    assert [step.reserved[0][1] for step in steps] == [2.162688, 2.568192]
    assert [step.bills[0][1] for step in steps] == pytest.approx([(1000 * rate + 100 * 8.25) / 1e6
                                                                  for rate in (1.65, 1.65 * 1.25)])
    assert [line.get("cache_bound") for line in stored(cloud, "lines")] == [None, True]


# What reaches Google


def test_each_operation_reaches_google_in_europe_as_google_takes_it(cloud, monkeypatch):
    sent, handle = [], cloud.handle

    def look(method, url, body):
        if "/locations/" in url:
            sent.append((url, body))
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", look)
    parts = [TEXT, {"attachment": 0}]
    step = Step(("application/pdf", "gs://p-staging/managed-1"))
    body = most(65536, contents=[{"role": "user", "parts": parts}], continuationToken="t")
    assert ask(gateway(), body=body, step=step) == 200
    steps = [Step() for _ in range(3)]
    assert [ask(gateway(), model, step=step) for model, step in zip((HYDROGEN, DECIDE, EMBED), steps, strict=True)] == [
        200] * 3
    google = "https://aiplatform.eu.rep.googleapis.com/{}/projects/p/locations/eu/"
    models = google + "publishers/google/models/{}"
    file = {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://p-staging/managed-1"}}
    whole = body | {"contents": [{"role": "user", "parts": [TEXT, file]}]}
    assert sent == [(url, json.dumps(body, separators=(",", ":")).encode()) for url, body in (
        (models.format("v1", FLASH + ":generateContent"), whole),
        (models.format("v1beta1", HYDROGEN + ":generateContent"), BODY),
        (google.format("v1") + "decisions", {"model": DECIDE, "input": TEXT["text"], "questions": {
            k: {"type": "noul", "instructions": q} for k, q in ASK[DECIDE]["questions"].items()}}),
        (models.format("v1", EMBED + ":embedContent"), {"content": {"parts": [TEXT]}}))]
    decision, vector = (json.loads(step.bills[0][2]) for step in steps[1:])
    assert decision["probabilities"] == {"a": 0.9, "b": 0.1} and len(vector["vector"]) == 3072
    assert decision["usage"].keys() == vector["usage"].keys() == {"prompt", "cached", "output", "thoughts"}


def config(**changed):
    return BODY | {"generationConfig": CONFIG | changed}


def shaped(child):
    return config(responseSchema={"type": "OBJECT", "properties": {"x": child}})


DEEP = reduce(lambda child, _: {"type": "ARRAY", "items": child}, range(16), {"type": "STRING"})


@pytest.mark.parametrize(("model", "body", "told"), [
    *((FLASH, body, 400) for body in (
        b"not json", b"[]", b"[" * 100_000, b"\xff", b'{"contents": [], "contents": []}', {"contents": TURN},
        BODY | {"generationConfig": []}, BODY | {"tools": [{"googleSearch": {}}]},
        BODY | {"systemInstruction": {"parts": [TEXT]}}, BODY | {"cachedContent": "x"},
        *(BODY | {"continuationToken": t} for t in ("", 1, None)),
        *(config(maxOutputTokens=n) for n in (-1, 0, 0.5, "1", True, None, serve.MAX_OUT + 1)),
        *(config(thinkingConfig=t) for t in ({"thinkingBudget": 1}, "high", {"thinkingLevel": "minimal"},
                                             {"thinkingLevel": ""}, {"thinkingLevel": "XHIGH"})),
        config(responseMimeType="text/plain"), config(responseMimeType=1), config(temperature=0),
        *(BODY | {"contents": turns} for turns in (TURN * 2, [TURN[0] | {"role": "model"}], [TURN[0] | {"x": 1}])),
        *(BODY | {"contents": [{"role": "user", "parts": [part]}]} for part in (
            {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://another-bucket/x.pdf"}},
            {"inline_data": {"mime_type": "application/pdf", "data": "JVBERi0="}},
            {"inline_data": {"mime_type": "application/pdf", "sha256": "0" * 64}}, TEXT | {"attachment": 0},
            {"attachment": "0"}, {"attachment": True}, {"text": 1}, "x")),
        *(config(responseSchema=s) for s in (
            None, {}, {"type": "OBJECT"}, SCHEMA | {"required": ["x"]}, SCHEMA | {"required": ["rows", "rows"]},
            SCHEMA | {"propertyOrdering": ["no"]}, SCHEMA | {"description": "x" * 65536})),
        *map(shaped, (DEEP, {"type": "STRING", "enum": [""]}, {"type": "ARRAY", "items": {}, "maxItems": True},
                      {"type": "STRING", "pattern": "x"}, {"type": "INTEGER", "maximum": -2, "minimum": 42},
                      {"type": "NUMBER", "minimum": float("nan")}, {"type": "BOOLEAN", "nullable": 1},
                      {"$ref": "foreign"})))),
    *((FLASH, BODY | {"contents": [{"role": "user", "parts": [TEXT, {"attachment": n}]}]}, 403) for n in (0, 1, -1)),
    (FLASH, bytes(serve.ASKED + 1), 413), ("gemini-unpriced", BODY, 400),
    *((DECIDE, TEXT | {"questions": q}, 400) for q in (
        [], {}, {"a": False}, {"a": " "}, {"a": "x" * 262_144}, {f"k{i}": "q" for i in range(1001)},
        *({key: "q"} for key in ("K1:K2", "Å", "k" * 65, "k\n", "", "k k")))),
    (DECIDE, ASK[DECIDE] | {"tools": []}, 400), (DECIDE, b'{"text":"x","questions":{"k":"a","k":"b"}}', 400),
    *((EMBED, body, 400) for body in ([], {}, {"text": " "}, {"text": ["a"]}, {"text": "x" * 8193}, TEXT | {"n": 1}))])
def test_a_request_the_reader_never_sends_is_refused_before_anything_is_held_or_asked(cloud, model, body, told):
    step = Step()
    assert ask(gateway(), model, body, step) == told
    assert not step.reserved and not step.bills and not cloud.docs and not cloud.issued


def test_a_model_answers_only_its_own_operation(cloud):
    for route in ("decisions", "embed", "files"):
        assert gateway().ask(route, FLASH, json.dumps(BODY).encode(), {}, scope=Step())[0] == 400
    assert not cloud.issued


def test_thinking_levels_and_question_ids_at_their_edges_are_taken(cloud):
    for model, level in ((FLASH, "low"), (CARBON, "high"), (NEON, "xhigh"), (HYDROGEN, "XHIGH")):
        assert ask(gateway(), model, config(thinkingConfig={"thinkingLevel": level})) == 200
        assert cloud.asked[-1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": level.upper()}
    questions = {f"k{i}": "q" for i in range(999)} | {"k1-_" * 16: "q"}
    assert ask(gateway(), DECIDE, TEXT | {"questions": questions}) == 200
    assert ask(gateway(), EMBED, {"text": "x" * 8192}) == 200


# The gateway itself


def test_the_gateway_does_not_start_without_its_settings_or_on_a_limit_that_is_no_amount(cloud):
    with pytest.raises(SystemExit) as stopped:
        serve.Gateway({k: v for k, v in ENV.items() if k not in ("DAY_LIMIT_USD", "FILES_BUCKET")})
    assert str(stopped.value) == "the AI gateway needs DAY_LIMIT_USD, FILES_BUCKET"
    for name in ("DAY_LIMIT_USD", "MONTH_LIMIT_USD", "MANAGED_LIMIT_USD"):
        for amount in ("nan", "inf", "-1", "1000001"):
            with pytest.raises(ValueError, match="invalid managed limits"):
                gateway(**{name: amount})
    unset = {k: v for k, v in ENV.items() if k != "MANAGED_LIMIT_USD"}
    assert ask(serve.Gateway(unset, Clock())) == "experiment"


def test_an_access_token_is_not_used_once_it_has_expired(cloud, monkeypatch):
    g = gateway()
    assert ask(g) == 200
    later = time.time() + cloud.lifetime
    monkeypatch.setattr(time, "time", lambda: later)
    assert ask(g) == 200 and len(cloud.issued) == 2


def test_the_stand_in_refuses_what_google_refuses(cloud, monkeypatch):
    """So a gateway that leaves out what Google needs fails here too."""
    meta = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
    flavor = {"Metadata-Flavor": "Google"}
    assert serve.http("GET", meta)[0] == 403 and serve.http("POST", meta, headers=flavor)[0] == 405
    token = json.loads(serve.http("GET", meta, headers=flavor)[2])["access_token"]
    models = "https://aiplatform.eu.rep.googleapis.com/v1/projects/p/locations/eu/publishers/google/models/"
    for method, url, found in (("GET", f"https://firestore.googleapis.com/v1/{DAY}", 404),
                               ("GET", "https://storage.googleapis.com/storage/v1/b/b/o/x", 404),
                               ("POST", models + FLASH + ":generateContent", 200)):
        body = b"{}" if method == "POST" else None
        for bearer in ({}, {"Authorization": "Bearer made-up"}, {"Authorization": token}):
            assert serve.http(method, url, body, bearer)[0] == 401, (url, bearer)
        good = {"Authorization": f"Bearer {token}"}
        assert serve.http(method, url, body, good)[0] == found, url
        with monkeypatch.context() as m:
            later = time.time() + cloud.lifetime
            m.setattr(time, "time", lambda later=later: later)
            assert serve.http(method, url, body, good)[0] == 401, url
    for model, level in ((HYDROGEN, "low"), (CARBON, "XHIGH"), (NEON, "MINIMAL")):
        assert cloud.handle("POST", models + model + ":generateContent", json.dumps(
            config(thinkingConfig={"thinkingLevel": level})).encode())[0] == 400
