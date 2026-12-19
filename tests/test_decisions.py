"""Invented obligations and a recording stand-in for the reader's ask callback."""
import json
import math
import sys
from collections import Counter
from concurrent.futures import CancelledError
from copy import deepcopy
from pathlib import Path
from threading import Event, Lock, Thread
from time import perf_counter

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.decisions import Advisor, advise, advise_fast, fast_pairs


def demands(n):
    return [{"id": f"K{i}", "text": f"Montera armatur i rum {i}", "cat": "arbete", "refs": []}
            for i in range(1, n + 1)]


class Reader:
    def __init__(self, vectors=None, scores=None):
        self.vectors = vectors or {}
        self.scores = scores or {}
        self.calls = {}
        self.lock = Lock()

    def ask(self, step, model, body):
        with self.lock:
            assert step not in self.calls
            self.calls[step] = body
        if step.startswith("embed-"):
            assert model == "gemini-embedding-2"
            assert set(body) == {"text"}
            return {"vector": self.vectors.get(body["text"], [1, 0])}
        assert model == "gemini-decision-2"
        assert set(body) == {"text", "questions"}
        # A reply need not preserve request order.
        return {"probabilities": {k: self.scores.get(k, 0.1) for k in reversed(body["questions"])}}

    def questions(self, kind):
        return [key for step, body in self.calls.items() if step.startswith(f"decision-{kind}-")
                for key in body["questions"]]


@pytest.mark.parametrize("run", [advise, advise_fast])
def test_price_disagreements_and_possible_duplicates_are_advice_only(capsys, run):
    rows = demands(4)
    rows[0]["refs"] = [{"d": "D3", "p": 2, "line": 3, "endLine": 4, "q": "Två armaturer i taket"}]
    rows[1].update(cat="material", text="Leverera två armaturer")
    rows[2].update(cat="villkor", text="Utför slutprov före överlämning")
    rows[3].update(cat="ritningsnot", text="Beteckning för väggarmatur")
    original = deepcopy(rows)
    reader = Reader(scores={"K1": 0, "K2": 1, "K3": 0.91, "K4": 0.5,
                            "K1_K2": 1, "K2_K3": 0.81, "K1_K3": 0.01})
    advice = run(rows, reader.ask)
    assert rows == original
    assert advice == {
        "priceProbability": {"K1": 0, "K2": 1, "K3": 0.91, "K4": 0.5},
        "priceReview": ["K1", "K3", "K4"],
        "possibleDuplicates": [["K1", "K2", 1], ["K2", "K3", 0.81]],
        "sharedSource": [], "neighbourPairs": 6, "pairsChecked": 6,
    }
    assert json.loads(json.dumps(advice)) == advice
    assert "armatur" not in json.dumps(advice) and "D3" not in json.dumps(advice)
    assert capsys.readouterr() == ("", "")
    expected = {"decision-price-001", "decision-pair-001"}
    if run is advise:
        expected.update({"embed-0001", "embed-0002", "embed-0003", "embed-0004"})
    assert set(reader.calls) == expected
    for kind in ("price", "pair"):
        body = reader.calls[f"decision-{kind}-001"]
        assert json.loads(body["text"]) == {r["id"]: {"text": r["text"], "refs": r["refs"]} for r in rows}
        for key, wording in body["questions"].items():
            assert wording.endswith("?")
            assert all(k in wording.split() for k in key.split("_"))
            assert ("prissätta" if kind == "price" else "samma åtagande") in wording


def test_cosine_keeps_three_neighbours_and_shared_occurrences_outside_them():
    rows = demands(8)
    # A dot product without normalisation would prefer the much longer vectors
    # even across the two directions. Within each set every row has three peers.
    vectors = {r["text"]: ([1, 0] if i < 4 else [100, 100]) for i, r in enumerate(rows)}
    ref = {"d": "D1", "p": 2, "line": 7, "endLine": 8, "q": "Uttag för belysning"}
    rows[0]["refs"] = [ref, ref, {"d": "D3", "p": 4}]
    rows[4]["refs"] = [ref, {**ref, "label": "Samma källa"}]
    rows[5]["refs"] = [{**ref, "line": 6}, {**ref, "endLine": 9}]
    rows[6]["refs"] = [{**ref, "q": "Uttag för belysning 2"}, {**ref, "p": 1}]
    rows[7]["refs"] = [{**ref, "d": "D2"}, {"d": "D3", "p": 4}]
    reader = Reader(vectors)
    advice = advise(rows, reader.ask)
    assert advice["sharedSource"] == [["K1", "K5"]]
    assert advice["possibleDuplicates"] == []  # the same quote can support different work
    assert advice["neighbourPairs"] == 12 and advice["pairsChecked"] == 13
    expected = [f"K{i}_K{j}" for start in (1, 5) for i in range(start, start + 4) for j in range(i + 1, start + 4)]
    assert sorted(reader.questions("pair")) == sorted([*expected, "K1_K5"])


