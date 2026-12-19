"""Invented numbered pages and answers for each request of the integrated reader. No gateway needed."""
import json
import random
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.check import WORKBOOK_AMOUNT, build, checked_enr, place, quote_span, resolve_quote, workbook_boxes
from pipeline.evidence import SOURCE_RULES, ChangedCitation, numbered, resolve, schema


def page(*texts):
    return [[5, 5 + i * 4, 80, 2, t] for i, t in enumerate(texts)]


PAGES = [page("L1", "Ändring – 12 st “L1”", "L1", "Skyddet ska vara", "kvar i 14 dagar.", "L1 och L1"),
         page("13 st", "Reserv", "L1")]
LINES = {"D1": PAGES, "D2": [PAGES[0]]}
ALLOWED = frozenset({("D1", 1)})
REF = {"d": "D1", "p": 1, "line": 3, "endLine": 3, "q": "L1"}
TERM = {**REF, "line": 4, "endLine": 5, "q": "Skyddet ska vara kvar i 14 dagar."}
WRONG = {**REF, "line": 2, "endLine": 2, "q": "13 st"}


def test_line_numbers_are_per_page_and_never_merged_across_empty_rows_or_cells():
    assert numbered("Först\r\n\r\nA2\ttext\nB2") == "[1] Först\n[2] \n[3] A2\ttext\n[4] B2"
    assert numbered("A\vB\nC") == "[1] A\vB\n[2] C"
    assert numbered("L1") == "[1] L1"
    assert numbered("") == ""
    assert "line" in SOURCE_RULES and "endLine" in SOURCE_RULES


def test_checked_occurrence_survives_reuse_coverage_and_form_build():
    original = {"krav": [{"id": "K1", "cat": "arbete", "text": "Montera",
                          "refs": [{**REF, "q": "l1", "label": "fel", "r": [[0, 0, 4, 2]]}, WRONG]}],
                "fill": [{"k": "x", "src": {**REF, "line": 1, "endLine": 1}}],
                "form": [{"section": "Villkor", "label": "Tid", "kind": "number", "cell": "B7", "refs": [REF],
                          "answer": {"value": "14", "refs": [TERM]}}]}
    before = deepcopy(original)
    answer, dropped = resolve(original, LINES, ALLOWED, "list-3")
    assert original == before
    assert dropped == [{"kind": "krav", "item": "list-3", "ref": WRONG, "why": "quote not found"}]
    assert answer["krav"][0]["refs"] == [REF]
    assert answer["form"][0]["cell"] == "B7"
    assert resolve(answer, LINES, ALLOWED, "review") == (answer, [])
    intake = {"files": [{"id": "D1", "name": "Krav.pdf", "sha256": "a", "kind": "pdf",
                         "pages": [{"p": i, "text": "\n".join(box[4] for box in boxes)}
                                   for i, boxes in enumerate(PAGES, 1)]}]}
    bundle, report, _ = build({**answer, "dropped": dropped}, intake, LINES, "test", "", {}, {})
    assert "dropped" not in bundle
    assert report["dropped"] == dropped
    assert report["quotes"] == {"verified": 4, "moved": 0, "dropped": 1}
    assert bundle["docs"][0]["pages"][0]["used"] == 4  # line 1, line 3, lines 4-5
    field = bundle["anbud"]["sections"][0]["fields"][0]
    assert field["src"] == REF
    assert field["valueSrc"] == {**TERM, "q": "Skyddet ska vara\nkvar i 14 dagar."}
    assert field["value"] == "14"
    # Deploy compares bytes before replacing an estimate, including the positions of these generated fields.
    assert list(bundle)[-4:] == ["reading", "anbud", "copy", "search"]


@pytest.mark.parametrize("change", [
    {"p": 2}, {"d": "D2"}, {"d": "D3"}, {"p": True}, {"p": 1.0}, {"p": 0}, {"p": -1}, {"p": 9}, {"d": []},
    {"line": 0}, {"line": 1.0}, {"line": False}, {"endLine": "3"}, {"endLine": 7}, {"endLine": None},
    {"line": 4}, {"line": 1}, {"endLine": 5}, {"line": 4, "endLine": 4}, {"line": 6, "endLine": 6},
    {"q": "L2"}, {"q": ""}, {"q": " “\t”"}, {"q": None}, {"q": ["L1"]},
])
def test_bad_unavailable_inexact_ambiguous_or_overwide_reference_is_reported_in_place(change):
    ref = REF | change
    result, dropped = resolve({"krav": [{"refs": [ref]}]}, LINES, ALLOWED, "list-7")
    assert result == {"krav": [{"refs": []}]}
    assert len(dropped) == 1 and dropped[0]["ref"] == ref and dropped[0]["item"] == "list-7"


@pytest.mark.parametrize("removed", [{"line"}, {"endLine"}, {"line", "endLine"}, {"p"}, {"d"}, {"q"}])
def test_incomplete_reused_reference_never_enters_legacy_page_search(removed):
    ref = {k: v for k, v in REF.items() if k not in removed}
    result, dropped = resolve({"review": [{"refs": [ref]}]}, LINES, ALLOWED, "review")
    assert result["review"][0]["refs"] == []
    assert dropped[0]["ref"] == ref
    if "line" in ref or "endLine" in ref:
        assert place(ref, LINES) is None


def test_no_cross_page_rescue_for_an_anchor_even_in_the_final_check():
    assert place(WRONG, LINES) is None
    assert place({"d": "D1", "p": 1, "q": "13 st"}, LINES) == (2, "13 st")
    assert place({**REF, "line": None, "endLine": None}, LINES) is None
    assert resolve_quote(PAGES, 1, "L1") == [[5, 5, 80, 2]]
    assert resolve_quote(PAGES, 1, "L1", 3, 3) == [[5, 13, 80, 2]]


def test_check_every_source_even_in_nested_counts_forms_and_repeated_refs():
    answer = {"posts": [{"refs": [REF, WRONG], "qtyRefs": [WRONG, REF]}],
              "tallies": [{"src": WRONG, "guide": REF, "refs": [WRONG]}, {"src": REF, "guide": WRONG},
                          {"src": None, "guide": None}],
              "form": [{"refs": [REF], "answer": {"refs": [None]}}],
              "tables": [{"rows": [{"refs": [WRONG, WRONG]}]}]}
    checked, dropped = resolve(answer, LINES, ALLOWED, "posts-4")
    assert checked == {"posts": [{"refs": [REF], "qtyRefs": [REF]}],
                       "tallies": [{"guide": REF, "refs": []}, {"src": REF}, {"guide": None, "src": None}],
                       "form": [{"refs": [REF], "answer": {"refs": []}}], "tables": [{"rows": [{"refs": []}]}]}
    assert [r["kind"] for r in dropped] == ["posts"] * 2 + ["tallies"] * 3 + ["form", "tables", "tables"]
    assert dropped[5] == {"kind": "form", "item": "posts-4", "why": "no quote", "ref": None}


def test_missing_sources_are_reported_before_an_empty_form_field_can_disappear():
    answer = {"krav": [{"text": "Montera"}, {"refs": []}, {"refs": REF}],
              "form": [{"refs": [], "answer": {"value": "14", "refs": []}}],
              "posts": [{"lvl": "A", "refs": []}]}
    checked, dropped = resolve(answer, LINES, ALLOWED, "list-1")
    assert checked["krav"] == [{"text": "Montera", "refs": []}, {"refs": []}, {"refs": []}]
    assert [r["kind"] for r in dropped] == ["krav"] * 3 + ["form"] * 2
    assert [r["ref"] for r in dropped] == [None, None, REF, None, None]


