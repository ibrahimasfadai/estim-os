"""The check step counts, on every page, the lines the result's checked quotes cover and the requirement passages that
no quote touches. Driven through build() on an invented tender: page 1 has text, page 2 is a duplicate of page 1,
page 3 has no text."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import build  # noqa: E402

PAGE = ["Arbetet omfattar laddplatser i garaget.",
        "Entreprenören ska montera sex laddboxar",
        "på vägg och ansluta dem till befintlig",
        "central i källaren.",
        "Lastbalansering ingår för samtliga",
        "laddplatser.",
        "Skyltning sker enligt beställarens anvisning."]
LINES = {"D1": [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(PAGE)]] * 2 + [[]]}
INTAKE = {"files": [{"id": "D1", "name": "Beskrivning.pdf", "sha256": "a", "kind": "pdf",
                     "pages": [{"p": 1, "text": "\n".join(PAGE)},
                               {"p": 2, "text": "\n".join(PAGE), "duplicate_of": "D1 p1"},
                               {"p": 3, "text": ""}]}]}


# Three drawing sheets that print the same note: on sheet 2 over two lines, on sheet 3 in capitals.
SHEETS = [["Plan 1, garage.", "Samtliga kablar ska märkas i båda ändar."],
          ["Plan 2, källare.", "Samtliga kablar ska", "märkas i  båda ändar."],
          ["Plan 3, vind.", "SAMTLIGA KABLAR SKA MÄRKAS I BÅDA ÄNDAR."]]
SHEET_LINES = {"D1": [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(s)] for s in SHEETS]}
SHEET_INTAKE = {"files": [{"id": "D1", "name": "Ritningar.pdf", "sha256": "b", "kind": "pdf",
                           "pages": [{"p": n, "text": "\n".join(s)} for n, s in enumerate(SHEETS, 1)]}]}


def run(posts=(), krav=(), flags=(), intake=INTAKE, lines=LINES):
    draft = {"posts": [{"nr": "1.1", "sec": "1", "name": "Lastbalansering", "q": 1, "unit": "st", "t": 4, "lvl": "B",
                        "refs": list(posts)}],
             "krav": [{"id": "K1", "text": "Lastbalansering", "cat": "", "status": "kalkyl", "refs": list(krav)}],
             "flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [], "refs": list(flags)}]}
    bundle, report = build(draft, intake, lines, "brf-test", "2026-01-01T00:00:00+00:00")
    return bundle["docs"][0]["pages"], report["coverage"]


def ref(q, p=1):
    return {"d": "D1", "p": p, "q": q}


def test_a_cited_line_counts_as_used():
    pages, _ = run(posts=[ref("Lastbalansering ingår")])
    assert (pages[0]["lines"], pages[0]["used"]) == (7, 1)
    assert pages[0]["by"] == {"posts": 1, "krav": 0, "flags": 0, "other": 0}


def test_an_uncited_requirement_passage_is_listed_with_its_lines():
    pages, total = run()
    assert pages[0]["open"] == [
        {"l": [1, 3], "text": "Entreprenören ska montera sex laddboxar på vägg och ansluta dem till befintlig central "
                              "i källaren."},
        {"l": [4, 5], "text": "Lastbalansering ingår för samtliga laddplatser."}]
    assert total == {"pages": 2, "lines": 7, "lines_used": 0, "passages": 2, "passages_open": 2}


def test_a_passage_with_one_cited_line_is_not_listed():
    pages, total = run(krav=[ref("laddplatser.")])
    assert [p["l"] for p in pages[0]["open"]] == [[1, 3]]
    assert (total["passages"], total["passages_open"]) == (2, 1)


def test_a_sentence_over_three_printed_lines_is_one_passage():
    pages, _ = run(posts=[ref("befintlig central")])
    assert pages[0]["used"] == 2
    assert [p["l"] for p in pages[0]["open"]] == [[4, 5]]


def test_a_duplicate_page_reports_nothing_and_its_quotes_count_on_the_original():
    pages, total = run(flags=[ref("Arbetet omfattar laddplatser", p=2)])
    assert pages[1] == {"status": "read", "summary": "", "duplicateOf": {"d": "D1", "p": 1}}
    assert pages[0]["used"] == 1 and pages[0]["by"]["flags"] == 1
    assert {k: pages[2][k] for k in ("lines", "used", "open")} == {"lines": 0, "used": 0, "open": []}
    assert total["pages"] == 2


def test_a_sentence_open_on_three_pages_is_listed_once_on_the_first():
    pages, total = run(intake=SHEET_INTAKE, lines=SHEET_LINES)
    assert [p["open"] for p in pages] == [
        [{"l": [1, 1], "text": "Samtliga kablar ska märkas i båda ändar.", "also": 2}], [], []]
    assert (total["passages"], total["passages_open"]) == (1, 1)


def test_a_sentence_cited_on_one_page_is_open_on_none():
    pages, total = run(posts=[ref("märkas i båda ändar", p=2)], intake=SHEET_INTAKE, lines=SHEET_LINES)
    assert pages[1]["used"] == 1
    assert [p["open"] for p in pages] == [[], [], []]
    assert (total["passages"], total["passages_open"]) == (1, 0)
