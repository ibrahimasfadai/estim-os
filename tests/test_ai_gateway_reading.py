"""One reading budget across all model operations. Only the local Cloud sees these invented requests."""
import hashlib
import json
import threading
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta

import pytest
from test_ai_gateway import (
    BUCKET,
    Clock,
    Stopped,
    given,
    over_http,
    owner,
    program,
    settings,
    store_down_after_one_write,
)

from ai_gateway import fake, serve

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)
AUTH = {"Authorization": "Bearer caller-token"}
PILOT = AUTH | {"X-Experiment": "reading-200-v1", "X-Run": "r1", "X-Step": "example"}
STATUS = "/experiment/reading-200-v1"
GENERATE = "/generate/gemini-4-hydrogen"
DECIDE = "/decisions/gemini-decision-2"
EMBED = "/embed/gemini-embedding-2"
EU = "https://aiplatform.eu.rep.googleapis.com/v1/projects/p/locations/eu"
SCHEMA = {"type": "OBJECT", "properties": {"rows": {"type": "ARRAY", "items": {
    "type": "OBJECT", "properties": {"text": {"type": "STRING"}, "page": {"type": "INTEGER", "minimum": 1}},
    "required": ["text", "page"]}}}, "required": ["rows"]}
CONFIG = {"maxOutputTokens": 32768, "responseMimeType": "application/json", "responseSchema": SCHEMA,
          "thinkingConfig": {"thinkingLevel": "LOW"}}
ROW = {"text": "Installera två uttag."}
ASK = {EMBED: ROW, DECIDE: ROW | {"questions": {"a": "Is it an order?", "b": "Does it name a row?"}},
       GENERATE: {"contents": [{"role": "user", "parts": [ROW]}], "generationConfig": CONFIG}}
WORST = {EMBED: 0.0016384, DECIDE: 0.02883584, GENERATE: 1.9464192}
ENV = settings() | {"DAY_LIMIT_USD": "45", "MONTH_LIMIT_USD": "450"}
DEV = {"K_SERVICE": "ai-gateway-dev", "FIRESTORE_DATABASE": "ai-gateway-dev"}
DEV_SPENT = 92_642_555_825


@pytest.fixture
def cloud(monkeypatch):
    cloud = fake.Cloud()
    monkeypatch.setattr(urllib.request, "urlopen", cloud.urlopen)
    return cloud


def gateway(now=NOW, **env):
    return serve.Gateway(ENV | env, Clock(now))


def ask(g, path, body=None, headers=PILOT):
    raw = json.dumps(ASK[path] if body is None else body).encode()
    return g.handle("POST", path, headers, given(raw))


def counts(g):
    status, headers, body = g.handle("GET", STATUS, AUTH, given(b""))
    assert status == 200 and headers["Cache-Control"] == "no-store"
    return json.loads(body)


def lines(g):
    return [fields for _, fields in g.store.query("lines", "GREATER_THAN_OR_EQUAL", "")]


def test_prices_change_only_on_the_new_date_and_match_the_endpoint(cloud):
    g = gateway()
    for model, rates in {"gemini-4-hydrogen": (1.65, 0.0825, 8.25), "gemini-4-neon": (3.3, 0.165, 16.5),
                         "gemini-4-carbon": (4.4, 0.22, 22), "gemini-3.8-flash": (0.825, 0.0825, 4.125)}.items():
        eu = serve.price(g.prices, model, "2026-12-18")
        old = serve.price(g.prices, model, "2026-12-17")
        worldwide = serve.price(g.prices, model, "2026-12-18", "global")
        assert eu and old and worldwide
        for key, rate in zip(("input", "cached_input", "output"), rates, strict=True):
            assert eu[key] == rate
            assert old[key] == worldwide[key] == pytest.approx(rate / 1.1)
    assert (serve.price(g.prices, "gemini-3.8-flash", "2027-01-01") or {})["input"] == 1.65