def test_exact_normalization_keeps_the_printed_spelling_and_the_broken_word():
    lines = {"D1": [page("Anslut till ”SÄKER” – 14 rörelse-", "vakter på plan 3.")]}
    ref = {**REF, "line": 1, "endLine": 2, "q": "Säker - 14 rörelsevakter på PLAN 3."}
    expected = "”SÄKER” – 14 rörelse-\nvakter på plan 3."
    assert place(ref, lines) == (1, expected)
    assert place({**ref, "q": expected}, lines) == (1, expected)
    assert place({**ref, "q": "Säker - 14 rörelsevakter på PLAN 4."}, lines) is None


@pytest.mark.parametrize("printed,q", [
    (["114 st"], "14 st"), (["L14"], "L1"), (["11,4 kW"], "4 kW"), (["11.4 kW"], "11"),
    (["12-", "14 st"], "1214 st"), (["L1 och L1"], "L1"), (["Ställverk"], "Stälverk"),
])
def test_partial_numbers_collapsed_ranges_ambiguous_and_similar_text_fail(printed, q):
    assert not quote_span([page(*printed)], 1, q, 1, len(printed))


def test_generated_short_repeated_and_multiline_controls():
    rng = random.Random(211)
    for i in range(100):
        n = str(rng.randrange(100, 1000))
        start = rng.randrange(3)
        changed = n[:start] + str((int(n[start]) + 1) % 10) + n[start + 1:]
        text = ["L" + n] if i % 2 else ["Montera", n + " st", "i korridoren."]
        ls = page(*text, "L" + changed, *text)
        a, b = len(text) + 2, len(ls)
        ref = {**REF, "line": a, "endLine": b, "q": " ".join(text)}
        assert place(ref, {"D1": [ls]}) == (1, "\n".join(text))
        assert list(quote_span([ls], 1, ref["q"], a, b) or {}) == list(range(a - 1, b))
        assert not place({**ref, "q": ref["q"].replace(n, changed)}, {"D1": [ls]})


def test_table_cells_keep_strings_numbers_and_column_keys():
    cells = [{"k": "src", "text": "001"}, {"k": "antal", "number": 0}, {"k": "tid", "number": 0.125}]
    answer = {"tables": [{"rows": [{"id": "a", "cells": cells, "refs": [REF]}]}]}
    checked, dropped = resolve(answer, LINES, ALLOWED, "frame")
    assert not dropped
    expected = {"src": "001", "antal": 0, "tid": 0.125}
    assert checked["tables"][0]["rows"][0]["cells"] == expected
    assert resolve(checked, LINES, ALLOWED, "frame") == (checked, [])
    bundle, report, _ = build(checked, {"files": []}, LINES, "test", "", {}, {})
    assert not report["dropped"] and bundle["tables"][0]["rows"][0]["cells"] == expected


@pytest.mark.parametrize("cell", [
    None, {"number": 0}, {"k": "a"}, {"k": "a", "number": True}, {"k": "a", "number": "10"},
    {"k": "a", "number": float("inf")}, {"k": "a", "text": "12", "number": 12}, {"k": "b", "text": "igen"},
])
def test_invalid_or_duplicate_cell_fails_instead_of_changing_the_number(cell):
    with pytest.raises(ValueError):
        resolve({"tables": [{"rows": [{"cells": [{"k": "b", "text": "rad"}, cell]}]}]}, LINES, ALLOWED, "frame")


# Complete answers with the fields the model writes, before code supplies the rest of ProjectBundle.
TALLY = {"what": "Lampor", "n": None, "how": "Ej angivet", "src": None, "guide": TERM, "refs": [REF], "posts": []}
PRODUCT = {"id": "P1", "code": "L1", "name": "Lampa", "q": None, "unit": "st", "lvl": "SM", "refs": [REF],
           "posts": ["1.1"]}
REVIEW = {"flags": [{"id": "F1", "kind": "saknas", "title": "Antal", "desc": "Behöver anges", "refs": [REF],
                     "posts": ["1.1"]}],
          "checklist": [{"id": "C1", "label": "Skydd", "state": "med", "posts": ["1.1"], "refs": [TERM]}]}
ANSWERS = {
    "extract": {"krav": [{"text": "Montera L1", "cat": "arbete", "refs": [REF]}],
                "sidor": [{"d": "D1", "p": 1, "form": False, "summary": "Belysning", "bild": True}],
                "docs": [{"id": "D1", "name": "Plan", "short": "Pl", "group": "EL", "type": "Ritning",
                          "sheet": {"code": "EL", "title": "Belysning"}, "relevant": True,
                          "pages": [{"p": 1, "summary": "Belysning"}]}],
                "tallies": [TALLY]},
    "form": {"form": [{"section": "Pris", "label": "Lampa", "kind": "price", "unit": "kr", "refs": [REF],
                        "answer": None, "cell": "B7"},
                       {"section": "Tid", "label": "Skydd", "kind": "number", "unit": "dagar", "refs": [TERM],
                        "answer": {"value": "14", "refs": [TERM]}}]},
    "frame": {"meta": {"name": "Hus", "client": "Fastigheter", "kind": "Installation", "deadline": "",
                       "contract": "", "role": "", "kpi": {"label": "Våningar", "count": 1}},
              "overview": {"scopeIn": ["Lampa"], "scopeOut": [], "lead": "El"},
              "sections": [{"k": "1", "name": "Ljus"}], "crew": {"mont": 2, "hoursPerWeek": 40},
              "tables": [{"id": "shared", "title": "Tider", "cols": [{"k": "tid", "label": "Dagar", "num": True}],
                          "rows": [{"id": "T1", "cells": [{"k": "tid", "number": 14}], "refs": [TERM],
                                    "posts": ["1.1"], "lvl": "B"}]}],
              "fill": [{"k": "t", "label": "Dagar", "value": "14", "src": TERM}],
              "outline": [{"nr": "1.1", "sec": "1", "name": "Lampa", "krav": ["K1"]}],
              "aside": [{"id": "K2", "why": "Beställaren"}],
              "pages": {"all": [], "sections": [{"k": "1", "pages": [{"d": "D1", "p": [1]}]}]}},
    "posts": {"posts": [{"nr": "1.1", "sec": "1", "name": "Lampa", "q": None, "unit": "st", "t": 0.3,
                         "lvl": "SM", "refs": [REF], "qtyRefs": [REF], "krav": ["K1"]}],
              "products": [PRODUCT], "tallies": [TALLY]},
    "review": REVIEW,
    "reconcile": {**REVIEW, "products": [PRODUCT], "tallies": [TALLY]},
}


def conforms(value, spec):
    if value is None:
        return spec.get("nullable", False)
    match spec["type"]:
        case "OBJECT":
            props = spec["properties"]
            return (isinstance(value, dict) and set(spec["required"]) <= value.keys() <= props.keys()
                    and all(conforms(v, props[k]) for k, v in value.items()))
        case "ARRAY":
            return isinstance(value, list) and all(conforms(v, spec["items"]) for v in value)
        case "STRING":
            return isinstance(value, str) and ("enum" not in spec or value in spec["enum"])
        case "NUMBER":
            return type(value) in (int, float)
        case "INTEGER":
            return type(value) is int
        case "BOOLEAN":
            return isinstance(value, bool)
    raise AssertionError(spec["type"])