@pytest.mark.parametrize("run", [advise, advise_fast])
def test_same_text_shares_one_vector_but_keeps_all_rows_and_one_way_neighbours(run):
    rows = demands(6)
    for row in rows:
        row["text"] = "Dra kabel"
        row["refs"] = [{"d": "D1", "p": 1, "q": "Kabel"}]
    reader = Reader()
    advice = run(rows, reader.ask)
    assert [s for s in reader.calls if s.startswith("embed-")] == (["embed-0001"] if run is advise else [])
    assert reader.questions("price") == [r["id"] for r in rows]
    # On a tie K6 selects K1, K2, K3. None of those selects K6. K4, K5
    # and K6 are each other's candidates only through the common source.
    assert advice["neighbourPairs"] == 12
    assert len(advice["sharedSource"]) == advice["pairsChecked"] == len(reader.questions("pair")) == 15
    for row in rows:
        row["refs"] = []
    reader = Reader()
    run(rows, reader.ask)
    assert reader.questions("pair") == [f"K{i}_K{j}" for i in range(1, 4) for j in range(i + 1, 7)]


def test_streaming_starts_before_finish_and_replays_the_same_requests_when_groups_finish_out_of_order():
    rows = demands(5)
    rows[3]["text"] = rows[0]["text"]
    plain, streamed = Reader(), Reader()
    expected = advise(rows, plain.ask)
    start = Event()

    def ask(step, model, body):
        start.set()
        return streamed.ask(step, model, body)

    advisor = Advisor(ask)
    try:
        found = [{k: v for k, v in r.items() if k != "id"} for r in rows]
        advisor.submit(3, found[3:])
        advisor.submit(1, found[:3])
        assert start.wait(5)
        advisor.submit(2, [])
        assert advisor.finish(rows) == expected
    finally:
        advisor.close()
    assert streamed.calls == plain.calls
    assert streamed.calls["embed-0004"] == {"text": rows[4]["text"]}


def test_no_more_than_eight_calls_at_once():
    rows = demands(25)
    reader = Reader()
    full, release = Event(), Event()
    guard = Lock()
    active = peak = 0

    def ask(step, model, body):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(active, peak)
            if active == 8:
                full.set()
        try:
            assert release.wait(5)
            return reader.ask(step, model, body)
        finally:
            with guard:
                active -= 1

    advisor = Advisor(ask)
    try:
        advisor.submit(1, rows)
        assert full.wait(5)
        release.set()
        advisor.finish(rows)
    finally:
        release.set()
        advisor.close()
    assert peak == 8 and active == 0


def test_771_rows_have_one_price_question_each_and_at_most_three_directed_candidates_per_row():
    rows = demands(771)
    reader = Reader()
    advice = advise(rows, reader.ask)
    assert len([name for name in reader.calls if name.startswith("embed-")]) == 771
    assert sorted(reader.questions("price")) == sorted(r["id"] for r in rows)
    pairs = reader.questions("pair")
    assert len(pairs) == len(set(pairs)) == advice["pairsChecked"] == 3 * 771 - 6
    assert len(json.dumps(advice)) < 20000
    for name, body in reader.calls.items():
        if name.startswith("decision-"):
            assert 0 < len(body["questions"]) <= 256
            assert len(json.dumps(body).encode()) <= 128 * 1024
            assert set(json.loads(body["text"])) == {k for key in body["questions"] for k in key.split("_")}


