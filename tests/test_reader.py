"""What the reader holds to on any tender, on invented ones read whole through its in-process transport."""
import hashlib
import io
import json
import re
import shutil
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from reader import answering, parts_of, pdf, read_whole, said

from ai_gateway import fake
from ai_gateway.fake import ref, reply
from pipeline import Refused, integrated, load, read, run
from pipeline import intake as intake_module
from pipeline.intake import intake

HOUSES = {f"Hus {i}.pdf": pdf([ref(i)["q"], "Angebud", "Pris kr"]) for i in (1, 2)}
ANSWER = answering(reply)
# The first 12 hex digits of the sha256 of each request about the invented tender in tests/tender, each cut of a PDF by
# its name. A stopped reading pays again for each step whose request is another here, so change a line only with a
# wording that is meant to change.
REQUESTS = {
    "list-1": "efcd7c6576f0",
    "list-2": "c2f8825ee677",
    "decision-price-001": "2c43416c21ff",
    "decision-pair-001": "cf8198e7f477",
    "frame": "6f5532f65e14",
    "review": "1534fbb38c65",
    "posts-1": "57834ea233da",
    "posts-2": "17a9ddada265",
    "posts-3": "0efcd2925a37",
}


def events(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]


@pytest.fixture(scope="module")
def finished(tmp_path_factory) -> Path:
    tmp = tmp_path_factory.mktemp("houses")
    return read_whole(tmp / "tender", tmp / "hus/one", HOUSES, ANSWER)


@pytest.fixture
def copy(finished, tmp_path) -> Path:
    return shutil.copytree(finished, tmp_path / "hus/one")


def test_the_requests_about_the_invented_tender_are_the_ones_sent_before(tmp_path):
    def prepare(step, retry, segment, route, model, body, files) -> bytes:
        if route == "decisions":
            return ANSWER(step, retry, segment, route, model, body, files)
        status, answer = fake.stored(body)
        assert status == 200
        return json.dumps(answer).encode()

    folder = read_whole(fake.TENDER, tmp_path / "kv/one", {}, prepare)
    cuts = {hashlib.sha256(p.read_bytes()).hexdigest(): p.name for p in (folder / "cuts").glob("*")}
    sent = {}
    for path in sorted((folder / "calls").iterdir()):
        call = load(path)
        body = re.sub(r"\b[0-9a-f]{64}\b", lambda m: cuts.get(m[0], m[0]), json.dumps(call["request"]))
        sent[call["step"]] = hashlib.sha256(f"{call['model']} {body}".encode()).hexdigest()[:12]
    assert sent == REQUESTS


def test_a_model_step_ends_with_what_it_found_and_a_section_has_its_name(finished):
    """The page that waits tells the estimator both."""
    ends = {e["step"]: e.get("found") for e in events(finished) if e["event"] == "end"}
    assert ends["list-1"] == {"docs": 2, "krav": 2, "sidor": 2, "tallies": 0, "dropped": 0}
    assert ends["posts-2"] == {"posts": 1, "products": 1, "tallies": 1, "dropped": 0} and ends["intake"] is None
    assert [(e["event"], e.get("section")) for e in events(finished) if e["step"] == "posts-1"] == [
        ("start", "Hus 1"), ("end", "Hus 1")]


def test_a_result_has_the_runs_id_and_date(finished):
    meta = load(finished / "bundle.json")["meta"]
    assert (meta["id"], meta["addedAt"]) == ("hus", load(finished / "run.json")["created"])