def check_schema(node, depth=1):
    assert depth <= 8
    assert set(node) <= {"type", "nullable", "properties", "required", "items", "enum"}
    if node["type"] == "ARRAY":
        check_schema(node["items"], depth + 1)
    if node["type"] == "OBJECT":
        assert set(node["required"]) <= node["properties"].keys()
        if "q" in node["properties"] and "d" in node["properties"]:
            assert set(node["required"]) == node["properties"].keys() == REF.keys()
        for prop in node["properties"].values():
            check_schema(prop, depth + 1)


@pytest.mark.parametrize("key", ANSWERS)
def test_bounded_provider_schema_accepts_its_answer_and_rejects_broken_answers(key):
    answer, spec = ANSWERS[key], schema(key)
    assert json.loads(json.dumps(spec)) == spec
    check_schema(spec)
    assert set(spec["required"]) == answer.keys()
    optional = {"noForm"} if key == "form" else set()
    assert spec["properties"].keys() == answer.keys() | optional
    assert conforms(answer, spec)
    assert not resolve(answer, LINES, ALLOWED, key)[1]
    for k in answer:
        assert not conforms({name: v for name, v in answer.items() if name != k}, spec)
        assert not conforms(answer | {k: "saknas"}, spec)
    spec["properties"].clear()
    assert conforms(answer, schema(key))


@pytest.mark.parametrize("key,path,bad", [
    ("extract", ("krav", 0, "cat"), "el"), ("extract", ("sidor", 0, "bild"), 1),
    ("extract", ("docs", 0, "pages", 0, "p"), "1"), ("form", ("form", 0, "kind"), "readonly"),
    ("form", ("form", 1, "answer", "refs", 0, "endLine"), None),
    ("frame", ("pages", "sections"), {}), ("frame", ("outline", 0, "krav"), "K1"),
    ("posts", ("posts", 0, "qtyRefs", 0, "line"), True), ("posts", ("posts", 0, "q"), "1"),
    ("review", ("flags", 0, "kind"), "osäker"), ("review", ("checklist", 0, "state"), "ok"),
    ("reconcile", ("products", 0, "lvl"), "EXT"), ("reconcile", ("tallies", 0, "guide"), {"q": "L1"}),
])
def test_bad_categories_types_and_missing_ref_fields_are_outside_the_schema(key, path, bad):
    answer = deepcopy(ANSWERS[key])
    node = answer
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = bad
    assert not conforms(answer, schema(key))


def test_a_forwarded_quote_is_an_exact_copy_or_the_reader_retries():
    reused = frozenset({("D1", 1, 3, 3, "L1")})
    data = {"checklist": [{"refs": [REF]}]}
    assert resolve(data, LINES, frozenset(), "review", reused=reused) == (data, [])
    for change in ({"line": 1, "endLine": 1}, {"q": "l1"}, {"q": "L 1"}, {"line": 3.0}, {"q": []}):
        with pytest.raises(ChangedCitation) as rejected:
            resolve({"flags": [{"refs": [REF | change]}]}, LINES, frozenset(), "review", reused=reused)
        assert [d["ref"] for d in rejected.value.dropped] == [REF | change]
    # A section seeing the page can choose another actual occurrence. An entirely unavailable page stays dropped.
    refs = [REF | {"line": 1, "endLine": 1}, REF | {"d": "D2"}]
    checked, dropped = resolve({"posts": [{"qtyRefs": refs}]}, LINES, ALLOWED, "posts-1", reused=reused)
    assert checked["posts"][0]["qtyRefs"] == refs[:1]
    assert [r["ref"] for r in dropped] == refs[1:]


def test_broken_numbers_across_separate_pdf_boxes_still_match():
    boxes = page("A", "B", "1", "4", "-X", "Totalt 4", ",", "5 m")
    assert place({**REF, "line": 1, "endLine": 5, "q": "AB14-X"}, {"D1": [boxes]}) == (1, "A\nB\n1\n4\n-X")
    assert place({**REF, "line": 6, "endLine": 8, "q": "4,5 m"}, {"D1": [boxes]}) == (1, "4\n,\n5 m")


def final(answer, labels=None):
    checked, dropped = resolve(answer, LINES, ALLOWED, "posts-1")
    return build({**checked, "dropped": dropped}, {"files": []}, LINES, "test", "", labels or {}, {})[:2]


@pytest.mark.parametrize("level", ["B", "R"])
@pytest.mark.parametrize("evidence", [{"refs": []}, {"refs": [WRONG]}, {"refs": [REF], "qtyRefs": [WRONG]}])
def test_unbacked_quantity_never_appears_in_supported_hours(level, evidence):
    post = {"nr": "1.1", "sec": "1", "name": "Lampa", "q": 14, "unit": "st", "t": 2, "lvl": level, **evidence}
    bundle, report = final({"posts": [post]})
    assert report["hours"] == 28 and report["hours_by_lvl"] == {"A": 28}
    assert bundle["posts"][0]["lvl"] == "A" and bundle["posts"][0]["q"] == 14
    assert report["quotes"]["dropped"] == 1
    assert report["dropped"][0]["kind"] == "posts"
    assert post["lvl"] == level


def test_checked_quantity_survives_and_an_explicit_assumption_needs_no_quote():
    post = {"sec": "1", "name": "Lampa", "unit": "st", "t": 2, "refs": [TERM]}
    posts = [{**post, "nr": "1.1", "lvl": "B", "q": 14},
             {**post, "nr": "1.2", "lvl": "R", "qtyRefs": [REF], "q": 2},
             {**post, "nr": "1.3", "lvl": "A", "refs": [], "q": 5, "basis": "Bedömning"}]
    _, report = final({"posts": posts}, {"D1": {"1": {"L1": [[1, 2], [4, 5]]}}})
    assert report["hours_by_lvl"] == {"B": 28, "R": 4, "A": 10}
    assert not report["dropped"]


def test_no_source_does_not_confirm_a_product_or_shared_table_quantity():
    products = [{**PRODUCT, "id": lvl, "q": 4, "lvl": lvl, "refs": []} for lvl in ("R", "B", "A")]
    rows = [{"lvl": lvl, "cells": {"antal": 4}, "refs": []} for lvl in ("R", "B", "A")]
    bundle, report = final({"products": products, "tables": [{"rows": rows}]})
    assert [r["kind"] for r in report["dropped"]] == ["products", "products", "tables", "tables"]
    assert all(r["lvl"] == "A" for r in bundle["products"] + bundle["tables"][0]["rows"])


def test_lost_numbered_quantity_in_final_build_does_not_fall_back_to_scope_or_legacy_page_search():
    post = {"nr": "1.1", "sec": "1", "name": "Lampa", "q": 14, "unit": "st", "t": 2, "lvl": "B"}
    for refs, expected in (([WRONG], "A"), ([{"d": "D1", "p": 1, "q": "13 st"}], "B")):
        draft = {"posts": [{**post, "refs": [REF], "qtyRefs": refs}]}
        bundle, report, _ = build(draft, {"files": []}, LINES, "test", "", {}, {})
        assert bundle["posts"][0]["lvl"] == expected
        assert report["hours_by_lvl"] == {expected: 28}