def test_vertex_paths_request_shapes_keyed_answers_and_actual_usage(cloud, monkeypatch):
    g = gateway()
    sent, handle = [], cloud.handle

    def capture(method, url, body):
        if "/locations/" in url:
            sent.append((method, url, json.loads(body), counts(g)["held_usd"]))
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", capture)
    assert counts(g) == {"limit_usd": 10, "spent_usd": 0, "held_usd": 0}
    assert ask(g, GENERATE)[0] == 200
    status, _, raw = ask(g, DECIDE)
    decision = json.loads(raw)
    assert status == 200 and decision["probabilities"] == {"a": 0.9, "b": 0.1}
    status, _, raw = ask(g, EMBED)
    embed = json.loads(raw)
    assert status == 200 and len(embed["vector"]) == 3072 and any(embed["vector"])
    assert sent == [
        ("POST", EU.replace("/v1/", "/v1beta1/") + "/publishers/google/models/gemini-4-hydrogen:generateContent",
         ASK[GENERATE], pytest.approx(WORST[GENERATE])),
        ("POST", EU + "/decisions", {"model": "gemini-decision-2", "input": ROW["text"], "questions": {
            "a": {"type": "noul", "instructions": "Is it an order?"},
            "b": {"type": "noul", "instructions": "Does it name a row?"}}}, pytest.approx(WORST[DECIDE])),
        ("POST", EU + "/publishers/google/models/gemini-embedding-2:embedContent",
         {"content": {"parts": [ROW]}}, pytest.approx(WORST[EMBED]))]
    d, e = decision["usage"]["prompt"], embed["usage"]["prompt"]
    assert d == fake.decide(sent[1][2])[1]["usage"]["total_input_tokens"]
    assert e == fake.embed(sent[2][2])[1]["usageMetadata"]["promptTokenCount"]
    for response, prompt in ((decision, d), (embed, e)):
        assert response["usage"] == {"prompt": prompt, "cached": 0, "output": 0, "thoughts": 0}
    n = fake.prompt_tokens(ASK[GENERATE])
    expected = ((n - n // 10) * 1.65 + n // 10 * 0.0825 + 440 * 8.25 + d * 0.11 + e * 0.2) / 1e6
    assert counts(g) == {"spent_usd": pytest.approx(expected), "held_usd": 0, "limit_usd": 10}
    for doc in g.periods(NOW):
        assert g.store.read(doc) == {"spent_usd": pytest.approx(expected), "held_usd": 0,
                                     "spent_floor_units": round(expected * serve.UNITS),
                                     "booked_units": round(expected * serve.UNITS)}
    ledger = lines(g)
    assert len(ledger) == 3 and sum(x["usd"] for x in ledger) == pytest.approx(expected)
    assert all((x["step"], x["run"], x["experiment"]) == ("example", "r1", "reading-200-v1") for x in ledger)
    assert {x["model"] for x in ledger} == {path.split("/")[-1] for path in ASK}
    assert "Installera" not in str(cloud.docs) and "order?" not in str(cloud.docs)


def test_fake_cloud_and_gateway_over_http_accept_two_independent_vectors_and_a_group():
    cloud = fake.Cloud()
    with program(cloud, ENV) as (port, log):
        def post(path, body):
            status, _, raw = over_http(port, "POST", path, json.dumps(body).encode(), PILOT)
            assert status == 200
            return json.loads(raw)

        a, b = [post(EMBED, {"text": t})["vector"] for t in ("Row one", "Row two")]
        assert a != b and len(a) == len(b) == 3072
        assert post(DECIDE, ASK[DECIDE])["probabilities"] == {"a": 0.9, "b": 0.1}
        assert post(GENERATE, ASK[GENERATE])["usageMetadata"]["promptTokenCount"] > 0
        assert json.loads(over_http(port, "GET", STATUS, headers=AUTH)[2])["spent_usd"] > 0
    assert "Row one" not in str(log)


def test_authentication_experiment_id_and_wrong_routes_are_checked_before_dispatch(cloud):
    g = gateway()
    for path in [*ASK, STATUS]:
        method = "GET" if path == STATUS else "POST"
        assert g.handle(method, path, {"Cookie": "gateway=owner-key"}, lambda n: pytest.fail())[0] == 401
        for bad in ("", "reading-200-v2", "../days"):
            assert g.handle(method, path, AUTH | {"X-Experiment": bad}, lambda n: pytest.fail())[0] == 400
    assert g.handle("GET", STATUS + "0", AUTH, given(b""))[0] == 404
    assert g.handle("POST", STATUS, AUTH, given(b""))[0] == 404
    for route in ("generate", "decisions", "embed"):
        for path in ASK:
            wrong = f"/{route}/{path.split('/')[-1]}"
            if path != wrong:
                assert ask(g, wrong, ASK[path])[0] == 400
    assert cloud.docs == {} and cloud.issued == {} and cloud.asked == []


def test_only_bounded_text_and_distinct_question_ids_reach_vertex(cloud):
    g = gateway()
    for body in ([], {}, {"text": " "}, {"text": ["a", "b"]}, {"text": "x" * 8193}, ROW | {"dimension": 1}):
        assert ask(g, EMBED, body)[0] == 400
    for questions in ([], {}, {"": "q"}, {"a": False}, {"a": " "}, {"a": "x" * 262144},
                      {f"k{i}": "q" for i in range(1001)}):
        assert ask(g, DECIDE, ROW | {"questions": questions})[0] == 400
    assert ask(g, DECIDE, ASK[DECIDE] | {"tools": []})[0] == 400
    raw = b'{"text":"x","questions":{"k":"a","k":"b"}}'
    assert g.handle("POST", DECIDE, PILOT, given(raw))[0] == 400
    assert not cloud.issued
    assert ask(g, DECIDE, ROW | {"questions": {f"k{i}": "q" for i in range(1000)}})[0] == 200
    assert ask(g, EMBED, {"text": "x" * 8192})[0] == 200


def test_reject_unsupported_inconsistent_or_unbounded_schemas_before_any_cloud_call(cloud):
    g = gateway()
    deep = {"type": "STRING"}
    for _ in range(16):
        deep = {"type": "ARRAY", "items": deep}
    for value in (None, {}, {"type": "OBJECT"}, SCHEMA | {"required": ["x"]}, SCHEMA | {"required": ["rows", "rows"]},
                  SCHEMA | {"propertyOrdering": ["no"]}, SCHEMA | {"description": "x" * 65536},
                  *({"type": "OBJECT", "properties": {"x": child}} for child in (
                      deep, {"type": "STRING", "enum": [""]}, {"type": "ARRAY", "items": {}, "maxItems": True},
                      {"type": "STRING", "pattern": "x"}, {"type": "INTEGER", "maximum": -2, "minimum": 42},
                      {"type": "NUMBER", "minimum": float("nan")}, {"type": "BOOLEAN", "nullable": 1},
                      {"type": "OBJECT", "properties": {"": {"type": "STRING"}}}, {"$ref": "foreign"}))):
        assert ask(g, GENERATE, ASK[GENERATE] | {"generationConfig": CONFIG | {"responseSchema": value}})[0] == 400
    for mime in ("", "text/plain"):
        assert ask(g, GENERATE, ASK[GENERATE] | {"generationConfig": CONFIG | {"responseMimeType": mime}})[0] == 400
    assert not cloud.issued


@pytest.mark.parametrize("route", ASK)
def test_all_routes_obey_pause_day_month_and_opt_in(cloud, route):
    assert ask(gateway(DAY_LIMIT_USD="0"), route)[1]["X-AI-Gateway"] == "refused"
    assert ask(gateway(MONTH_LIMIT_USD="0"), route)[1]["X-AI-Gateway"] == "refused"
    g = gateway()
    owner(g, "POST", "/pause")
    assert ask(g, route)[1]["X-AI-Gateway"] == "refused"
    assert {x["refused"] for x in lines(g)} == {"day", "month", "paused"}
    assert not cloud.asked
    owner(g, "POST", "/resume")
    assert ask(g, route, headers=AUTH)[0] == 200
    assert counts(g)["spent_usd"] == 0 and g.store.read(g.periods(NOW)[0])["spent_usd"] > 0


def test_mixed_requests_racing_in_different_months_cannot_both_spend_the_rest(cloud, monkeypatch):
    """The pilot is the only shared counter. Force the same first read, keep the winner's hold until the others wait."""
    callers = [gateway(NOW + timedelta(days=31 * n)) for n in range(3)]
    amount = max(WORST.values())
    seed(callers[0], 10 - amount)
    start, release = threading.Barrier(3), threading.Event()
    entered, first, handle = [], {threading.get_ident()}, cloud.handle

    def simultaneous(method, url, body):
        result = handle(method, url, body)
        if url.endswith("/experiments/reading-200-v1") and threading.get_ident() not in first:
            first.add(threading.get_ident())
            start.wait(timeout=5)
        if "/locations/" in url:
            entered.append(url)
            assert release.wait(timeout=10)
        return result

    # Either the writing model fits alone, or the two text operations fit together.
    monkeypatch.setattr(cloud, "handle", simultaneous)
    with ThreadPoolExecutor(3) as pool:
        futures = [pool.submit(ask, g, route) for g, route in zip(callers, reversed(ASK), strict=True)]
        try:
            done, _ = wait(futures, timeout=5, return_when=FIRST_COMPLETED)
            assert done
            for future in done:
                status, headers, _ = future.result()
                assert status == 429 and headers.get("Retry-After") and "X-AI-Gateway" not in headers
            held = callers[0].store.read(serve.PILOT)
            assert 0 < held["held"] <= 10 * serve.UNITS - held["spent"]
        finally:
            release.set()
        replies = [future.result()[0] for future in futures]
    assert 429 in replies and 200 in replies
    assert len(entered) == replies.count(200) < 3


@pytest.mark.parametrize("route", ASK)
def test_a_hold_that_reaches_ten_exactly_fits_and_a_restart_cannot_spend_it_again(cloud, route):
    g = gateway()
    seed(g, 10 - WORST[route])

    def silent(req):
        raise TimeoutError

    cloud.model = cloud.decide = cloud.embed = silent
    assert ask(g, route)[0] == 502
    again = gateway(NOW + timedelta(days=31))
    assert counts(again) == {"limit_usd": 10, "spent_usd": 10, "held_usd": 0}
    owner(again, "POST", "/raise")
    for path in ASK:
        status, headers, _ = ask(again, path)
        assert status == 429 and headers.get("X-AI-Gateway") == "refused" and "Retry-After" not in headers
    assert len(cloud.asked) == 1 and not cloud.told
    assert counts(again)["spent_usd"] == 10
    assert [x.get("refused") for x in lines(g)].count("experiment") == 3


def test_a_crash_or_failed_settlement_keeps_the_hold_until_lapse_and_lapses_once(cloud, monkeypatch):
    g = gateway()

    def crash(req):
        raise Stopped

    cloud.decide = crash
    with pytest.raises(Stopped):
        ask(g, DECIDE)
    with store_down_after_one_write(cloud, monkeypatch):
        assert ask(g, EMBED)[0] == 200
    both = pytest.approx(WORST[DECIDE] + WORST[EMBED])
    assert counts(gateway()) == {"spent_usd": 0, "held_usd": both, "limit_usd": 10}
    later = gateway(NOW + timedelta(minutes=30))
    for _ in range(2):
        assert counts(later) == {"spent_usd": both, "held_usd": 0, "limit_usd": 10}
    for doc in g.periods(NOW):
        assert g.store.read(doc) == {"spent_usd": both, "held_usd": pytest.approx(0),
                                     "spent_floor_units": 304742400, "booked_units": 304742400}
    assert len(lines(g)) == 2 and all(x["lapsed"] for x in lines(g))


@pytest.mark.parametrize("route", ASK)
def test_bad_bills_and_only_potentially_billable_timeouts_take_the_whole_reservation(cloud, route):
    g = gateway()
    bad = [b'{"bad"', [], {}, {"usage": [], "usageMetadata": "no"},
           {"usage": {"total_input_tokens": 4, "total_output_tokens": 0, "total_tokens": 1},
            "usageMetadata": {"promptTokenCount": 4, "cachedContentTokenCount": 5, "totalTokenCount": 4}},
           {"usage": {"total_input_tokens": True, "total_output_tokens": 0, "total_tokens": 1},
            "usageMetadata": {"promptTokenCount": -1, "totalTokenCount": 1}},
           {"usage": {"total_input_tokens": 262145, "total_output_tokens": 0, "total_tokens": 262145},
            "usageMetadata": {"promptTokenCount": 1048577, "totalTokenCount": 1048577}}]
    for i, body in enumerate(bad):
        # Spend only one hold per test case, even if the invalid response covers a full generation window.
        cloud.docs.clear()
        cloud.times.clear()
        cloud.model = cloud.decide = cloud.embed = lambda req, body=body: (200, body)
        assert ask(g, route)[0] == 502, i
        assert counts(g) == {"limit_usd": 10, "spent_usd": pytest.approx(WORST[route]), "held_usd": 0}
        assert lines(g)[0]["unknown"]
    cloud.model = cloud.decide = cloud.embed = lambda req: (504, {"error": {}})
    assert ask(g, route)[0] == 504
    assert counts(g)["spent_usd"] == pytest.approx(WORST[route] * (2 if route == GENERATE else 1))


def test_refusals_pass_through_and_only_an_unavailable_eu_embedding_can_use_global(cloud, monkeypatch):
    g = gateway()
    handle, sent = cloud.handle, []

    def refuse(method, url, body):
        if "/locations/" in url:
            sent.append(url)
            if "/locations/eu/" in url:
                return code, {"error": {"code": code}}
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", refuse)
    for code in (401, 403, 429, 404):
        for route in ASK:
            if route == EMBED and code == 404:
                continue
            status, headers, raw = ask(g, route)
            assert status == code and "X-AI-Gateway" not in headers and json.loads(raw)["error"]["code"] == code
    assert counts(g)["spent_usd"] == counts(g)["held_usd"] == 0
    assert all("/locations/eu/" in url for url in sent)
    assert cloud.told == [{"level": "provider", "gateway": "ai-gateway"}]
    assert ask(g, EMBED)[0] == 200
    assert sent[-1] == ("https://aiplatform.googleapis.com/v1/projects/p/locations/global/publishers/google/"
                        "models/gemini-embedding-2:embedContent")
    assert len(lines(g)) == len(sent) and counts(g)["spent_usd"] > 0


def test_bad_answers_do_not_escape_or_erase_known_usage(cloud):
    g = gateway()
    correct = {"type": "noul", "noul": 0.1}
    answers = [{"a": correct}, {"a": correct, "c": correct}, {"a": correct, "b": correct, "c": correct},
               {"a": correct, "b": {"type": "score", "noul": 0.1}},
               *({"a": correct, "b": {"type": "noul", "noul": x}} for x in (None, True, 1.1, -0.1, float("nan")))]
    bill = {"total_input_tokens": 50, "total_tokens": 50, "total_output_tokens": 0}
    for values in answers:
        cloud.decide = lambda req, values=values: (200, {"answers": values, "usage": bill})
        assert ask(g, DECIDE)[0] == 502
    cloud.decide = lambda req: (200, {"prompt_feedback": {"block_reason": "SAFETY"},
                                      "answers": {"a": correct, "b": correct}, "usage": bill})
    assert ask(g, DECIDE)[0] == 422
    bad = [[1], [True] * 3072, [0] * 3072, [float("inf")] * 3072, [1] * 3072]
    for vector in bad:
        cloud.embed = lambda req, v=vector: (200, {"embedding": {"values": v}, "truncated": v is bad[-1],
                                                  "usageMetadata": {"promptTokenCount": 40, "totalTokenCount": 40}})
        assert ask(g, EMBED)[0] == 502
    assert counts(g)["spent_usd"] == pytest.approx(((len(answers) + 1) * 50 * 0.11 + len(bad) * 40 * 0.20) / 1e6)
    assert all(x["status"] in (422, 502) and x["input"] > 0 for x in lines(g))


def test_schema_and_files_survive_each_segment_and_missing_files_spend_nothing(cloud):
    g = gateway()
    raw = b"example drawing"
    sha = hashlib.sha256(raw).hexdigest()
    reference = {"inline_data": {"mime_type": "application/pdf", "sha256": sha}}
    config = CONFIG | {"maxOutputTokens": 131072}
    req = ASK[GENERATE] | {"contents": [{"role": "user", "parts": [ROW, reference]}], "generationConfig": config}
    status, headers, _ = ask(g, GENERATE, req)
    assert status == 409 and headers["X-AI-Gateway"] == "missing" and not cloud.asked
    assert counts(g)["spent_usd"] == counts(g)["held_usd"] == 0
    assert g.handle("PUT", f"/files/{sha}", AUTH, given(raw))[0] == 201
    cloud.model = fake.in_two(fake.answer)
    first = json.loads(ask(g, GENERATE, req)[2])
    part = first["candidates"][0]
    assert part["finishReason"] == "CONTINUATION"
    n = first["usageMetadata"]["promptTokenCount"]
    assert first["usageMetadata"]["totalTokenCount"] == n + 65536
    continuation = req | {"continuationToken": part["continuationToken"]}
    second = json.loads(ask(g, GENERATE, continuation)[2])
    assert second["candidates"][0]["finishReason"] == "STOP"
    assert second["usageMetadata"]["promptTokenCount"] == n + 65536
    full = "".join(x["candidates"][0]["content"]["parts"][0]["text"] for x in (first, second))
    assert json.loads(full) == {"rows": []}
    assert len(cloud.asked) == 2 and len(lines(g)) == 2
    for body in cloud.asked:
        assert body["generationConfig"] == config
        assert body["contents"][0]["parts"][1] == {
            "fileData": {"mimeType": "application/pdf", "fileUri": f"gs://{BUCKET}/{sha}"}}
    assert counts(g)["spent_usd"] == pytest.approx(sum(line["usd"] for line in lines(g)))


def test_pilot_without_schema_waits_for_a_hold_then_the_same_request_fits(cloud):
    g = gateway()
    waiting, release = threading.Event(), threading.Event()

    def hold_embedding(body):
        waiting.set()
        assert release.wait(5)
        return fake.embed(body)

    cloud.embed = hold_embedding
    seed(g, 10 - WORST[GENERATE] - WORST[EMBED] / 2)
    req = ASK[GENERATE] | {"generationConfig": {"maxOutputTokens": CONFIG["maxOutputTokens"]}}
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(ask, g, EMBED)
        try:
            assert waiting.wait(5)
            status, headers, _ = ask(gateway(), GENERATE, req)
            assert status == 429 and headers.get("Retry-After") and "X-AI-Gateway" not in headers
            assert len(cloud.asked) == 1 and not lines(g)
        finally:
            release.set()
        assert future.result()[0] == 200
    assert ask(gateway(), GENERATE, req)[0] == 200
    assert len(lines(g)) == 2 and counts(g)["held_usd"] == 0


def test_duplicate_provider_answer_cannot_be_accepted_as_the_last_one(cloud):
    g = gateway()
    duplicate = (b'{"answers":{"a":{"type":"noul","noul":1},"a":{"type":"noul","noul":0},'
                 b'"b":{"type":"noul","noul":0}},'
                 b'"usage":{"total_input_tokens":10,"total_tokens":10,"total_output_tokens":0}}')
    cloud.decide = lambda req: (200, duplicate)
    assert ask(g, DECIDE)[0] == 502
    assert counts(g)["spent_usd"] == pytest.approx(WORST[DECIDE])


def test_a_corrupt_counter_never_frees_room(cloud):
    g = gateway()
    g.store.put(serve.PILOT, {"held": -1})
    with pytest.raises(serve.StoreError):
        ask(g, EMBED)
    assert not cloud.asked


def test_untrusted_output_or_cache_counts_cannot_spend_outside_the_hold(cloud):
    g = gateway()
    for change in ({"cachedContentTokenCount": -1}, {"candidatesTokenCount": 32769, "totalTokenCount": 32770}):
        cloud.model = lambda req, c=change: (200, {"usageMetadata": {"promptTokenCount": 1, "totalTokenCount": 1} | c})
        assert ask(g, GENERATE)[0] == 502
    assert counts(g)["spent_usd"] == pytest.approx(2 * WORST[GENERATE])


DECEMBER = datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC)
JANUARY = DECEMBER + timedelta(seconds=2)


def seed(g, spent):
    g.store.put(serve.PILOT, {"spent": round(spent * serve.UNITS), "held": 0})


def existing_pilot(g, spent):
    g.store.put(serve.PILOT, {"spent": spent, "held": 0})
    g.store.put(serve.CONTROL, {"pilot_started": True, "pilot_spent": spent, "pilot_held": 0})


@pytest.mark.parametrize("env", [{}, {"K_SERVICE": "ai-gateway-dev"}, {"FIRESTORE_DATABASE": "ai-gateway-dev"}])
def test_only_the_development_service_with_its_own_database_can_exceed_ten(cloud, env):
    g = gateway(**env)
    existing_pilot(g, 10 * serve.UNITS)
    limit = counts(g)["limit_usd"]
    assert type(limit) is int and limit == 10
    assert ask(g, EMBED)[1]["X-AI-Gateway"] == "refused" and not cloud.asked


@pytest.mark.parametrize("period", ["day", "month"])
def test_development_still_checks_the_ordinary_limits_first(cloud, period):
    g = gateway(NOW, **DEV, **{f"{period.upper()}_LIMIT_USD": "0"})
    existing_pilot(g, DEV_SPENT)
    assert ask(g, EMBED)[1]["X-AI-Gateway"] == "refused" and not cloud.asked
    assert lines(g)[0]["refused"] == period and counts(g)["spent_usd"] == 9.2642555825


def test_development_keeps_prior_spend_and_counts_a_check_and_concurrent_holds_across_restarts(cloud):
    g = gateway(NOW, **DEV)
    existing_pilot(g, DEV_SPENT)
    assert counts(g) == {"limit_usd": 30, "spent_usd": 9.2642555825, "held_usd": 0}
    assert ask(g, EMBED, {"text": "x"}, PILOT | {"X-Run": "check"})[0] == 200
    paid = DEV_SPENT + 2_000  # one embedding token
    neon = "/generate/gemini-4-neon"
    together = threading.Barrier(4)

    def crash(body):
        together.wait(timeout=5)
        raise Stopped

    cloud.model = crash
    with ThreadPoolExecutor(4) as pool:
        calls = [pool.submit(ask, gateway(NOW, **DEV), neon, long_request()) for _ in range(4)]
        for call in calls:
            with pytest.raises(Stopped):
                call.result()
    before = gateway(NOW + timedelta(seconds=serve.LAPSE - 1), **DEV)
    assert counts(before) == {"limit_usd": 30, "spent_usd": paid / serve.UNITS, "held_usd": 17.301504}
    status, headers, _ = ask(before, neon, long_request())
    assert status == 429 and "Retry-After" in headers and "X-AI-Gateway" not in headers
    for delay in (timedelta(seconds=serve.LAPSE), timedelta(days=31)):
        later = gateway(NOW + delay, **DEV)
        assert counts(later) == {"limit_usd": 30, "spent_usd": (paid + 173_015_040_000) / serve.UNITS, "held_usd": 0}
        assert ask(later, neon, long_request())[1]["X-AI-Gateway"] == "refused"
    assert len(cloud.asked) == 5 and sum(bool(x.get("lapsed")) for x in lines(g)) == 4


@pytest.mark.parametrize("extra", [0, 1])
def test_development_reservation_to_the_last_unit(cloud, extra):
    g = gateway(NOW, **DEV)
    paid = 30 * serve.UNITS - 16_384_000 + extra  # one full embedding hold, or one unit short
    existing_pilot(g, paid)
    if not extra:
        cloud.embed = lambda body: (200, {})  # missing receipt spends the entire hold
        assert ask(g, EMBED)[0] == 502
        paid = 30 * serve.UNITS
    again = gateway(NOW + timedelta(days=31), **DEV)
    status, headers, _ = ask(again, EMBED)
    assert status == 429 and headers["X-AI-Gateway"] == "refused" and "Retry-After" not in headers
    assert len(cloud.asked) == 1 - extra
    assert counts(again) == {"limit_usd": 30, "spent_usd": paid / serve.UNITS, "held_usd": 0}
    assert again.store.read(serve.PILOT) == {"spent": paid, "held": 0}
    assert again.store.read(serve.CONTROL).items() >= serve.pilot_guard(paid, 0).items()


@pytest.mark.parametrize("damage", ["missing", "no mirror", "mismatch", "below prior spend", "above limit"])
def test_development_never_starts_a_fresh_allowance_or_ignores_damage(cloud, damage):
    g = gateway(NOW, **DEV)
    if damage != "missing":
        invalid = {"below prior spend": DEV_SPENT - 1, "above limit": 30 * serve.UNITS + 1}
        existing_pilot(g, invalid.get(damage, DEV_SPENT))
    if damage == "no mirror":
        g.store.drop(serve.CONTROL)
    if damage == "mismatch":
        g.store.put(serve.CONTROL, {"pilot_held": 1})
    with pytest.raises(serve.StoreError):
        ask(g, EMBED)
    assert not cloud.asked
    assert ask(g, EMBED, headers=AUTH)[0] == 200


@pytest.mark.parametrize("when", ["file", "conflict", "commit"])
def test_flash_rechecks_price_even_if_the_reservation_itself_crosses_midnight(cloud, monkeypatch, when):
    clock = Clock(DECEMBER)
    g = serve.Gateway(ENV, clock)
    seed(g, 9)
    sha = "a" * 64
    req = {"contents": [{"role": "user", "parts": [{"inline_data": {"mime_type": "image/png", "sha256": sha}}]}],
           "generationConfig": {"maxOutputTokens": 8192}}
    cloud.objects[f"{BUCKET}/{sha}"] = b"picture"
    handle = cloud.handle

    def rollover(method, url, body):
        if when == "file" and sha in url:
            clock.at = JANUARY
        if clock.at == DECEMBER and url.endswith(":commit") and b"/holds/" in body:
            clock.at = JANUARY
            if when == "conflict":
                return 409, {"error": {"status": "ABORTED"}}
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", rollover)
    status, headers, _ = ask(g, "/generate/gemini-3.8-flash", req)
    assert status == 429 and headers["X-AI-Gateway"] == "refused" and not cloud.asked
    assert counts(g) == {"spent_usd": 9, "held_usd": 0, "limit_usd": 10}
    assert not g.store.query("holds", "GREATER_THAN_OR_EQUAL", "")
    [line] = lines(g)
    assert line["price_date"] == "2027-01-01" and line["at"] == JANUARY.isoformat()
    assert line["refused"] == "experiment"
    for doc in g.periods(DECEMBER):
        assert g.store.read(doc).get("held_usd", 0) == 0


@pytest.mark.parametrize("blocked", ["day", "month", "pause", "none"])
def test_global_fallback_admits_at_its_own_time_price_and_limits(cloud, blocked):
    clock = Clock(DECEMBER)
    g = serve.Gateway(ENV, clock)
    g.prices.append({"starts_on": "2027-01-01", "model": serve.EMBEDDING, "input": 1.5, "cached_input": 0,
                     "output": 0, "global": {"input": 0.75}})
    day, month = g.periods(JANUARY)
    if blocked in ("day", "month"):
        g.store.put(day if blocked == "day" else month, {"spent_usd": 45.0 if blocked == "day" else 450.0})

    def fallback(body):
        if clock.at == DECEMBER:
            clock.at = JANUARY
            if blocked == "pause":
                owner(g, "POST", "/pause")
            return 404, {"error": {"status": "NOT_FOUND"}}
        assert counts(g)["held_usd"] == pytest.approx(8192 * 0.75 / 1e6)
        return fake.embed(body)

    cloud.embed = fallback
    status, _, _ = ask(g, EMBED)
    assert status == (200 if blocked == "none" else 429)
    eu, worldwide = sorted(lines(g), key=lambda x: x["at"])
    assert eu["location"] == "eu" and eu["usd"] == 0 and eu["status"] == 404
    assert worldwide["location"] == "global" and worldwide["at"] == JANUARY.isoformat()
    if blocked == "none":
        assert worldwide["usd"] == pytest.approx(worldwide["input"] * 0.75 / 1e6)
        assert counts(g)["spent_usd"] == pytest.approx(worldwide["usd"])
    else:
        assert len(cloud.asked) == 1 and counts(g)["spent_usd"] == 0


@pytest.mark.parametrize("existing", [False, True])
def test_pause_after_snapshot_wins_before_admission_even_without_a_spending_conflict(cloud, monkeypatch, existing):
    g = gateway()
    if existing:
        g.store.put(serve.CONTROL, {"paused": False, "preserved": True})
    commit, observed = g.store.commit, []

    def pause_during_commit(writes):
        if any("/holds/" in w.get("update", {}).get("name", "") for w in writes):
            observed.append(writes)
            if len(observed) == 1:
                owner(gateway(), "POST", "/pause")
        return commit(writes)

    monkeypatch.setattr(g.store, "commit", pause_during_commit)
    assert ask(g, DECIDE)[0] == 429 and not cloud.asked
    [line] = lines(g)
    assert line["refused"] == "paused" and len(observed) == 1
    assert g.store.read(serve.CONTROL)["paused"] and counts(g)["held_usd"] == 0
    owner(g, "POST", "/resume")
    assert ask(g, DECIDE)[0] == 200 and g.store.read(serve.CONTROL).get("preserved", False) == existing


@pytest.mark.parametrize("fields", [{}, {"held": 0}, {"spent": 0}, {"held": True, "spent": 0},
                                    {"held": 0, "spent": 0.5}, {"held": 1, "spent": 10 * serve.UNITS}])
def test_existing_pilot_needs_two_complete_counts(cloud, fields):
    g = gateway()
    g.store.commit([g.store.write(serve.PILOT, fields)])
    with pytest.raises(serve.StoreError):
        counts(g)
    with pytest.raises(serve.StoreError):
        ask(g, DECIDE)
    assert not cloud.asked


@pytest.mark.parametrize("status", [201, 204, 206, 302])
def test_unexpected_status_never_releases_the_hold_as_a_free_rejection(cloud, status):
    g = gateway()
    cloud.model = lambda body: (status, b"" if status == 204 else fake.answer(body)[1])
    assert ask(g, GENERATE)[0] == 502
    assert counts(g)["spent_usd"] == pytest.approx(WORST[GENERATE]) and lines(g)[0]["unknown"]


@pytest.mark.parametrize("bill", [
    {"promptTokenCount": 1000, "totalTokenCount": 1000},
    {"promptTokenCount": 1000, "totalTokenCount": 1700, "candidatesTokenCount": 10, "thoughtsTokenCount": 50},
    {"promptTokenCount": 1000, "totalTokenCount": 1010, "thoughtsTokenCount": 10},
])
def test_generation_receipt_and_visible_answer_must_agree(cloud, bill):
    g = gateway()
    cloud.model = lambda req: (200, fake.answer(req)[1] | {"usageMetadata": bill})
    assert ask(g, GENERATE)[0] == 502
    assert counts(g)["spent_usd"] == pytest.approx(WORST[GENERATE]) and lines(g)[0]["unknown"]


@pytest.mark.parametrize("with_usage", [True, False])
@pytest.mark.parametrize("answers", [{}, {"answers": {}}])
def test_safety_block_is_sanitized_nonretryable_and_accounted_for(cloud, with_usage, answers):
    g = gateway()
    data: dict = {"prompt_feedback": {"block_reason": "safety", "block_reason_message": "PRIVATE"}} | answers
    if with_usage:
        data["usage"] = {"total_input_tokens": 13, "total_output_tokens": 0, "total_tokens": 13}
    cloud.decide = lambda req: (200, data)
    status, headers, body = ask(g, DECIDE)
    assert status == 422 and "Retry-After" not in headers
    assert b"PRIVATE" not in body and "PRIVATE" not in str(cloud.docs)
    assert counts(g)["spent_usd"] == pytest.approx(13 * 0.11 / 1e6 if with_usage else WORST[DECIDE])


def test_documented_unavailability_and_unknown_timeouts_have_different_bills(cloud):
    g = gateway()
    req = ASK[GENERATE] | {"generationConfig": CONFIG | {"maxOutputTokens": 65536}}
    cloud.model = lambda body: (503, {"error": {"code": 503, "status": "UNAVAILABLE"}})
    for _ in range(6):
        assert ask(g, GENERATE, req)[0] == 503
    assert counts(g)["spent_usd"] == counts(g)["held_usd"] == 0
    cloud.model = lambda body: (504, {"error": {"code": 504, "status": "DEADLINE_EXCEEDED"}})
    assert ask(g, GENERATE, req)[0] == 504
    assert counts(g)["spent_usd"] == pytest.approx((983040 * 1.65 + 65536 * 8.25) / 1e6)
    legacy = req | {"generationConfig": {"maxOutputTokens": 65536}}
    assert ask(g, GENERATE, legacy, AUTH)[0] == 504
    assert len([line for line in lines(g) if line["usd"]]) == 2


def test_legacy_generation_still_returns_a_success_with_no_bill_and_keeps_the_hold_spent(cloud):
    g = gateway()
    req = ASK[GENERATE] | {"generationConfig": {"maxOutputTokens": 100}}
    answer = {"candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}]}
    cloud.model = lambda body: (200, answer)
    status, _, body = ask(g, GENERATE, req, AUTH)
    assert status == 200 and json.loads(body) == answer
    [line] = lines(g)
    assert line["unknown"] and line["usd"] > 0 and counts(g)["spent_usd"] == 0


@pytest.mark.parametrize("lapse", [True, False])
def test_the_daily_warning_counts_uncertain_charges_and_lapses_once(cloud, lapse):
    g = gateway()
    g.store.put(g.periods(NOW)[0], {"spent_usd": 35.0})

    def fail(body):
        if lapse:
            raise Stopped
        return 504, {"error": {"status": "DEADLINE_EXCEEDED"}}

    cloud.model = fail
    req = ASK[GENERATE] | {"generationConfig": CONFIG | {"maxOutputTokens": 65536}}
    if lapse:
        with pytest.raises(Stopped):
            ask(g, GENERATE, req)
        g = gateway(NOW + timedelta(minutes=31))
    else:
        assert ask(g, GENERATE, req)[0] == 504
    assert counts(g)["spent_usd"] > 1 and counts(g)["held_usd"] == 0
    assert cloud.told == [{"level": "day-80", "gateway": "ai-gateway"}]


@pytest.mark.parametrize("key", ["K1:K2", "Å", "k" * 65, "k\n", "", "k k"])
def test_google_question_key_limits_are_checked_in_gateway_and_fake(cloud, key):
    req = ROW | {"questions": {key: "Is there work?"}}
    assert ask(gateway(), DECIDE, req)[0] == 400 and not cloud.issued
    assert fake.decide({"model": serve.DECISION, "input": "text",
                        "questions": {key: {"type": "noul", "instructions": "q"}}})[0] == 400


def test_question_ids_and_generate_content_enums_at_the_boundaries(cloud):
    g = gateway()
    assert ask(g, DECIDE, ROW | {"questions": {"a": "x", "k1-_" * 16: "y"}})[0] == 200
    for model in ("gemini-4-neon", "gemini-4-hydrogen", "gemini-4-carbon", "gemini-3.8-flash"):
        for level in ("minimal", "", "invalid", "low", "MEDIUM", "high", "xhigh"):
            gen = CONFIG | {"thinkingConfig": {"thinkingLevel": level}}
            status, _, _ = ask(g, "/generate/" + model, ASK[GENERATE] | {"generationConfig": gen})
            if level in ("low", "MEDIUM", "high") or (
                    level == "xhigh" and model in ("gemini-4-neon", "gemini-4-hydrogen")):
                assert status == 200
                assert cloud.asked[-1]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == level.upper()
            else:
                assert status == 400


def test_conflicting_experiment_headers_cannot_opt_in_or_out_over_http(cloud):
    with program(cloud, ENV) as (port, _):
        for first, last in (("bad", serve.EXPERIMENT), (serve.EXPERIMENT, "bad")):
            headers = AUTH | {"X-Experiment": first, "x-experiment": last}
            assert over_http(port, "POST", EMBED, json.dumps(ROW).encode(), headers)[0] == 400
    assert not cloud.asked and not cloud.issued


def test_a_damaged_counter_during_settlement_cannot_start_a_new_pilot(cloud):
    g = gateway()

    def damage(body):
        g.store.commit([g.store.write(serve.PILOT, {"held": round(WORST[DECIDE] * serve.UNITS)})])
        return fake.decide(body)

    seed(g, 9)
    cloud.decide = damage
    assert ask(g, DECIDE)[0] == 200
    assert not lines(g) and len(g.store.query("holds", "GREATER_THAN_OR_EQUAL", "")) == 1
    with pytest.raises(serve.StoreError):
        ask(gateway(), EMBED)
    assert len(cloud.asked) == 1
    for doc in g.periods(NOW):
        assert g.store.read(doc)["held_usd"] == pytest.approx(WORST[DECIDE])


@pytest.mark.parametrize("damage", [{"spent_usd": -10}, {"held_usd": -10}, {"spent_usd": False},
                                     {"held_usd": "NaN"}, {"raised": "no"}])
def test_bad_period_fields_cannot_make_extra_room(cloud, damage):
    g = gateway()
    for doc in g.periods(NOW):
        g.store.put(doc, damage)
        with pytest.raises(serve.StoreError):
            ask(g, EMBED)
        g.store.commit([g.store.remove(doc)])
    assert not cloud.asked


def test_legacy_media_cannot_take_room_needed_by_a_simultaneous_pilot_request(cloud):
    g = gateway()
    day, month = g.periods(NOW)
    for doc, limit in ((day, 45), (month, 450)):
        g.store.put(doc, {"spent_usd": limit - WORST[EMBED] - (1000 * 1.65 + 100 * 8.25) / 1e6 - 0.00001})
    sha = "a" * 64
    cloud.objects[f"{BUCKET}/{sha}"] = b"picture"
    cloud.tokens = lambda body: 1000
    req = {"contents": [{"role": "user", "parts": [{"inline_data": {"mime_type": "image/png", "sha256": sha}}]}],
           "generationConfig": {"maxOutputTokens": 100}}

    def while_held(body):
        assert counts(g)["held_usd"] == pytest.approx(WORST[EMBED])
        assert ask(gateway(), GENERATE, req, AUTH)[1]["X-AI-Gateway"] == "refused"
        return fake.embed(body)

    cloud.embed = while_held
    assert ask(g, EMBED)[0] == 200 and len(cloud.asked) == 1
    assert g.store.read(day)["spent_usd"] < 45 and g.store.read(month)["spent_usd"] < 450


@pytest.mark.parametrize(("location", "rate"), [("eu", 1.65), ("global", 1.5)])
def test_published_cache_write_boundary_reserves_and_charges_a_bound_without_repricing(cloud, location, rate):
    clock = Clock(datetime(2027, 1, 11, 22, 59, 59, tzinfo=UTC))
    g = serve.Gateway(ENV | {"VERTEX_LOCATION": location}, clock)
    held = []

    def during(req):
        held.append(counts(g)["held_usd"])
        return fake.answer(req)

    cloud.model = during
    assert ask(g, GENERATE)[0] == 200
    before = counts(g)["spent_usd"]
    clock.at += timedelta(seconds=2)
    assert ask(g, GENERATE)[0] == 200
    old, new = sorted(lines(g), key=lambda x: x["at"])
    assert old["usd"] == pytest.approx(before) and "cache_bound" not in old
    assert new["cache_bound"] and new["price_date"] == "2027-01-12"
    assert held == pytest.approx([((1048576 - 32768) * factor + 32768 * 5) * rate / 1e6 for factor in (1, 1.25)])
    assert new["usd"] - before == pytest.approx(new["input"] * rate * 0.25 / 1e6)
    assert counts(g)["spent_usd"] == pytest.approx(before + new["usd"])


def test_fake_rejects_bad_provider_enums_and_cannot_continue_a_short_answer(cloud):
    cloud.model = fake.in_two(fake.answer)
    path = EU + "/publishers/google/models/"
    for model, level in (("gemini-4-hydrogen", "low"), ("gemini-4-carbon", "XHIGH"), ("gemini-4-neon", "MINIMAL")):
        req = ASK[GENERATE] | {"generationConfig": CONFIG | {"thinkingConfig": {"thinkingLevel": level}}}
        assert cloud.handle("POST", path + model + ":generateContent", json.dumps(req).encode())[0] == 400
    status, _, body = ask(gateway(), GENERATE)
    assert status == 200
    [candidate] = json.loads(body)["candidates"]
    assert candidate["finishReason"] == "STOP" and "continuationToken" not in candidate
    assert json.loads(candidate["content"]["parts"][0]["text"]) == {"rows": []}


def test_explicit_short_timeout_is_free_but_a_lost_connection_has_no_receipt(cloud):
    g = gateway()
    req = ASK[GENERATE] | {"generationConfig": CONFIG | {"maxOutputTokens": 4096}}
    cloud.model = lambda body: (504, {"error": {"status": "DEADLINE_EXCEEDED"}})
    assert ask(g, GENERATE, req)[0] == 504
    assert counts(g)["spent_usd"] == 0

    def lost(body):
        raise ConnectionResetError

    cloud.model = lost
    assert ask(g, GENERATE, req)[0] == 502
    assert counts(g)["spent_usd"] == pytest.approx(((1048576 - 4096) * 1.65 + 4096 * 8.25) / 1e6)


def test_deleting_the_pilot_counter_does_not_restore_ten_dollars(cloud):
    g = gateway()
    assert ask(g, DECIDE)[0] == 200 and counts(g)["spent_usd"] > 0
    owner(g, "POST", "/pause")
    owner(g, "POST", "/resume")
    assert g.store.commit([g.store.remove(serve.PILOT)])
    with pytest.raises(serve.StoreError):
        counts(gateway())
    with pytest.raises(serve.StoreError):
        ask(gateway(), EMBED)
    assert len(cloud.asked) == 1


@pytest.mark.parametrize(("model", "limit"), [("gemini-4-neon", 65536), ("gemini-4-carbon", 32768),
                                              ("gemini-4-hydrogen", 65536)])
@pytest.mark.parametrize("over", ["segment", "context"])
def test_a_long_request_cannot_release_an_impossible_single_segment_receipt(cloud, model, limit, over):
    g = gateway()
    req = ASK[GENERATE] | {"generationConfig": CONFIG | {"maxOutputTokens": 131072}}
    prompt = 100 if over == "segment" else 1048576 - limit + 1
    answer = limit + 1 if over == "segment" else limit
    receipt = {"promptTokenCount": prompt, "candidatesTokenCount": answer, "totalTokenCount": prompt + answer}
    cloud.model = lambda body: (200, fake.answer(body)[1] | {"usageMetadata": receipt})
    assert ask(g, "/generate/" + model, req)[0] == 502
    [line] = lines(g)
    rate = {"gemini-4-neon": 3.3, "gemini-4-carbon": 4.4, "gemini-4-hydrogen": 1.65}[model]
    assert line["unknown"] and counts(g)["spent_usd"] == pytest.approx((1048576 - limit + limit * 5) * rate / 1e6)


@pytest.mark.parametrize("route,field", [
    (GENERATE, "promptTokensDetails"), (GENERATE, "candidatesTokensDetails"),
    (GENERATE, "cacheTokensDetails"), (GENERATE, "toolUsePromptTokensDetails"),
    (EMBED, "promptTokensDetails"), (DECIDE, "input_tokens_by_modality"),
])
def test_contradictory_modality_counts_keep_the_reservation(cloud, route, field):
    g = gateway()
    if route == DECIDE:
        def decision(req):
            status, data = fake.decide(req)
            data["usage"][field] = [{"modality": "text", "tokens": 90000}]
            return status, data
        cloud.decide = decision
    else:
        def answer(req):
            status, data = (fake.embed if route == EMBED else fake.answer)(req)
            data["usageMetadata"][field] = [{"modality": "TEXT", "tokenCount": 950000}]
            return status, data
        if route == EMBED:
            cloud.embed = answer
        else:
            cloud.model = answer
    assert ask(g, route)[0] == 502
    assert counts(g)["spent_usd"] == pytest.approx(WORST[route]) and lines(g)[0]["unknown"]


def test_modality_totals_can_include_several_parts_but_never_negative_or_boolean_counts():
    usage = {"promptTokenCount": 5, "totalTokenCount": 5, "cachedContentTokenCount": 2,
             "cacheTokensDetails": [{"modality": "TEXT", "tokenCount": 2}],
             "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 3}, {"modality": "IMAGE", "tokenCount": 2}]}
    assert serve.measured("gemini-4-hydrogen", {"usageMetadata": usage}, 100) == usage
    for bad in ([{"tokenCount": True}, {"tokenCount": 4}], [{"tokenCount": 6}, {"tokenCount": -1}], {}, None):
        with pytest.raises(ValueError):
            serve.measured("gemini-4-hydrogen", {"usageMetadata": usage | {"promptTokensDetails": bad}}, 100)
    bill = {"input_tokens_by_modality": [{"modality": "text", "tokens": 5}],
            "total_input_tokens": 5, "total_output_tokens": 0, "total_tokens": 5}
    assert serve.measured(serve.DECISION, {"usage": bill}, 0)["promptTokenCount"] == 5


@pytest.mark.parametrize("with_usage", [True, False])
def test_generation_prompt_block_stops_after_one_request(cloud, with_usage):
    g = gateway()
    data: dict = {"promptFeedback": {"blockReason": "MODEL_ARMOR", "blockReasonMessage": "PRIVATE"}}
    if with_usage:
        data["usageMetadata"] = {"promptTokenCount": 100, "totalTokenCount": 100}
    cloud.model = lambda body: (200, data)
    status, headers, body = ask(g, GENERATE)
    assert status == 422 and "Retry-After" not in headers and b"PRIVATE" not in body
    assert len(lines(g)) == 1 and counts(g)["spent_usd"] == pytest.approx(100 * 1.65 / 1e6 if with_usage
                                                                           else WORST[GENERATE])


@pytest.mark.parametrize("failure", ["html", "offline"])
def test_failed_warning_keeps_the_paid_answer_and_the_next_request_can_warn(cloud, monkeypatch, failure):
    g = gateway()
    day = g.periods(NOW)[0]
    g.store.put(day, {"spent_usd": 36.0})
    handle = cloud.handle

    def fail(method, url, body):
        if failure == "html" and cloud.asked and url.endswith("/" + day):
            return 503, b"<html>Unreachable</html>"
        if failure == "offline" and url.endswith("/dispatches"):
            raise ConnectionError
        return handle(method, url, body)

    with monkeypatch.context() as m:
        m.setattr(cloud, "handle", fail)
        assert ask(g, GENERATE)[0] == 200
    assert len(lines(g)) == 1 and counts(g)["held_usd"] == 0 and not cloud.told
    assert ask(gateway(), GENERATE)[0] == 200
    assert cloud.told == [{"level": "day-80", "gateway": "ai-gateway"}]


def long_request(**extra):
    return ASK[GENERATE] | {"generationConfig": CONFIG | {"maxOutputTokens": 131072}} | extra


def test_a_long_neon_file_fits_with_five_dollars_left_even_at_the_daily_limit(cloud):
    g = gateway()
    day, month = g.periods(NOW)
    for doc, amount in ((day, 40.0), (month, 445.0)):
        g.store.put(doc, {"spent_usd": amount})
    seed(g, 5)
    sha = "a" * 64
    cloud.objects[f"{BUCKET}/{sha}"] = b"picture"
    file = {"inline_data": {"mime_type": "image/png", "sha256": sha}}
    req = long_request(contents=[{"role": "user", "parts": [file]}])

    def full(body):
        assert counts(g)["held_usd"] == 4.325376
        for doc in day, month:
            assert g.store.read(doc)["held_usd"] == pytest.approx(4.325376)
        return 200, fake.answer(body)[1] | {"usageMetadata": {"promptTokenCount": 983040,
            "candidatesTokenCount": 65530, "thoughtsTokenCount": 6, "totalTokenCount": 1048576}}

    cloud.model = full
    assert ask(g, "/generate/gemini-4-neon", req)[0] == 200
    assert counts(g) == {"limit_usd": 10, "spent_usd": 9.325376, "held_usd": 0}
    assert g.store.read(day)["spent_usd"] == pytest.approx(44.325376)
    assert g.store.read(month)["spent_usd"] == pytest.approx(449.325376)


def test_four_long_hydrogen_forms_can_run_together_and_a_fifth_waits(cloud):
    ready, release = threading.Event(), threading.Event()

    def full(body):
        if len(cloud.asked) == 4:
            ready.set()
        assert release.wait(5)
        return 200, fake.answer(body)[1] | {"usageMetadata": {"promptTokenCount": 983040,
            "candidatesTokenCount": 1, "thoughtsTokenCount": 65535, "totalTokenCount": 1048576}}

    cloud.model = full
    g, req = gateway(), long_request()
    with ThreadPoolExecutor(4) as pool:
        calls = [pool.submit(ask, gateway(), GENERATE, req) for _ in range(4)]
        try:
            assert ready.wait(3)
            assert counts(g) == {"limit_usd": 10, "spent_usd": 0, "held_usd": 8.650752}
            status, headers, _ = ask(g, GENERATE, req)
            assert status == 429 and "Retry-After" in headers and "X-AI-Gateway" not in headers
        finally:
            release.set()
        assert all(call.result()[0] == 200 for call in calls)
    assert counts(g) == {"limit_usd": 10, "spent_usd": 8.650752, "held_usd": 0}
    assert ask(g, GENERATE, req)[1]["X-AI-Gateway"] == "refused" and len(cloud.asked) == 4


@pytest.mark.parametrize(("model", "segment", "rate", "worst"), [
    ("gemini-4-carbon", 32768, 4.4, 5.1904512),
    ("gemini-4-neon", 65536, 3.3, 4.325376),
    ("gemini-4-hydrogen", 65536, 1.65, 2.162688)])
@pytest.mark.parametrize("difference", [-1, 0, 1])
def test_maximum_continuation_receipt_to_the_last_token_and_budget_unit(cloud, model, segment, rate, worst, difference):
    g = gateway()
    route = "/generate/" + model
    req = long_request(continuationToken="earlier")
    seed(g, 10 - worst + 1 / serve.UNITS)
    assert ask(g, route, req)[1]["X-AI-Gateway"] == "refused" and not cloud.asked
    seed(g, 10 - worst)

    def edge(body):
        assert counts(g)["held_usd"] == worst
        usage = {"promptTokenCount": 1048576 - segment + difference, "candidatesTokenCount": segment,
                 "totalTokenCount": 1048576 + difference}
        return 200, fake.answer(body)[1] | {"usageMetadata": usage}

    cloud.model = edge
    assert ask(g, route, req)[0] == (502 if difference > 0 else 200)
    spent = 10 * serve.UNITS - (round(rate * 10000) if difference < 0 else 0)
    assert g.store.read(serve.PILOT) == {"held": 0, "spent": spent}
    assert bool(lines(g)[-1].get("unknown")) == (difference > 0)


@pytest.mark.parametrize("period", [0, 1])
@pytest.mark.parametrize("damage", ["deleted", "missing_spent", "missing_held", "text", "reset_spent", "reset_held"])
def test_damage_between_hold_and_receipt_cannot_recreate_or_debit_periods(cloud, period, damage):
    g = gateway()
    day, month = g.periods(NOW)
    broken, other = (day, month) if not period else (month, day)
    g.store.put(broken, {"spent_usd": 20.0})
    saved = {}

    def corrupt(body):
        saved.update(g.store.read(broken))
        if damage == "deleted":
            g.store.drop(broken)
        elif damage.startswith("missing"):
            field = damage.removeprefix("missing_") + "_usd"
            g.store.commit([g.store.write(broken, {k: v for k, v in saved.items() if k != field})])
        elif damage == "text":
            g.store.put(broken, {"spent_usd": "damaged"})
        else:
            g.store.put(broken, {damage.removeprefix("reset_") + "_usd": 0.0})
        return fake.embed(body)

    cloud.embed = corrupt
    assert ask(g, EMBED)[0] == 200
    assert not lines(g) and counts(g) == {"spent_usd": 0, "held_usd": WORST[EMBED], "limit_usd": 10}
    assert g.store.read(other)["held_usd"] == pytest.approx(WORST[EMBED])
    damaged = g.store.read(broken)
    with pytest.raises(serve.StoreError):
        ask(gateway(), DECIDE)
    later = gateway(NOW + timedelta(minutes=31))
    assert counts(later)["held_usd"] == WORST[EMBED] and g.store.read(broken) == damaged
    assert not lines(g) and len(cloud.asked) == 1
    g.store.put(broken, saved)
    assert counts(later) == {"spent_usd": WORST[EMBED], "held_usd": 0, "limit_usd": 10}
    assert g.store.read(broken)["spent_usd"] == pytest.approx(20 + WORST[EMBED])
    assert len(lines(g)) == 1 and lines(g)[0]["lapsed"]


@pytest.mark.parametrize("route", ASK)
@pytest.mark.parametrize("known", [True, False])
def test_invalid_pilot_success_is_sanitized_and_reports_only_verified_usage(cloud, route, known):
    g = gateway()
    expected: dict = {"error": "invalid"}
    if route == GENERATE:
        reply = {"candidates": [{"finishReason": "CONTINUATION", "content": {"parts": [{"text": "PRIVATE"}]}}],
                 "usageMetadata": {"promptTokenCount": 100, "cachedContentTokenCount": 75, "thoughtsTokenCount": 17,
                                   "candidatesTokenCount": 5, "totalTokenCount": 122}}
        tokens = {"prompt": 100, "cached": 75, "output": 22, "thoughts": 17}
        usd = (25 * 1.65 + 75 * 0.0825 + 22 * 8.25) / 1e6
    elif route == DECIDE:
        # Only one answer to two questions, the integration review's failure.
        reply = {"answers": {"a": {"type": "noul", "noul": 1.0, "detail": "PRIVATE"}},
                 "usage": {"total_input_tokens": 100, "total_output_tokens": 0, "total_tokens": 100}}
        tokens = {"prompt": 100, "cached": 0, "output": 0, "thoughts": 0}
        usd = 100 * 0.11 / 1e6
    else:
        reply = {"embedding": {"values": ["PRIVATE"]}, "usageMetadata": {"promptTokenCount": 100,
                                                                         "totalTokenCount": 100}}
        tokens = {"prompt": 100, "cached": 0, "output": 0, "thoughts": 0}
        usd = 100 * 0.2 / 1e6
    if known:
        expected["usage"] = tokens
    else:
        reply.pop("usage" if route == DECIDE else "usageMetadata")
    cloud.model = cloud.decide = cloud.embed = lambda req: (200, reply)
    status, headers, body = ask(g, route)
    assert status == 502 and headers["X-AI-Gateway"] == "invalid" and "Retry-After" not in headers
    assert headers["Content-Type"] == "application/json" and headers["Cache-Control"] == "no-store"
    assert json.loads(body) == expected
    assert b"PRIVATE" not in body and "PRIVATE" not in str(cloud.docs)
    assert counts(g)["spent_usd"] == pytest.approx(usd if known else WORST[route])
    assert len(cloud.asked) == len(lines(g)) == 1
    assert "X-AI-Gateway" not in ask(g, route, headers=AUTH)[1]


def test_only_provider_success_can_be_a_structured_invalid_reply(cloud):
    g = gateway()
    for code in (204, 206, 400, 403, 429, 500, 502, 503, 504):
        cloud.decide = lambda req, code=code: (code, {"error": "invalid"})
        assert "X-AI-Gateway" not in ask(g, DECIDE)[1]

    def lost(body):
        raise TimeoutError

    cloud.decide = lost
    assert "X-AI-Gateway" not in ask(g, DECIDE)[1]
    cloud.decide = lambda req: (200, b"PRIVATE")
    status, headers, body = ask(g, DECIDE)
    assert status == 502 and headers["X-AI-Gateway"] == "invalid" and json.loads(body) == {"error": "invalid"}


def test_invalid_decisions_reach_the_reader_over_http_with_billed_prompt_only(cloud):
    usage = {"total_input_tokens": 13, "total_output_tokens": 0, "total_tokens": 13}
    cloud.decide = lambda req: (200, {"answers": {}, "detail": "PRIVATE", "usage": usage})
    with program(cloud, ENV) as (port, log):
        status, headers, raw = over_http(port, "POST", DECIDE, json.dumps(ASK[DECIDE]).encode(), PILOT)
        assert status == 502 and headers["X-AI-Gateway"] == "invalid"
        assert json.loads(raw) == {"error": "invalid", "usage": {"prompt": 13, "cached": 0, "output": 0, "thoughts": 0}}
    assert "PRIVATE" not in str(log)


def test_pilot_candidate_block_is_terminal_even_with_no_receipt(cloud):
    g = gateway()
    cloud.model = lambda body: (200, {"candidates": [{"finishReason": "SAFETY", "finishMessage": "PRIVATE"}]})
    status, headers, body = ask(g, GENERATE)
    assert status == 422 and "X-AI-Gateway" not in headers and b"PRIVATE" not in body
    assert counts(g)["spent_usd"] == WORST[GENERATE]


def test_a_malformed_complete_json_answer_keeps_the_receipt_private_except_counts(cloud):
    g = gateway()
    cloud.model = lambda body: (200, fake.answer(body)[1] | {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"PRIVATE":'}]}}]})
    status, headers, raw = ask(g, GENERATE)
    assert status == 502 and headers["X-AI-Gateway"] == "invalid" and b"PRIVATE" not in raw
    assert json.loads(raw)["usage"]["output"] == 440
    assert 0 < counts(g)["spent_usd"] < 0.01


def test_a_reset_during_another_settlement_cannot_erase_the_newer_spend(cloud):
    g = gateway()
    day, _ = g.periods(NOW)

    def corrupt(body):
        assert ask(gateway(), EMBED)[0] == 200
        assert g.store.read(day)["spent_usd"] > 0
        # The older hold was taken with zero spent, so its original spend alone cannot detect this.
        g.store.put(day, {"spent_usd": 0.0})
        return fake.decide(body)

    cloud.decide = corrupt
    assert ask(g, DECIDE)[0] == 200
    assert counts(g)["held_usd"] == WORST[DECIDE] and len(lines(g)) == 1
    with pytest.raises(serve.StoreError):
        ask(gateway(), EMBED)
    assert len(cloud.asked) == 2


def test_a_pre_upgrade_usd_hold_without_a_spent_field_can_lapse_with_a_new_charge(cloud):
    g = gateway()
    day, month = g.periods(NOW)
    for doc in day, month:
        g.store.put(doc, {"held_usd": 1.0})
    g.store.put("holds/earlier", {"at": NOW.isoformat(), "model": "gemini-4-neon", "usd": 1.0,
                                  "day": day, "month": month, "step": "old"})
    assert ask(g, EMBED)[0] == 200
    paid = counts(g)["spent_usd"]
    assert paid > 0
    later = gateway(NOW + timedelta(minutes=31))
    assert counts(later)["spent_usd"] == paid  # only the embedding opted in
    assert len(lines(later)) == 2
    for doc in day, month:
        fields = g.store.read(doc)
        assert fields["held_usd"] == pytest.approx(0)
        assert fields["spent_usd"] == pytest.approx(1 + paid)
        assert fields["booked_units"] == round((1 + paid) * serve.UNITS)


def test_a_lost_settlement_reply_cannot_rebill_a_completed_request(cloud, monkeypatch):
    g = gateway()
    handle = cloud.handle

    def lost(method, url, body):
        result = handle(method, url, body)
        if url.endswith(":commit") and b"/lines/" in body:
            raise ConnectionResetError
        return result

    monkeypatch.setattr(cloud, "handle", lost)
    assert ask(g, DECIDE)[0] == 200
    later = gateway(NOW + timedelta(minutes=31))
    assert len(lines(g)) == len(cloud.asked) == 1 and counts(later)["held_usd"] == 0
    assert counts(later)["spent_usd"] == pytest.approx(lines(g)[0]["usd"])


def test_counted_legacy_text_rejects_bad_estimates_and_records_the_whole_valid_bill(cloud, monkeypatch):
    g = gateway()
    legacy = ASK[GENERATE] | {"generationConfig": {"maxOutputTokens": 100}}
    handle = cloud.handle

    def inconsistent(method, url, body):
        if url.endswith(":countTokens"):
            return 200, {"totalTokens": 1000, "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 1100}]}
        return handle(method, url, body)

    with monkeypatch.context() as m:
        m.setattr(cloud, "handle", inconsistent)
        assert ask(g, GENERATE, legacy, AUTH)[0] == 502 and not cloud.asked
    cloud.tokens = lambda body: 1000
    receipt = {"promptTokenCount": 1100, "candidatesTokenCount": 100, "totalTokenCount": 1200}
    cloud.model = lambda body: (200, fake.answer(body)[1] | {"usageMetadata": receipt})
    assert ask(g, GENERATE, legacy, AUTH)[0] == 200
    [line] = lines(g)
    assert line["over_hold"] and line["usd"] == pytest.approx((1100 * 1.65 + 100 * 8.25) / 1e6)
    assert counts(g)["spent_usd"] == 0
    cloud.tokens = lambda body: pytest.fail("the experiment must never rely on countTokens")
    assert ask(g, GENERATE, legacy)[0] == 200
    assert counts(g)["spent_usd"] == pytest.approx(line["usd"]) and "over_hold" not in lines(g)[-1]


@pytest.mark.parametrize(("at", "maximum"), [(NOW, 2.162688), (datetime(2027, 1, 12, tzinfo=UTC), 2.568192)])
def test_four_forms_fit_at_december_rates_but_january_must_use_the_cache_write_bound(cloud, at, maximum):
    g = gateway(at)
    seed(g, 3 * maximum)
    status, _, _ = ask(g, GENERATE, long_request())
    assert status == (200 if at == NOW else 429)
    assert len(cloud.asked) == int(at == NOW)


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e500"])
def test_a_nonfinite_json_number_is_a_metered_invalid_answer(cloud, literal):
    g = gateway()
    content = {"parts": [{"text": '{"rows":[{"page":' + literal + '}]}'}]}
    cloud.model = lambda body: (200, fake.answer(body)[1] | {
        "candidates": [{"finishReason": "STOP", "content": content}]})
    status, headers, raw = ask(g, GENERATE)
    assert status == 502 and headers["X-AI-Gateway"] == "invalid"
    assert json.loads(raw)["usage"]["output"] == 440 and b"rows" not in raw
    assert 0 < counts(g)["spent_usd"] < 0.01


@pytest.mark.parametrize("kind", ["TEXT", "IMAGE", "AUDIO"])
def test_each_cached_modality_is_part_of_the_prompt_even_with_repeated_entries(cloud, kind):
    g = gateway()
    bill = {"promptTokenCount": 950000, "cachedContentTokenCount": 940000, "candidatesTokenCount": 1,
            "totalTokenCount": 950001,
            "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 100},
                                    {"modality": "IMAGE", "tokenCount": 500000},
                                    {"modality": "IMAGE", "tokenCount": 449900}],
            "cacheTokensDetails": [{"modality": kind, "tokenCount": 500000},
                                   {"modality": kind, "tokenCount": 440000}]}
    cloud.model = lambda req: (200, fake.answer(req)[1] | {"usageMetadata": bill})
    status, headers, raw = ask(g, GENERATE)
    if kind == "IMAGE":
        assert status == 200 and counts(g)["spent_usd"] == pytest.approx((10000 * 1.65 + 940000 * .0825 + 8.25) / 1e6)
    else:
        assert status == 502 and headers["X-AI-Gateway"] == "invalid" and json.loads(raw) == {"error": "invalid"}
        assert counts(g)["spent_usd"] == pytest.approx(WORST[GENERATE]) and lines(g)[0]["unknown"]


@pytest.mark.parametrize("with_usage", [True, False])
def test_model_armor_response_block_never_asks_the_reader_to_retry(cloud, with_usage):
    g = gateway()
    data: dict = {"candidates": [{"finishReason": "MODEL_ARMOR", "finishMessage": "PRIVATE"}]}
    if with_usage:
        data["usageMetadata"] = {"promptTokenCount": 100, "totalTokenCount": 100}
    cloud.model = lambda body: (200, data)
    status, headers, raw = ask(g, GENERATE)
    assert status == 422 and "X-AI-Gateway" not in headers and b"PRIVATE" not in raw
    assert counts(g)["spent_usd"] == pytest.approx(100 * 1.65 / 1e6 if with_usage else WORST[GENERATE])


@pytest.mark.parametrize("thoughts", [0, 100])
def test_a_continuation_can_just_think_but_must_make_progress(cloud, thoughts):
    g = gateway()
    data = {"candidates": [{"finishReason": "CONTINUATION", "continuationToken": "PRIVATE"}],
            "usageMetadata": {"promptTokenCount": 10, "totalTokenCount": 10 + thoughts, "thoughtsTokenCount": thoughts}}
    cloud.model = lambda body: (200, data)
    status, headers, raw = ask(g, GENERATE)
    if thoughts:
        assert status == 200 and json.loads(raw) == data
    else:
        assert status == 502 and headers["X-AI-Gateway"] == "invalid" and b"PRIVATE" not in raw
        assert json.loads(raw)["usage"]["prompt"] == 10
    assert counts(g)["spent_usd"] == pytest.approx((10 * 1.65 + thoughts * 8.25) / 1e6)


def old_reservation(g, amount=1.0):
    """The pre-pilot main writer only increments USD, writes a hold and later replaces it with a line."""
    day, month = g.periods(NOW)
    line = {"model": "gemini-4-neon", "at": NOW.isoformat(), "step": "old"}
    writes = [g.store.bump(doc, {"held_usd": amount}, g.store.snapshot(doc)[1]) for doc in (day, month)]
    assert g.store.commit([*writes, g.store.write("holds/old", line | {"day": day, "month": month, "usd": amount})])

    def release(cost):
        delta = {"held_usd": -amount, "spent_usd": cost}
        assert g.store.commit([g.store.remove("holds/old"), g.store.bump(day, delta), g.store.bump(month, delta),
                               g.store.write("lines/old", line | {"status": 200 if cost else 503, "usd": cost})])

    return release


@pytest.mark.parametrize("when", ["after", "during", "before", "rollback"])
@pytest.mark.parametrize("cost", [0.0, 0.125])
def test_old_main_can_finish_either_side_of_a_new_reservation_and_reupgrade(cloud, when, cost):
    g = gateway()
    if when != "before":
        assert ask(g, DECIDE)[0] == 200
    release = old_reservation(g)
    if when == "rollback":
        release(cost)
    elif when == "during":
        def overlapped(req):
            release(cost)
            return fake.embed(req)
        cloud.embed = overlapped
    assert ask(gateway(), EMBED)[0] == 200
    cloud.embed = fake.embed
    if when in ("after", "before"):
        release(cost)
    assert ask(gateway(), DECIDE)[0] == 200
    assert ask(gateway(NOW + timedelta(days=1)), EMBED)[0] == 200
    paid = sum(x["usd"] for x in lines(g) if "experiment" in x)
    assert counts(g) == {"spent_usd": pytest.approx(paid), "held_usd": 0, "limit_usd": 10}
    month = g.store.read(g.periods(NOW)[1])
    assert month["spent_usd"] == pytest.approx(paid + cost) and month["held_usd"] == pytest.approx(0)
    assert len(lines(g)) == len(cloud.asked) + 1 and not g.store.query("holds", "GREATER_THAN_OR_EQUAL", "")


@pytest.mark.parametrize("field", ["spent", "held"])
def test_a_numeric_pilot_reset_during_settlement_stops_spending_across_restarts(cloud, field):
    g = gateway()
    seed(g, 7)
    saved = {}

    def reset(body):
        saved.update(g.store.read(serve.PILOT))
        g.store.put(serve.PILOT, {field: 0})
        return fake.answer(body)

    cloud.model = reset
    assert ask(g, GENERATE)[0] == 200
    assert not lines(g) and len(cloud.asked) == 1
    for later in (gateway(), gateway(NOW + timedelta(days=40))):
        with pytest.raises(serve.StoreError):
            counts(later)
        with pytest.raises(serve.StoreError):
            ask(later, GENERATE)
    assert len(cloud.asked) == 1 and not lines(g)
    g.store.put(serve.PILOT, saved)
    assert counts(gateway(NOW + timedelta(minutes=31)))["spent_usd"] == 7 + WORST[GENERATE]
    assert len(lines(g)) == 1 and lines(g)[0]["lapsed"]


def test_a_later_pilot_settlement_cannot_hide_a_concurrent_numeric_reset(cloud):
    g = gateway()

    def older(body):
        assert ask(gateway(), EMBED)[0] == 200
        assert counts(g)["spent_usd"] > 0
        g.store.put(serve.PILOT, {"spent": 0})
        return fake.decide(body)

    cloud.decide = older
    assert ask(g, DECIDE)[0] == 200
    with pytest.raises(serve.StoreError):
        ask(gateway(), EMBED)
    assert len(lines(g)) == 1 and len(cloud.asked) == 2


@pytest.mark.parametrize("period", [0, 1])
@pytest.mark.parametrize("extra", [-1, 0, 1])
def test_period_boundary_after_a_full_segment_is_exact_to_one_unit(cloud, period, extra):
    g = gateway()
    doc = g.periods(NOW)[period]
    maximum = (45, 450)[period]
    g.store.put(doc, {"spent_usd": maximum - 2 * 2.162688 + extra / serve.UNITS})

    def full(body):
        return 200, fake.answer(body)[1] | {"usageMetadata": {
            "promptTokenCount": 983040, "candidatesTokenCount": 65536, "totalTokenCount": 1048576}}

    cloud.model = full
    assert ask(g, GENERATE, long_request())[0] == 200
    assert ask(g, GENERATE, long_request())[0] == (429 if extra > 0 else 200)
    assert len(cloud.asked) == (1 if extra > 0 else 2)
    assert round(g.store.read(doc)["spent_usd"] * serve.UNITS) <= maximum * serve.UNITS


@pytest.mark.parametrize("paused", [True, False])
def test_unreadable_firestore_refusal_acknowledgement_preserves_stop(cloud, monkeypatch, paused):
    g = gateway(DAY_LIMIT_USD="0")
    if paused:
        owner(g, "POST", "/pause")
    handle = cloud.handle

    def broken(method, url, body):
        if url.endswith(":commit") and b"/lines/" in body:
            return 503, b"<html>private error</html>"
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", broken)
    status, headers, body = ask(g, EMBED)
    assert status == 429 and headers["X-AI-Gateway"] == "refused" and "Retry-After" not in headers
    assert b"private" not in body and not cloud.asked


def test_migration_preserves_an_earlier_total_and_the_original_pilot_balance(cloud):
    g = gateway()
    day, month = g.periods(NOW)
    for doc in day, month:
        g.store.put(doc, {"spent_usd": 20.0, "held_usd": 0.0, "booked_units": 20 * serve.UNITS})
    g.store.put(serve.CONTROL, {"day": day, "month": month, "pilot_started": True})
    seed(g, 9.5)
    old_reservation(g)(0.25)
    assert ask(g, EMBED)[0] == 200
    [receipt] = [x for x in lines(g) if "experiment" in x]
    for doc in day, month:
        assert g.store.read(doc)["spent_floor_units"] == round((20.25 + receipt["usd"]) * serve.UNITS)
    assert counts(g)["spent_usd"] == pytest.approx(9.5 + receipt["usd"])
    assert ask(g, GENERATE)[1]["X-AI-Gateway"] == "refused" and len(cloud.asked) == 1


def test_a_previous_guard_with_a_shortfall_is_not_treated_as_an_old_release(cloud):
    g = gateway()
    day, _ = g.periods(NOW)
    g.store.put(day, {"spent_usd": 0, "held_usd": 0, "booked_units": 1})
    with pytest.raises(serve.StoreError):
        ask(g, EMBED)
    assert not cloud.asked


def test_an_old_release_between_a_balance_read_and_the_hold_query_is_rechecked(cloud, monkeypatch):
    g = gateway()
    assert ask(g, EMBED)[0] == 200
    release = old_reservation(g)
    query, checks = g.store.query, []

    def finish_before_query(collection, op, at):
        if collection == "holds" and op == "GREATER_THAN_OR_EQUAL":
            checks.append(at)
            if len(checks) == 1:
                release(0.25)
        return query(collection, op, at)

    monkeypatch.setattr(g.store, "query", finish_before_query)
    assert ask(g, DECIDE)[0] == 200
    assert checks and len(lines(g)) == 3
    for doc in g.periods(NOW):
        assert g.store.read(doc)["spent_usd"] == pytest.approx(counts(g)["spent_usd"] + 0.25)


def test_an_old_release_cannot_mask_the_loss_of_a_new_reservation(cloud):
    g = gateway()
    release = old_reservation(g)
    _, month = g.periods(NOW)

    def corrupt(body):
        release(0.125)
        g.store.put(month, {"held_usd": 0})
        return fake.embed(body)

    cloud.embed = corrupt
    assert ask(g, EMBED)[0] == 200
    assert counts(g)["held_usd"] == WORST[EMBED]
    with pytest.raises(serve.StoreError):
        ask(gateway(), DECIDE)
    assert len(cloud.asked) == len(lines(g)) == 1


def test_concurrent_pilot_settlement_between_control_and_counter_reads_is_not_damage(cloud, monkeypatch):
    g = gateway()
    assert ask(g, DECIDE)[0] == 200
    snapshot, seen = g.store.snapshot, []

    def interleave(doc):
        if doc == serve.PILOT and not seen:
            seen.append(doc)
            assert ask(gateway(), EMBED)[0] == 200
        return snapshot(doc)

    monkeypatch.setattr(g.store, "snapshot", interleave)
    assert ask(g, DECIDE)[0] == 200 and len(cloud.asked) == 3
    assert counts(g)["spent_usd"] == pytest.approx(sum(x["usd"] for x in lines(g)))


def test_pause_between_pilot_reads_and_settlement_survives_the_retry(cloud, monkeypatch):
    g = gateway()
    commit, attempts = g.store.commit, []

    def pause(writes):
        if any("/holds/" in w.get("delete", "") for w in writes):
            attempts.append(writes)
            if len(attempts) == 1:
                owner(gateway(), "POST", "/pause")
        return commit(writes)

    monkeypatch.setattr(g.store, "commit", pause)
    assert ask(g, EMBED)[0] == 200 and len(attempts) == 2
    assert counts(g)["held_usd"] == 0 and counts(g)["spent_usd"] > 0
    assert ask(gateway(), DECIDE)[1]["X-AI-Gateway"] == "refused" and len(cloud.asked) == 1


@pytest.mark.parametrize("extra", [0, 1])
def test_one_unit_extra_in_an_older_hold_only_requires_a_wait(cloud, extra):
    g = gateway()
    day, _ = g.periods(NOW)
    g.store.put(day, {"spent_usd": 45 - 1 - WORST[EMBED]})
    release = old_reservation(g, 1 + extra / serve.UNITS)
    status, headers, _ = ask(g, EMBED)
    if extra:
        assert status == 429 and "Retry-After" in headers and "X-AI-Gateway" not in headers and not cloud.asked
    else:
        assert status == 200
    release(0.0)
    assert ask(gateway(), EMBED)[0] == 200


def test_managed_gateway_denies_unscoped_files_and_model_requests_before_storage_or_billing(cloud):
    g = gateway(FILES_BUCKET="p-staging", K_SERVICE="ai-gateway-dev")
    raw = b"%PDF-1.7 private"
    digest = hashlib.sha256(raw).hexdigest()
    cloud.objects[f"p-staging/{digest}"] = raw
    headers = AUTH | {"X-Run": "someone/else", "X-Firm": "forged", "X-Step": "read"}
    for method, data in [("GET", b""), ("PUT", raw), ("POST", json.dumps({"pieces": [digest]}).encode())]:
        assert g.handle(method, "/files/" + digest, headers, given(data))[0] == 403
    part = {"inline_data": {"mime_type": "application/pdf", "sha256": digest}}
    for parts in ([part], [ROW]):
        body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": CONFIG}
        assert ask(g, GENERATE, body, headers)[0] == 403
    for route in (DECIDE, EMBED):
        assert ask(g, route, headers=headers)[0] == 403
    assert cloud.objects == {f"p-staging/{digest}": raw} and not cloud.asked and not cloud.docs