@pytest.mark.parametrize("run", [advise, advise_fast])
def test_split_on_encoded_size_preserves_evidence_and_never_splits_a_question(run):
    rows = demands(8)
    for row in rows:
        row["refs"] = [{"d": "D1", "p": 2, "q": 'å"\n' * 1800}]
    reader = Reader()
    run(rows, reader.ask)
    assert "decision-price-002" in reader.calls and "decision-pair-002" in reader.calls
    assert len(reader.questions("price")) == 8 and len(reader.questions("pair")) == 28
    for name, body in reader.calls.items():
        if name.startswith("decision-"):
            assert len(json.dumps(body).encode()) <= 128 * 1024
            assert all(item["refs"] == rows[0]["refs"] for item in json.loads(body["text"]).values())
    rows[0]["refs"][0]["q"] = "x" * (128 * 1024)
    with pytest.raises(ValueError, match="input limit"):
        run(rows[:1], Reader().ask)


@pytest.mark.parametrize("run", [advise, advise_fast])
def test_empty_list_sends_nothing_and_a_singleton_needs_no_pair(run):
    reader = Reader()
    assert run([], reader.ask)["priceProbability"] == {}
    assert reader.calls == {}
    assert run(demands(1), reader.ask)["pairsChecked"] == 0
    assert reader.questions("price") == ["K1"] and reader.questions("pair") == []


@pytest.mark.parametrize("reply", [None, {}, {"vector": []}, {"vector": "v"}, {"vector": [True]},
                                   {"vector": [0, 0]}, {"vector": [float("nan")]}, {"vector": [float("inf")]}])
def test_bad_vector_cannot_produce_advice(reply):
    with pytest.raises(ValueError, match="embed-0001"):
        advise(demands(1), lambda *_: reply)


def test_inconsistent_vector_dimensions_stop_before_any_decision():
    rows = demands(2)
    reader = Reader({rows[0]["text"]: [1]})
    with pytest.raises(ValueError, match="dimensions"):
        advise(rows, reader.ask)
    assert set(reader.calls) == {"embed-0001", "embed-0002"}


def test_inconsistent_dimensions_stop_queued_embeddings():
    rows = demands(771)
    reader = Reader({rows[1]["text"]: [1]})
    with pytest.raises(ValueError, match="dimensions"):
        advise(rows, reader.ask)
    assert len(reader.calls) < len(rows)
    assert not reader.questions("price")


@pytest.mark.parametrize("change", ["source", "category"])
def test_same_words_cannot_hide_a_changed_source_or_category(change):
    rows = demands(2)
    for i, row in enumerate(rows):
        row.update(text="Dra kabel", refs=[{"d": f"D{i + 1}", "p": 1, "q": "Kabel"}])
    reader = Reader()
    advisor = Advisor(reader.ask)
    advisor.submit(1, rows)
    if change == "source":
        rows[1]["refs"][0]["d"] = "D1"
    else:
        rows[1]["cat"] = "villkor"
    with pytest.raises(ValueError, match="submitted groups"):
        advisor.finish(rows)
    assert not reader.questions("price")


def test_embedding_limit_is_in_utf8_bytes_and_checked_before_sending_the_group():
    rows = demands(2)
    reader = Reader()
    rows[1]["text"] = "å" * 4096 + "a"
    with pytest.raises(ValueError, match="embedding input limit"):
        advise(rows, reader.ask)
    assert not reader.calls
    rows[1]["text"] = "å" * 4096
    assert advise(rows, reader.ask)["pairsChecked"] == 1


@pytest.mark.parametrize("cancel_step", ["embed-0001", "decision-price-001"])
def test_cancel_during_a_final_call_never_returns_advice(cancel_step):
    reader = Reader()
    closing = []

    def ask(step, model, body):
        if step == cancel_step:
            closer = Thread(target=advisor.close)
            closing.append(closer)
            closer.start()
            assert advisor._stop.wait(5)
        return reader.ask(step, model, body)

    advisor = Advisor(ask)
    try:
        with pytest.raises(CancelledError):
            advisor.finish(demands(1))
    finally:
        for thread in closing:
            thread.join(5)


@pytest.mark.parametrize("bad", [None, {}, {"unknown": 1}, {"K1": 1, "extra": 0}, {"K1": True},
                                 {"K1": "0.5"}, {"K1": -0.1}, {"K1": 1.01}, {"K1": float("nan")}])