@pytest.mark.parametrize("refs,missing", [
    ([], 2), ([REF], 1), ([REF, REF], 1), ([REF, REF | {"q": "l1"}], 1), ([WRONG], 2), ([WRONG, REF], 1),
    ([REF, REF | {"line": 1, "endLine": 1}], 0),
])
def test_contradiction_needs_two_distinct_occurrences_without_double_counting_lost_quotes(refs, missing):
    answer = {"flags": [{"kind": "motstrid", "refs": refs}, {"kind": "saknas", "refs": []}],
              "checklist": [{"refs": []}]}
    checked, dropped = resolve(answer, LINES, ALLOWED, "review")
    assert len(checked["flags"]) == 2
    assert [d["kind"] for d in dropped] == ["flags"] * (missing + 1) + ["checklist"]
    assert sum(d["ref"] == WRONG for d in dropped) == refs.count(WRONG)


def test_sheet_destination_and_both_printed_sources_survive_without_promoting_a_column_to_the_label():
    row = {"section": "Pris", "label": "Rad", "kind": "price", "answer": None}
    col = REF | {"line": 1, "endLine": 1}
    fields = [{**row, "cell": "2!C7", "refs": [REF, col]}, {**row, "cell": "2!D7", "refs": [REF, TERM]},
              {**row, "cell": "2!C8", "refs": [WRONG, col]}]
    checked, dropped = resolve({"form": fields}, LINES, ALLOWED, "form-1")
    assert checked["form"][2]["refs"] == []
    assert checked["form"][2]["cell"] == "2!C8" and len(dropped) == 1
    for draft in ({"form": fields}, {**checked, "dropped": dropped}):
        bundle, report, _ = build(deepcopy(draft), {"files": []}, LINES, "test", "", {}, {})
        assert report["form"] == {"fields": 2, "dropped": 1, "filled": 0}
        a, b = bundle["anbud"]["sections"][0]["fields"]
        assert (a["cell"], b["cell"]) == ("2!C7", "2!D7")
        assert a["src"] == b["src"] == REF
        assert a["columnSrc"] == col and b["columnSrc"]["line"] == 4


def test_legacy_form_keeps_its_first_surviving_label():
    row = {"d": "D1", "p": 1, "q": "Inte här"}
    col = {"d": "D1", "p": 1, "q": "L1"}
    draft = {"form": [{"section": "Pris", "label": "Rad", "kind": "price", "refs": [row, col]}]}
    bundle, _, _ = build(draft, {"files": []}, LINES, "test", "", {}, {})
    assert bundle["anbud"]["sections"][0]["fields"][0] == {"id": "A1", "label": "Rad", "kind": "price", "src": col}


@pytest.mark.parametrize("suffix", [" kr", ""])
def test_masked_workbook_amount_stays_masked_for_every_request_and_only_prints_at_final_build(suffix):
    lines = {"D1": [page("Vite 12 000 kr", "Vite 14 000 kr", "Vite 1 st")]}
    ref = {**REF, "line": 2, "endLine": 2, "q": "Vite [belopp maskerat]" + suffix}
    answer = {"flags": [{"id": "F1", "kind": "notering", "refs": [ref]}]}
    checked, dropped = resolve(answer, lines, ALLOWED, "list-1")
    assert not dropped and checked == answer
    reused = frozenset({("D1", 1, 2, 2, ref["q"])})
    reviewed, dropped = resolve(checked, lines, frozenset(), "review", reused=reused)
    assert not dropped and "14 000" not in repr(reviewed) and reviewed == answer
    bundle, report, _ = build(reviewed, {"files": []}, lines, "test", "", {}, {})
    assert report["quotes"] == {"verified": 1, "moved": 0, "dropped": 0}
    assert bundle["flags"][0]["refs"] == [{**ref, "q": "Vite 14 000" + suffix}]
    assert place({**ref, "line": 3, "endLine": 3}, lines) is None
    assert place(ref, {"D1": [page("", "Vite 12 000 kr Vite 14 000 kr")]}) is None


@pytest.mark.parametrize("price,unit", [
    ("48501", " kr"), ("48 501", " kr"), ("48501,25", " kr"), ("48\u00a0501,25", " kr"),
    ("48\u202f501.25", "\u00a0SEK"), ("1", " kr"), ("1 248 501", "KR"), ("48501", " sek"),
])
def test_workbook_quotes_match_only_the_visible_view_before_local_build(price, unit):
    line = f"B1: Tillägg över {price}{unit}"
    shown = WORKBOOK_AMOUNT.sub("[belopp maskerat]", line)
    assert shown == f"B1: Tillägg över [belopp maskerat]{unit}"
    lines = {"D1": [page(line)]}
    ref = {**REF, "line": 1, "endLine": 1, "q": shown[4:]}
    redacted = frozenset({"D1"})
    answer = {"krav": [{"refs": [ref]}]}
    checked, dropped = resolve(answer, lines, ALLOWED, "list-1", redacted=redacted)
    assert not dropped and checked == answer
    reused = frozenset({("D1", 1, 1, 1, ref["q"])})
    assert resolve(checked, lines, frozenset(), "review", reused=reused, redacted=redacted) == (answer, [])
    assert place(ref, lines) == (1, line[4:])
    for guessed in (price, line[4:], "Tillägg över " + price):
        wrong = {"krav": [{"refs": [{**ref, "q": guessed}]}]}
        result, dropped = resolve(wrong, lines, ALLOWED, "list-1", redacted=redacted)
        assert result["krav"][0]["refs"] == [] and len(dropped) == 1


def test_a_marker_after_another_price_cannot_restore_an_unrelated_number_on_the_same_row():
    lines = {"D1": [page("Pris 12 000 kr. Vite 12 000 st. Vite 14 000 kr.")]}
    ref = {**REF, "line": 1, "endLine": 1, "q": "Vite [belopp maskerat]"}
    answer = {"krav": [{"refs": [ref]}]}
    assert resolve(answer, lines, ALLOWED, "list-1") == (answer, [])
    assert place(ref, lines) == (1, "Vite 14 000")


def test_workbook_redaction_preserves_numbers_in_words_beginning_like_currency_symbols():
    line = "Av 2 krav i 3 sektioner utgår 48501 kr/st"
    assert WORKBOOK_AMOUNT.sub("[belopp maskerat]", line) == "Av 2 krav i 3 sektioner utgår [belopp maskerat] kr/st"


def test_an_unknown_amount_still_cites_what_needs_counting_and_a_guide_is_not_that_source():
    answer = {"tallies": [{**TALLY, "refs": []}, {**TALLY, "refs": [], "src": REF},
                          {**TALLY, "refs": [], "src": WRONG}],
              "products": [{**PRODUCT, "refs": []}]}
    _, dropped = resolve(answer, LINES, ALLOWED, "posts-2")
    assert [(d["kind"], d["ref"]) for d in dropped] == [("tallies", None), ("tallies", WRONG), ("products", None)]