def test_a_stopped_reading_goes_on_with_its_answers_and_then_asks_only_a_changed_step(tmp_path, monkeypatch):
    asked, tender, folder = [], tmp_path / "tender", tmp_path / "hus/one"

    def closed(step, *more):
        if step == "review":
            raise read.Stop("gateway", "closed for today")
        return ANSWER(step, *more)

    def heard(step, *more):
        asked.append(step)
        return ANSWER(step, *more)

    with pytest.raises(read.Stop, match="closed for today"):
        read_whole(tender, folder, HOUSES, closed)
    assert not (folder / "bundle.json").exists()
    read_whole(tender, folder, {}, heard)
    assert "review" in asked and not {"list-1", "list-2", "frame"}.intersection(asked)
    asked.clear()
    monkeypatch.setattr(integrated, "REVIEW", integrated.REVIEW + " Var noggrann.")
    old = next((folder / "calls").glob("*-review.json")).read_bytes()
    read_whole(tender, folder, {}, heard)
    assert asked == ["review"] and [p.read_bytes() for p in folder.glob("calls-*/*")] == [old]
    assert not run.second_build(folder)


def test_an_answer_in_two_segments_is_read_as_one_and_counts_the_tokens_of_both(finished, tmp_path):
    asked = []

    def two(step, retry, segment, route, model, body, files) -> bytes:
        out = json.loads(ANSWER(step, retry, segment, route, model, body, files))
        if step == "frame":
            asked.append((segment, body.pop("continuationToken", None), json.dumps(body)))
            candidate, = out["candidates"]
            text = candidate["content"]["parts"][0]["text"]
            half = len(text) // 2
            candidate["content"]["parts"][0]["text"] = text[:half] if segment == 1 else text[half:]
            if segment == 1:
                candidate |= {"finishReason": "CONTINUATION", "continuationToken": "go on"}
        return json.dumps(out).encode()

    folder = read_whole(tmp_path / "tender", tmp_path / "hus/one", HOUSES, two)
    first, second = asked
    assert (first[:2], second[:2]) == ((1, None), (2, "go on")) and first[2] == second[2]
    one, both = (load(next((f / "calls").glob("*-frame.json"))) for f in (finished, folder))
    assert both["answer"] == one["answer"] and (both["segments"], both["finish"]) == (2, "STOP")
    assert both["usage"] == {k: 2 * n for k, n in one["usage"].items()}


@pytest.mark.parametrize(("finish", "tokens", "segments", "reason"), [
    pytest.param("CONTINUATION", 40_000, 2, "cut", id="an answer that never ends"),
    pytest.param("MAX_TOKENS", 1, 1, "cut", id="an answer cut at its limit"),
    pytest.param("SAFETY", 1, 1, "incomplete", id="an answer the model ends itself"),
])
def test_an_answer_that_is_not_whole_stops_the_reading_and_says_why(tmp_path, finish, tokens, segments, reason):
    asked = []

    def broken(step, retry, segment, *more):
        if step != "frame":
            return ANSWER(step, retry, segment, *more)
        asked.append((retry, segment))
        return said({}, tokens, finishReason=finish, continuationToken=f"token {segment}")

    folder = tmp_path / "hus/one"
    with pytest.raises(read.Stop) as stopped:
        read_whole(tmp_path / "tender", folder, HOUSES, broken)
    assert stopped.value.reason == reason
    assert asked == [(0, n) for n in range(1, segments + 1)]
    assert [(e["step"], e["event"], e.get("outcome"), e["reason"]) for e in events(folder)[-2:]] == [
        ("frame", "fail", None, reason), ("run", "end", "stopped", reason)]
    assert list((folder / "calls").glob("*-frame.incomplete.json")) and not (folder / "bundle.json").exists()


def test_a_result_is_built_once_every_picture_is_drawn_and_not_without_one(tmp_path, monkeypatch):
    drawn, result = [], run.result
    monkeypatch.setattr(run, "result", lambda folder, *more: drawn.extend(
        p.name for p in (folder / "b/pages").iterdir()) or result(folder, *more))
    read_whole(tmp_path / "tender", tmp_path / "hus/one", HOUSES, ANSWER)
    assert sorted(drawn) == ["D1-1.webp", "D2-1.webp"]

    def broken(*_):
        raise RuntimeError("the picture cannot be drawn")
    monkeypatch.setattr(intake_module, "_images", broken)
    folder = tmp_path / "hus/two"
    with pytest.raises(RuntimeError, match="the picture cannot be drawn"):
        read_whole(tmp_path / "tender", folder, {}, ANSWER)
    assert events(folder)[-1]["outcome"] == "failed" and not (folder / "bundle.json").exists()