@pytest.mark.parametrize("run", [advise, advise_fast])
def test_only_a_probability_for_each_requested_id_is_accepted(bad, run):
    def ask(step, model, body):
        return {"vector": [1]} if step.startswith("embed-") else {"probabilities": bad}

    with pytest.raises(ValueError, match="decision-price-001"):
        run(demands(1), ask)


@pytest.mark.parametrize("run", [advise, advise_fast])
def test_pair_reply_must_name_both_ids_in_the_requested_order(run):
    reader = Reader()

    def ask(step, model, body):
        if step.startswith("decision-pair-"):
            return {"probabilities": {"K2_K1": 1}}
        return reader.ask(step, model, body)

    with pytest.raises(ValueError, match="decision-pair-001"):
        run(demands(2), ask)


def test_refusal_propagates_and_stops_queued_calls_even_before_finish():
    calls = []

    def refuse(step, model, body):
        calls.append(step)
        raise RuntimeError("refused")

    advisor = Advisor(refuse)
    rows = demands(100)
    try:
        advisor.submit(1, rows)
        with pytest.raises(RuntimeError, match="refused"):
            advisor.finish(rows)
    finally:
        advisor.close()
    assert 1 <= len(calls) <= 8


def test_failed_input_and_reply_validation_never_echo_tender_text(capsys, caplog):
    rows = demands(1)
    private = rows[0]["text"]
    with pytest.raises(ValueError, match="missing demand text"):
        advise([{**rows[0], "text": " "}], Reader().ask)

    def ask(step, model, body):
        return {"vector": [1]} if step.startswith("embed-") else {"probabilities": {private: 1}}

    with pytest.raises(ValueError, match="IDs") as exc:
        advise(rows, ask)
    assert private not in str(exc.value) and private not in caplog.text
    assert capsys.readouterr() == ("", "")


def test_missing_or_duplicated_rows_and_groups_cannot_produce_a_partial_success():
    reader = Reader()
    for row in ({"text": "Saknar id"}, {**demands(1)[0], "id": "K2_K3"}, demands(1)[0]):
        with pytest.raises(ValueError, match="ID"):
            advise([*demands(1), row], reader.ask)
    assert not reader.calls
    advisor = Advisor(reader.ask)
    try:
        advisor.submit(2, demands(1))
        for index in (0, 2):
            with pytest.raises(ValueError, match="group index"):
                advisor.submit(index, [])
        with pytest.raises(ValueError, match="submitted groups"):
            advisor.finish(demands(1))
    finally:
        advisor.close()
    advisor = Advisor(reader.ask)
    advisor.submit(1, demands(2))
    with pytest.raises(ValueError, match="submitted groups"):
        advisor.finish(demands(2)[::-1])


def test_sparse_candidates_match_dense_tfidf_cosines_on_changed_numeric_qualifiers():
    texts = ["Anslut 16 A på våning 2", "Anslut 20 A på våning 1", "Montera uttag 20 A",
             "Montera uttag 16 A på våning 2", "Montera uttag 16 A på våning 1", "Anslut 16 A på våning 1",
             "Anslut 16 A på våning 3", "Montera   uttag 20 A på våning 3", "UTTAG 16 A",
             "Anslut uttag 20 A på våning 2"]
    rows = demands(len(texts))
    for row, text in zip(rows, texts, strict=True):
        row["text"] = text
    # Give the original advisor full vectors, including all zero components.
    padded = [" " + " ".join(text.lower().split()) + " " for text in texts]
    counts = [Counter(zip(t, t[1:], t[2:], strict=False)) for t in padded]
    vocab = sorted({gram for c in counts for gram in c})
    idf = {g: 1 + math.log((1 + len(rows)) / (1 + sum(g in c for c in counts))) for g in vocab}
    reader = Reader({text: [idf[g] * (1 + math.log(c[g])) if g in c else 0 for g in vocab]
                     for text, c in zip(texts, counts, strict=True)})
    advise(rows, reader.ask)
    assert [f"{a}_{b}" for a, b in fast_pairs(rows)] == reader.questions("pair")