def test_a_numbered_product_needs_an_independent_count_or_a_link_to_the_same_count():
    post = {"nr": "1.1", "sec": "1", "name": "Lampa", "unit": "st", "q": 2, "t": 2,
            "refs": [TERM], "qtyRefs": [REF], "lvl": "R"}
    product = {**PRODUCT, "lvl": "R", "refs": [TERM], "q": 2}
    products = [product, {**product, "id": "P2", "q": 20}, {**product, "id": "P3", "unit": "m"}]
    labels = {"D1": {"1": {"L1": [[1, 2], [4, 5]]}}}
    bundle, _ = final({"posts": [post], "products": products}, labels)
    assert [r["lvl"] for r in bundle["products"]] == ["R", "A", "A"]
    bundle, _ = final({"posts": [{**post, "lvl": "B"}], "products": [product]}, labels)
    assert bundle["products"][0]["lvl"] == "A"


def test_a_post_must_report_the_ids_it_delivers_even_when_the_list_is_empty():
    answer = deepcopy(ANSWERS["posts"])
    post = answer["posts"][0]
    del post["krav"]
    assert not conforms(answer, schema("posts"))
    post["krav"] = []
    assert conforms(answer, schema("posts"))


def count_example(text, n, *, labels=None, qty_refs=False, level="B", quote=None):
    lines = {"D1": [page(text)]}
    r = dict(REF, q=quote or text, line=1, endLine=1)
    post = {"nr": "1.1", "sec": "1", "name": "Uttag", "q": n, "unit": "st", "t": 2, "lvl": level, "refs": [r]}
    if qty_refs:
        post["qtyRefs"] = [r]
    product = {**PRODUCT, "q": n, "lvl": level, "refs": [r]}
    count = {**TALLY, "n": n, "src": r if level == "B" else None, "refs": [r], "guide": None, "posts": ["1.1"]}
    row = {"id": "T1", "lvl": level, "cells": {"value": n}, "refs": [r]}
    answer = {"posts": [post], "products": [product], "tallies": [count], "tables": [{"id": "shared", "rows": [row]}]}
    checked, dropped = resolve(answer, lines, ALLOWED, "posts-1")
    assert not dropped
    bundle, report, _ = build(checked, {"files": []}, lines, "test", "", labels or {}, {})
    entities = [*bundle["posts"], *bundle["products"], *(t["rows"][0] for t in bundle["tables"])]
    return entities, report, bundle["flags"]


@pytest.mark.parametrize("qty_refs", [False, True])
@pytest.mark.parametrize("text", ["Installera 1 uttag", "Installera 114 uttag", "14,5 m", "L14", "Fjorton uttag"])
def test_checked_source_is_not_confirmation_of_a_different_or_unverifiable_quantity(text, qty_refs):
    items, report, _ = count_example(text, 14, qty_refs=qty_refs)
    assert all(x["lvl"] == "A" and x["quantityReason"] for x in items)
    assert report["hours"] == 28 and report["hours_by_lvl"] == {"A": 28}
    assert report["counts"]["worked_out"] == 1
    assert len(report["quantity_checks"]) == 4
    assert not report["dropped"]  # all of the quotes themselves are exact
    assert [x["q"] for x in items[:2]] == [14, 14]
    assert items[2]["cells"]["n"] == items[3]["cells"]["value"] == 14


@pytest.mark.parametrize("text,n", [
    ("Installera 14 uttag", 14), ("1\u00ad4 st", 14), ("1\u2009234,50 m", 1234.5), ("14.00 dagar", 14),
])
def test_a_stated_quantity_matches_the_complete_printed_decimal(text, n):
    items, report, _ = count_example(text, n)
    assert [x["lvl"] for x in items] == ["B"] * 4
    assert "quantity_checks" not in report


@pytest.mark.parametrize("qty_refs", [False, True])
@pytest.mark.parametrize("text,quote", [
    ("Typ L14", "14"), ("Typ 14B", "14"), ("Typ L\u00ad14", "14"), ("Justerat -14 st", "14 st"),
    ("Justerat −\u202f14 st", "14 st"), ("Justerat +14 st", "14 st"), ("Tillägg 14 %", "14"),
    ("Tillägg 14\ufeff%", "14"), ("Avdrag -14 st, montera 14 uttag", "14 st"),
    ("Montera 14 st, märk L14", "märk L14"),
])
def test_context_can_disqualify_a_cropped_number_but_cannot_supply_a_different_occurrence(text, quote, qty_refs):
    items, report, _ = count_example(text, 14, quote=quote, qty_refs=qty_refs)
    assert all(x["lvl"] == "A" and x["quantityReason"] for x in items)
    assert len(report["quantity_checks"]) == 4 and report["hours_by_lvl"] == {"A": 28}
    assert not report["dropped"]
    assert all(x["refs"][0]["q"] == quote for x in items)


@pytest.mark.parametrize("text,quote", [
    ("Montera 14 st i rum L14", "14 st"), ("Tillägg 14 %, montera 14 st", "14 st"),
    ("Justerat +14 st", "+14"), ("Antal 14,00 st", "14,00"),
])
def test_a_complete_number_can_be_confirmed_by_a_partial_line(text, quote):
    items, report, _ = count_example(text, 14, quote=quote)
    assert [item["lvl"] for item in items] == ["B"] * 4
    assert report["hours_by_lvl"] == {"B": 28}


@pytest.mark.parametrize("boxes,line", [(["Justering −", "14 st"], 2), (["Tillägg 14", "%"], 1)])
def test_adjacent_box_cannot_hide_a_sign_or_percentage(boxes, line):
    lines = {"D1": [page(*boxes)]}
    ref = dict(REF, line=line, endLine=line, q="14")
    post = {"nr": "1.1", "sec": "1", "q": 14, "unit": "st", "t": 2, "lvl": "B", "refs": [ref]}
    _, report, _ = build({"posts": [post]}, {"files": []}, lines, "test", "", {}, {})
    assert report["hours_by_lvl"] == {"A": 28} and not report["dropped"]


@pytest.mark.parametrize("qty_refs", [False, True])
@pytest.mark.parametrize("level,n,expected", [("R", 2, "R"), ("R", 14, "A"), ("B", 14, "A")])
def test_drawing_label_in_scope_is_counted_even_if_qtyrefs_omitted(level, n, expected, qty_refs):
    labels = {"D1": {"1": {"L1": [[1, 2], [4, 5]]}}}
    items, report, flags = count_example("L1", n, labels=labels, qty_refs=qty_refs, level=level)
    assert [x["lvl"] for x in items] == [expected] * 4
    assert report["hours_by_lvl"] == {expected: n * 2}
    assert items[0]["qtyRefs"] == items[0]["refs"]
    assert len(flags) == int(n != 2)
    if n != 2:
        assert flags[0]["kind"] == "motstrid" and flags[0]["refs"] == items[0]["refs"]
        assert items[2]["cells"]["drawn"] == 2 and len(report["quantity_checks"]) == 4


@pytest.mark.parametrize("level,quote,expected", [
    ("R", "Tillägg 25 %", "A"), ("B", "Tillägg 25 %", "B"), ("B", "25", "A"),
])
def test_a_rate_must_match_a_printed_percentage_and_cannot_be_a_drawing_count(level, quote, expected):
    lines = {"D1": [page("Tillägg 25 %")]}
    r = dict(REF, q=quote, line=1, endLine=1)
    base = {"nr": "1.1", "sec": "1", "name": "Bas", "q": 2, "unit": "st", "t": 2, "lvl": "A", "refs": []}
    pct = dict(base, nr="1.2", lvl=level, unit="%", q=None, t=0.25, pctOf={"posts": ["1.1"]}, refs=[r])
    bundle, report, _ = build({"posts": [base, pct]}, {"files": []}, lines, "test", "", {}, {})
    assert bundle["posts"][1]["lvl"] == expected
    assert report["hours"] == 5
    assert "quantityReason" not in base