def other_reader(folder: Path) -> None:
    meta = load(folder / "run.json")
    meta["settings"]["integrated"] = None
    (folder / "run.json").write_text(json.dumps(meta))


@pytest.mark.parametrize(("change", "why"), [
    pytest.param(lambda folder: (folder / "bundle.json").unlink(), "no completed bundle", id="unfinished"),
    pytest.param(lambda folder: next((folder / "calls").glob("*-review.json")).unlink(),
                 "not the ones its result was built from", id="an answer taken away"),
    pytest.param(other_reader, "another reader made this run", id="another reader's"),
])
def test_a_rebuild_refuses_a_run_it_cannot_build_the_result_of(copy, change, why):
    change(copy)
    with pytest.raises(read.Stop, match=why):
        run.rebuild(copy)


def test_a_reading_of_other_settings_or_whose_pdf_is_gone_is_refused(copy):
    """On a copy whose intake names a PDF that is not there, and then on one that another reader made."""
    data = load(copy / "intake.json")
    data["files"][0]["path"] = gone = str(copy / "Hus 1.pdf")
    (copy / "intake.json").write_text(json.dumps(data))
    with pytest.raises(Refused, match=re.escape(gone)) as refused:
        read_whole(Path(data["root"]), copy, {}, ANSWER)
    assert refused.value.reason == "missing"
    other_reader(copy)
    with pytest.raises(Refused) as refused:
        read_whole(Path(data["root"]), copy, {}, ANSWER)
    assert refused.value.reason == "settings"


def test_chosen_pages_carry_their_text_alone_and_a_cut_of_their_pdf_that_is_kept(tmp_path):
    (tmp_path / "tender").mkdir()
    plans = pdf(["Plan 1 hall"], ["Plan 2 kok"], ["Plan 3 bad"])
    (tmp_path / "tender/Ritningar.pdf").write_bytes(plans)
    data, saved = intake(tmp_path / "tender", tmp_path / "run"), []
    chosen = frozenset({("D1", 2), ("D1", 3)})
    (text, label, file), files = read.tender_parts(data, tmp_path / "run", chosen, lambda *cut: saved.append(cut))
    assert "D1 | Ritningar.pdf | pdf | 3 sidor, här visas sidorna 2–3 ===" in text["text"]
    assert [t in text["text"] for t in ("Plan 1 hall", "Plan 2 kok", "Plan 3 bad")] == [False, True, True]
    assert label == {"text": "[bifogad PDF: D1 | Ritningar.pdf | sidorna 2–3 av 3]"}
    [(sha, kept)] = files.items()
    assert file["inline_data"] == {"mime_type": "application/pdf", "sha256": sha}
    assert saved == [(tmp_path / "tender/Ritningar.pdf", kept, kept.read_bytes())]
    cut = pdfium.PdfDocument(io.BytesIO(kept.read_bytes()))
    assert [page.get_textpage().get_text_range().strip() for page in cut] == ["Plan 2 kok", "Plan 3 bad"]
    again = read.tender_parts(data, tmp_path / "run", chosen, lambda *cut: saved.append(cut))
    assert again[1] == files and len(saved) == 1
    whole, files = parts_of(data, tmp_path / "run")
    assert whole[1:] == [{"text": "[bifogad PDF: D1 | Ritningar.pdf]"}, {"inline_data": {
        "mime_type": "application/pdf", "sha256": hashlib.sha256(plans).hexdigest()}}] and len(saved) == 1