def test_fast_pairs_keep_changed_quantities_sites_and_exact_sources_for_judgement():
    rows = demands(8)
    for i, row in enumerate(rows):
        row["text"] = ("Märk elcentralen före driftsättning" if i % 2 == 0 else
                       f"Förlägg {10 + i // 4} m jordkabel vid entrén till hus {'AB'[i // 2 % 2]}")
        row["refs"] = [{"d": "D1", "p": 1, "line": i + 1, "q": "Elinstallationer"}]
    rows[0]["refs"].append(rows[-1]["refs"][0])
    rows[1]["text"] = rows[1]["text"].upper().replace("Ö", "O\u0308")
    original = deepcopy(rows)
    # The two kinds of work each have three neighbours per row. Only the
    # identical occurrence links K1 to K8, even though all quotes match.
    expected = [(f"K{i}", f"K{j}") for i in range(1, 9) for j in range(i + 1, 9)
                if i % 2 == j % 2 or (i, j) == (1, 8)]
    assert fast_pairs(rows) == expected
    reader = Reader(scores={"K2_K4": 0.01, "K2_K6": 0.999})
    advice = advise_fast(rows, reader.ask)
    assert advice["sharedSource"] == [["K1", "K8"]]
    assert advice["neighbourPairs"] == 12 and advice["pairsChecked"] == 13
    assert advice["possibleDuplicates"] == [["K2", "K6", 0.999]]
    assert reader.questions("pair") == [f"{a}_{b}" for a, b in expected]
    assert rows == original
    for body in reader.calls.values():
        assert json.loads(body["text"]) == {r["id"]: {"text": r["text"], "refs": r["refs"]} for r in original}


def test_fast_pair_order_and_requests_replay_when_later_batches_finish_first(monkeypatch):
    monkeypatch.setattr("pipeline.decisions.MAX_QUESTIONS", 8)
    rows = demands(12)
    expected, shuffled = Reader(), Reader()
    advice = advise_fast(rows, expected.ask)
    second_pair = Event()

    def ask(step, model, body):
        if step in ("decision-price-001", "decision-pair-001"):
            assert second_pair.wait(5)
        reply = shuffled.ask(step, model, body)
        if step == "decision-pair-002":
            second_pair.set()
        return reply

    assert advise_fast(rows, ask) == advice
    assert shuffled.calls == expected.calls
    pairs = fast_pairs(rows)
    assert pairs == sorted(pairs, key=lambda pair: tuple(int(k[1:]) for k in pair))
    assert [key for step, body in sorted(shuffled.calls.items()) if step.startswith("decision-pair-")
            for key in body["questions"]] == [f"{a}_{b}" for a, b in pairs]


def test_fast_cancellation_stops_queued_decisions(monkeypatch):
    monkeypatch.setattr("pipeline.decisions.MAX_QUESTIONS", 1)
    calls = []

    def cancel(step, model, body):
        calls.append(step)
        raise CancelledError("cancelled by reader")

    with pytest.raises(CancelledError, match="cancelled by reader"):
        advise_fast(demands(30), cancel)
    assert 1 <= len(calls) <= 8


def test_fast_checks_empty_and_duplicate_rows_before_requests():
    reader = Reader()
    assert fast_pairs([]) == []
    first, second = demands(2)
    for last in (first, {**second, "text": " "}):
        with pytest.raises(ValueError):
            fast_pairs([first, last])
        with pytest.raises(ValueError):
            advise_fast([first, last], reader.ask)
    assert not reader.calls


def test_fast_retrieval_and_grouping_for_800_invented_rows():
    rows = demands(800)
    for i, row in enumerate(rows):
        row["text"] += f" i byggnad {i % 7}, våning {i % 9}."
        row["refs"] = [{"d": "D1", "p": i + 1, "q": row["text"]}]
    start = perf_counter()
    pairs = fast_pairs(rows)
    # Allow headroom on shared runners. Only local candidate search is timed.
    assert perf_counter() - start < 5
    reader = Reader()
    advice = advise_fast(rows, reader.ask)
    assert advice["pairsChecked"] == len(set(pairs)) == len(pairs) <= 3 * len(rows)
    assert sorted(reader.questions("price")) == sorted(row["id"] for row in rows)
    assert sorted(reader.questions("pair")) == sorted(f"{a}_{b}" for a, b in pairs)
    assert len(reader.calls) <= 4 + 10
    for step, body in reader.calls.items():
        assert step.startswith("decision-")
        assert 0 < len(body["questions"]) <= 256
        assert len(json.dumps(body).encode()) <= 128 * 1024