@pytest.mark.parametrize("text,ok", [
    ("Antal 12 st, längd 345 m, grupp 67", False), ("Antal 12\n345\n67", False), ("12345678", False),
    ("12,34567", False), ("1.1234567", False), ("X1234567", False), ("E 12 345 67", True),
    ("E1234567", True), ("E 12\u00a0345\u00a067", True), ("1234567", True),
])
def test_seven_digits_of_a_printed_article_code_cannot_be_assembled_from_other_numbers(text, ok):
    lines = {"D1": [page(*text.split("\n"))]}
    r = dict(REF, line=1, endLine=len(lines["D1"][0]), q=text)
    product = {**PRODUCT, "enr": "12 345 67", "refs": [r]}
    assert checked_enr(product) == ("1234567" if ok else "")
    bundle, report, _ = build({"products": [product]}, {"files": []}, lines, "test", "", {}, {})
    assert ("enr" in bundle["products"][0]) == ok
    assert report["enr"]["kept"] == int(ok)


@pytest.mark.parametrize("text,quote,ok", [
    ("Typ L1234567", "1234567", False), ("Typ L\u00ad1234567", "1234567", False),
    ("Typ 1234567X", "1234567", False), ("Typ 12 345 67X", "12 345 67", False),
    ("E 1234567 och L1234567X", "1234567X", False), ("E 12 345 67", "12 345 67", True),
    ("Artikel E1234567", "E1234567", True), ("Artikel E1234567", "1234567", True),
    ("Avdrag -1234567", "1234567", False), ("Andel 1234567 %", "1234567", False),
])
def test_product_code_boundaries_are_checked_against_the_anchored_occurrence(text, quote, ok):
    lines = {"D1": [page(text)]}
    product = {**PRODUCT, "enr": "1234567", "refs": [dict(REF, line=1, endLine=1, q=quote)]}
    assert checked_enr(product, lines) == ("1234567" if ok else "")
    bundle, report, _ = build({"products": [product]}, {"files": []}, lines, "test", "", {}, {})
    assert ("enr" in bundle["products"][0]) == ok
    assert report["enr"]["kept"] == int(ok) and not report["dropped"]


@pytest.mark.parametrize("boxes,line", [(["1234567", ",", "50 m"], 1), (["2", ".", "1234567 m"], 3)])
def test_a_seven_digit_fragment_is_not_a_product_code(boxes, line):
    lines = {"D1": [page(*boxes)]}
    r = dict(REF, line=line, endLine=line, q="1234567")
    assert not checked_enr({"enr": "1234567", "refs": [r]}, lines)


@pytest.mark.parametrize("value,tail", [("12.345,67", "67"), ("12,345.67", "67"), ("1.234.567", "567")])
def test_mixed_separator_highlights_keep_the_whole_number_and_preserve_legacy_search(value, tail):
    lines = [page(value + " m")]
    assert resolve_quote(lines, 1, tail + " m", 1, 1) is None
    assert resolve_quote(lines, 1, tail + " m")
    assert resolve_quote(lines, 1, value + " m", 1, 1) == [[5, 5, 80, 2]]


@pytest.mark.parametrize("kind,value,text,quote", [
    ("number", "14", "Installera 2 uttag", "Installera 2 uttag"), ("text", "14", "Typ L14", "14"),
    ("number", "14", "Tillägg 14 %", "14"), ("number", "14", "Uppgift -14", "14"),
    ("number", "14", "Antal 14,5", "Antal 14,5"), ("text", "14 st", "Antal 2 st", "Antal 2 st"),
    ("number", "fjorton", "Antal 2 st", "Antal 2 st"), ("text", "14 st", "Antal 1,14 st", "Antal 1,14 st"),
])
def test_unsupported_numeric_answers_remain_editable_with_their_destination_and_both_labels(kind, value, text, quote):
    lines = {"D1": [page("Uttag", "Öst", text)]}
    refs = [dict(REF, line=i, endLine=i, q=q) for i, q in enumerate(["Uttag", "Öst", quote], 1)]
    field = {"label": "Uttag", "kind": kind, "cell": "2!KR6", "refs": refs[:2],
             "answer": {"value": value, "refs": refs[2:]}}
    bundle, report, _ = build({"form": [field]}, {"files": []}, lines, "test", "", {}, {})
    [item] = bundle["anbud"]["sections"][0]["fields"]
    assert item == {"id": "A1", "label": "Uttag", "kind": kind, "cell": "2!KR6", "src": refs[0], "columnSrc": refs[1]}
    assert report["form"] == {"fields": 1, "filled": 0, "dropped": 0}
    assert not report["dropped"]


def test_article_check_uses_only_visible_digits_before_price_restoration():
    lines = {"D1": [page("B4: E1234567 pris 7654321 kr")]}
    ref = dict(REF, line=1, endLine=1, q="B4: E1234567 pris [belopp maskerat] kr")
    assert checked_enr({"enr": "1234567", "refs": [ref]}, lines) == "1234567"
    assert checked_enr({"enr": "7654321", "refs": [ref]}, lines) == ""


@pytest.mark.parametrize("price,boxes", [
    ("7654321", ["A4: 2 st á 7654321 (kr)"]), ("7654321", ["A4: 2 st á 7654321", "kr"]),
    ("7654321", ["A4: 2 st á SEK", "(7654321)"]),
])
def test_price_restoration_only_changes_the_local_quote_and_never_its_numeric_support(price, boxes):
    lines = {"D1": [page(*boxes, "B4: 7654321 m")]}
    first = dict(REF, line=1, endLine=len(boxes), q="\n".join(boxes).replace(price, "[belopp maskerat]"))
    second = dict(REF, line=len(boxes) + 1, endLine=len(boxes) + 1, q="B4: 7654321 m")
    field = {"label": "Antal", "kind": "number", "refs": [first]}
    draft = {"posts": [{"nr": "1.1", "sec": "1", "q": int(price), "unit": "st", "t": 2, "lvl": "B",
                        "refs": [first]}],
             "products": [{**PRODUCT, "q": int(price), "lvl": "B", "enr": price, "refs": [first]}],
             "tallies": [{**TALLY, "n": int(price), "refs": [first], "src": first, "guide": None}],
             "tables": [{"id": "T", "rows": [{"id": "t1", "lvl": "B", "cells": {"n": int(price)}, "refs": [first]}]}],
             "form": [{**field, "answer": {"value": value, "refs": refs}} for value, refs in
                      [(price, [first]), (price, [first, second]), ("2", [first])]]}
    checked, dropped = resolve(draft, lines, ALLOWED, "list-1", redacted=frozenset(lines))
    assert not dropped
    bundle, report, _ = build(checked, {"files": []}, lines, "test", "", {}, {})
    assert not report["dropped"] and len(report["quantity_checks"]) == 4
    assert report["enr"]["kept"] == 0 and "enr" not in bundle["products"][0]
    assert bundle["products"][0]["refs"][0]["q"] == "\n".join(boxes)
    a, b, c = bundle["anbud"]["sections"][0]["fields"]
    assert a["kind"] == "number" and "valueSrc" not in a
    assert b["valueSrc"] == second and c["valueSrc"]["q"] == "\n".join(boxes)


@pytest.mark.parametrize("kind,value,text", [
    ("number", "1234.5", "Antal 1\u202f234,50"), ("number", "-14", "Justerat −14 st"),
    ("number", "14", "Installera 14 uttag"), ("number", "12345.67", "Antal 12.345,67"),
])
def test_form_links_to_the_supporting_source_even_when_it_is_second(kind, value, text):
    lines = {"D1": [page("Uttag", "Annat", text)]}
    refs = [dict(REF, line=i, endLine=i, q=q) for i, q in enumerate(["Uttag", "Annat", text], 1)]
    field = {"label": "Uttag", "kind": kind, "refs": refs[:1], "answer": {"value": value, "refs": refs[1:]}}
    bundle, report, _ = build({"form": [field]}, {"files": []}, lines, "test", "", {}, {})
    [item] = bundle["anbud"]["sections"][0]["fields"]
    assert item["kind"] == "readonly" and item["value"] == value and item["valueSrc"] == refs[2]
    assert report["form"]["filled"] == 1


def test_legacy_form_answer_keeps_its_stored_result():
    ref = {"d": "D1", "p": 1, "q": "Uttag"}
    field = {"label": "Uttag", "kind": "number", "refs": [ref], "answer": {"value": "14", "refs": [ref]}}
    bundle, _, _ = build({"form": [field]}, {"files": []}, {"D1": [page("Uttag")]}, "test", "", {}, {})
    [item] = bundle["anbud"]["sections"][0]["fields"]
    assert item["kind"] == "readonly" and item["value"] == "14" and item["valueSrc"] == ref


def test_legacy_unaddressed_text_answer_keeps_its_stored_result():
    ref = {"d": "D1", "p": 1, "q": "Villkor"}
    field = {"label": "Villkor", "kind": "text", "refs": [ref], "answer": {"value": "Ja", "refs": [ref]}}
    bundle, _, _ = build({"form": [field]}, {"files": []}, {"D1": [page("Villkor")]}, "test", "", {}, {})
    [item] = bundle["anbud"]["sections"][0]["fields"]
    assert item["kind"] == "readonly" and item["value"] == "Ja" and item["valueSrc"] == ref


@pytest.mark.parametrize("text,answer", [
    ("Godkänner samtliga villkor", "Ja"), ("Leverantör", "Norr AB"), ("Ja / Nej", "Ja"), ("Ja", "Ja"),
    ("L14", "L14"), ("Ange", "Ange"), ("Välj 1 eller 2", "1"),
])
def test_numbered_text_has_no_selection_evidence_even_when_a_printed_option_matches(text, answer):
    lines = {"D1": [page("Svar", text)]}
    label, source = [dict(REF, line=i, endLine=i, q=q) for i, q in enumerate(["Svar", text], 1)]
    field = {"label": "Svar", "cell": "2!C6", "kind": "text", "refs": [label],
             "answer": {"value": answer, "refs": [source]}}
    bundle, report, _ = build({"form": [field]}, {"files": []}, lines, "test", "", {}, {})
    [item] = bundle["anbud"]["sections"][0]["fields"]
    assert item == {"id": "A1", "kind": "text", "label": "Svar", "cell": "2!C6", "src": label}
    assert not report["form"]["filled"] and not report["dropped"]


@pytest.mark.parametrize("text,n,level", [
    ("12.345,67 m", 67, "A"), ("12,345.67 m", 67, "A"), ("1.234.567 m", 567, "A"),
    ("12.345,67 m", 12345.67, "B"), ("12,345.67 m", 12345.67, "B"), ("1.234.567 m", 1234567, "B"),
    ("1.234 m", 1234, "A"), ("1,234 m", 1.234, "A"), ("2.3.4", 4, "A"),
    ("2026-03-01", 2026, "A"), ("Typ L1/14", 14, "A"), ("E 12 345 67", 67, "A"),
    ("E 12 345 67", 12345, "A"), ("E 1234567", 1234567, "A"), ("Kostnad 67 (kr)", 67, "A"),
    ("Antal 67 st, E 12 345 67", 67, "B"), ("2 st á 73125 kr", 2, "B"),
])
def test_numbered_support_requires_an_unambiguous_whole_quantity(text, n, level):
    items, report, _ = count_example(text, n)
    assert [r["lvl"] for r in items] == [level] * 4
    assert not report["dropped"]


def adjacent_boxes(*texts):
    """One PDF row with neighbouring text fragments, including a shorter decimal separator."""
    return [[5 + 6 * i, 6 if text in (",", ".") else 5, 5.8, 1 if text in (",", ".") else 2, text]
            for i, text in enumerate(texts)]


@pytest.mark.parametrize("separate_column", [False, True])
@pytest.mark.parametrize("percent", [False, True])
@pytest.mark.parametrize("both_boxes", [False, True])
def test_a_period_and_the_next_printed_number_do_not_invent_a_decimal(separate_column, percent, both_boxes):
    heading, quantity = "Entreprenad plan 1.", "50 % av grund" if percent else "50 m kabel"
    boxes = page(heading, quantity)
    if separate_column:
        boxes = [[5, 5, 20, 2, heading], [58, 5, 20, 2, quantity]]
    lines = {"D1": [boxes]}
    ref = dict(REF, line=1 if both_boxes else 2, endLine=2, q=heading + "\n" + quantity if both_boxes else quantity)
    for number, expected in [(1.5, "A"), (50, "B")]:
        post = {"nr": "1.1", "sec": "1", "q": number, "unit": "m", "t": 2, "lvl": "B", "refs": [ref]}
        if percent:
            post.update(unit="%", q=None, t=number / 100, pctOf={"posts": ["1.0"]})
        field = {"kind": "number", "label": "Kabel", "refs": [ref], "answer": {"value": str(number), "refs": [ref]}}
        base = {"nr": "1.0", "sec": "1", "q": 10, "unit": "st", "t": 2, "lvl": "A"}
        draft = {"posts": [base, post], "form": [field]}
        bundle, report, _ = build(deepcopy(draft), {"files": []}, lines, "test", "", {}, {})
        assert not report["dropped"] and bundle["posts"][1]["lvl"] == expected
        assert report["form"]["filled"] == int(expected == "B" and not percent)


@pytest.mark.parametrize("boxes,first,last,quote,claim,level", [
    (["Kabel 14", ",", "50 m"], 1, 3, "14,50 m", 14.5, "B"),
    (["Kabel 14", ",", "50 m"], 1, 3, "14,50 m", 50, "A"),
    (["Kabel 14", ",", "50 m"], 3, 3, "50 m", 50, "A"),
    (["Kabel 14", ".", "50 m"], 1, 1, "14", 14, "A"),
    (["Kabel 14.", "50 m"], 1, 2, "14.50 m", 14.5, "B"),
    (["Kabel 14", ",50 m"], 2, 2, "50 m", 50, "A"),
    (["E 12 345 67"], 1, 1, "67", 67, "A"),
    (["E 12", "345", "67"], 3, 3, "67", 67, "A"),
    (["67 kr", "67 m"], 2, 2, "67 m", 67, "B"),
    (["Belopp 12", ",", "67 kr"], 1, 1, "12", 12, "A"),
    (["A5: 67 (kr)"], 1, 1, "67", 67, "A"),
])
def test_a_clipped_quote_can_highlight_but_only_the_complete_quantity_supports_work_and_answers(
        boxes, first, last, quote, claim, level):
    lines = {"D1": [adjacent_boxes(*boxes)]}
    r = dict(REF, line=first, endLine=last, q=quote)
    draft = {"posts": [{"nr": "1.1", "sec": "1", "q": claim, "unit": "m", "t": 2, "lvl": "B", "refs": [r]}],
             "products": [{**PRODUCT, "q": claim, "lvl": "B", "refs": [r]}],
             "tallies": [{**TALLY, "n": claim, "refs": [r], "src": r, "guide": None}],
             "form": [{"kind": "number", "label": "Antal", "refs": [r], "answer": {"value": str(claim), "refs": [r]}}]}
    bundle, report, _ = build(draft, {"files": []}, lines, "test", "", {}, {})
    assert not report["dropped"] and report["hours_by_lvl"] == {level: 2 * claim}
    assert bundle["products"][0]["lvl"] == bundle["tables"][0]["rows"][0]["lvl"] == level
    assert report["form"]["filled"] == int(level == "B")


@pytest.mark.parametrize("line,quote,rate,level", [
    (3, "5 %", .05, "A"), (1, "0,5 %", .05, "A"), (1, "0,5 %", .005, "B"),
])
def test_split_percentage_punctuation_cannot_change_a_rate(line, quote, rate, level):
    lines = {"D1": [adjacent_boxes("Tillägg 0", ",", "5 %")]}
    r = dict(REF, line=line, endLine=3, q=quote)
    base = {"nr": "1.1", "sec": "1", "q": 10, "unit": "st", "t": 2, "lvl": "A"}
    extra = dict(base, nr="1.2", q=None, unit="%", t=rate, lvl="B", pctOf={"posts": ["1.1"]}, refs=[r])
    bundle, report, _ = build({"posts": [base, extra]}, {"files": []}, lines, "test", "", {}, {})
    assert bundle["posts"][1]["lvl"] == level and not report["dropped"]


@pytest.mark.parametrize("quote", ["L1", "XL1"])
def test_a_cropped_drawing_label_cannot_name_another_label(quote):
    labels = {"D1": {"1": {"L1": [[i, i] for i in range(12)], "XL1": [[5, 6]]}}}
    items, report, flags = count_example("XL1", 12, labels=labels, level="R", quote=quote)
    assert [r["lvl"] for r in items] == ["A"] * 4
    assert report["hours_by_lvl"] == {"A": 24} and not report["dropped"]
    assert bool(items[0]["qtyRefs"][0].get("partialLabel")) == (quote == "L1")
    assert len(flags) == int(quote == "XL1")
    assert items[2]["cells"].get("drawn") == (1 if quote == "XL1" else None)


def test_legacy_unaddressed_quantity_and_article_outcomes_stay_unchanged():
    text = "Antal 12 st, längd 345 m, grupp 67"
    r = {"d": "D1", "p": 1, "q": text}
    lines = {"D1": [page(text)]}
    post = {"nr": "1.1", "sec": "1", "q": 14, "unit": "st", "t": 2, "lvl": "B", "refs": [r]}
    product = {**PRODUCT, "lvl": "B", "q": 14, "enr": "12 345 67", "refs": [r]}
    tally = {**TALLY, "n": 14, "src": r, "refs": [], "guide": None}
    draft = {"posts": [post], "products": [product], "tallies": [tally]}
    _, report, _ = build(draft, {"files": []}, lines, "test", "", {}, {})
    assert report["hours_by_lvl"] == {"B": 28} and report["enr"]["kept"] == report["counts"]["stated"] == 1
    assert "quantity_checks" not in report


@pytest.mark.parametrize("pieces,masked", [
    (["A6: Tillägg 56789", "kr per lag"], ["A6: Tillägg [belopp maskerat]", "kr per lag"]),
    (["C6: SEK", "72434"], ["C6: SEK", "[belopp maskerat]"]),
    (["H8: kr 92", "573,00"], ["H8: kr [belopp maskerat]", "[belopp maskerat]"]),
    (["C8: 89", "123", "SEK"], ["C8: [belopp maskerat]", "[belopp maskerat]", "SEK"]),
    (["A1: Pris kr", "A2: 2 krav i 3 sektioner"], ["A1: Pris kr", "A2: 2 krav i 3 sektioner"]),
])
def test_workbook_wrapping_preserves_visible_and_original_source_positions(pieces, masked):
    pages = [page("Blad: Pris", *pieces)]
    view = workbook_boxes(pages)
    assert view == [page("Blad: Pris", *masked)]
    assert pages == [page("Blad: Pris", *pieces)]
    lines = {"D1": pages}
    for i, j in [(0, len(pieces)), *((k, k + 1) for k in range(len(pieces)))]:
        r = dict(REF, line=2 + i, endLine=1 + j, q="\n".join(masked[i:j]))
        data = {"krav": [{"refs": [r]}]}
        assert resolve(data, lines, ALLOWED, "list-1", redacted=frozenset(lines)) == (data, [])
        assert place(r, lines) == (1, "\n".join(pieces[i:j]))


def test_carry_a_price_across_a_repeated_heading_and_preserve_both_page_numbers():
    pages = [page("Blad: Bud", "A6: Belopp 56789"), page("Blad: Bud", "kr för arbetet")]
    assert workbook_boxes(pages) == [page("Blad: Bud", "A6: Belopp [belopp maskerat]"), pages[1]]
    r = dict(REF, line=2, endLine=2, q="Belopp [belopp maskerat]")
    assert place(r, {"D1": pages}) == (1, "Belopp 56789")


@pytest.mark.parametrize("text", [
    "SEK 72434", "kr72434", "KR    72434", "72434 kr", "72434\nSEK", "SEK -72 434,50", "7\u00ad2434 kr",
])
def test_amounts_are_masked_in_dynamic_text_and_in_numbered_workbook_boxes(text):
    shown = WORKBOOK_AMOUNT.sub("[belopp maskerat]", "Pris " + text + ".xlsx")
    assert "[belopp maskerat]" in shown and all(not c.isdigit() for c in shown)


def test_a_failed_tally_source_explains_the_assumption_without_losing_the_number():
    bundle, report = final({"tallies": [{**TALLY, "n": 14, "src": WRONG, "refs": []}]})
    row = bundle["tables"][0]["rows"][0]
    assert row["lvl"] == "A" and row["cells"]["n"] == 14
    assert report["quantity_checks"] == [{"kind": "counts", "item": "n1", "why": row["quantityReason"]}]


def test_an_independent_count_of_one_cell_cannot_confirm_a_different_total_in_the_same_row():
    labels = {"D1": {"1": {"L1": [[1, 2], [4, 5]]}}}
    row = {"id": "T1", "lvl": "R", "refs": [REF], "cells": {"value": 14, "other": 2}}
    bundle, report = final({"tables": [{"id": "shared", "rows": [row]}]}, labels)
    assert bundle["tables"][0]["rows"][0]["lvl"] == "A"
    assert report["quantity_checks"][0]["item"] == "T1"
