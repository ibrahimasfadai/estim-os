"""Printed row context belongs to a requirement. It must not change its evidence or its price."""
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import fast_extract as fast
from pipeline.operations import citations


def record(code, top):
    return [[5, top, 4, 1, code], [15, top, 15, 1, "Exempelvara"], [15, top + 2, 15, 1, "Artikel 123"],
            [40, top, 12, 1, "20 W"], [70, top, 20, 1, "Monteras i hall."], [70, top + 2, 14, 1, "Extra fäste"]]


def printed(page, start, end):
    return {"d": "A", "p": 1, "line": start, "endLine": end,
            "q": "\n".join(b[4] for b in page[start - 1:end]).strip()}


PAGE = record("X1", 10) + record("X10", 35)
DATA = {"files": [{"id": "A", "kind": "pdf", "pages": [{"p": 1}]}]}
PAGES = (("A", 1),)


def candidates(page, data=DATA):
    return fast.table_rows(PAGES, data, {"A": [page]})


def requirement(page=PAGE):
    return {"text": "Montera X1 i hallen", "cat": "arbete", "refs": [printed(page, 5, 5)]}


def test_only_the_quoted_printed_row_follows_the_requirement():
    row = requirement()
    before = deepcopy(row)
    hints = candidates(PAGE)
    result = fast.row_context(row, hints)
    assert result is not None
    assert result == printed(PAGE, 1, 6)
    assert row == before
    assert citations(dict(row, rowContext=result)) == citations(row)
    assert "X10" not in result["q"]
    material = dict(row, cat="material", text="X1 Exempelvara", refs=[printed(PAGE, 2, 2)])
    data = dict(row, cat="produktdata", text="X10 20 W", refs=[printed(PAGE, 10, 10)])
    assert fast.row_context(material, hints) == printed(PAGE, 1, 6)
    assert fast.row_context(data, hints) == printed(PAGE, 7, 12)
    assert fast.row_context(dict(row, text="Montera X10 i hallen"), hints) is None
    assert fast.row_context(dict(row, refs=[]), hints) is None
    assert fast.row_context(dict(row, refs=[printed(PAGE, 5, 5), printed(PAGE, 11, 11)]), hints) is None
    assert fast.row_context(dict(row, refs=[dict(row["refs"][0], q="Monteras")]), hints) is None


def test_wrapped_key_requires_the_entire_label_and_excludes_the_footer():
    page = deepcopy(PAGE)
    page[0][4] += "/"
    page.insert(1, [5, 12, 4, 1, "X2"])
    page.append([5, 58, 64, 1, "Sidfot"])
    row = dict(requirement(), refs=[printed(page, 6, 6)])
    hints = candidates(page)
    assert fast.row_context(row, hints) is None
    assert fast.row_context(dict(row, text="Montera X1/X2"), hints) == printed(page, 1, 7)
    assert fast.row_context(dict(row, text="Montera X10", refs=[printed(page, 12, 12)]), hints) == printed(page, 8, 13)


@pytest.mark.parametrize("kind,patch", [
    ("xlsx", {}), ("image", {}), ("pdf", {"original": ("B", 3)}), ("pdf", {"ocr": True}),
    ("pdf", {"drawing": True}), ("pdf", {"labels": {"X1": [0]}}), ("pdf", {"duplicate_of": "A p1"}),
])
def test_ignore_non_original_or_visual_pages(kind, patch):
    assert not candidates(PAGE, {"files": [{"id": "A", "kind": kind, "pages": [{"p": 1, **patch}]}]})


@pytest.mark.parametrize("case", ["one", "offset", "repeat", "long", "blank", "invisible", "amount", "overlap"])
def test_ambiguous_unreadable_or_unbounded_layout_never_promoted(case):
    page = deepcopy(PAGE)
    if case == "one":
        page = page[:6]
    elif case == "offset":
        page[6][0] += 3
    elif case == "repeat":
        page[6][4] = "X1"
    elif case == "long":
        page[2][4] *= 100
    elif case == "blank":
        page[2][4] = " "
    elif case == "invisible":
        page[2][3] = 0
    elif case == "amount":
        page[2][4] = "Pris 555 kr"
    else:
        page[6][1] = 10
    assert not fast.row_context(requirement(), candidates(page))


@pytest.mark.parametrize("quality", [True, False])
def test_context_is_built_after_verification_and_cannot_replace_the_source(tmp_path, quality):
    from pipeline import integrated

    lines = {"A": [PAGE]}
    data = deepcopy(DATA)
    data["files"][0]["name"] = "Produkter.pdf"
    settings = {"fast": True, "quality": quality, "extract_thinking": "low"}
    reader = integrated.Reader(tmp_path, integrated.numbered_intake(data, lines, False), "test", "low",
                               stored=True, integrated=settings)
    reply = {"docs": [{"id": "A", "name": "Artiklar", "short": "A", "group": "EL", "type": "Lista", "relevant": True}],
             "sidor": [{"d": "A", "p": 1, "summary": "Artiklar", "bild": False, "form": False}],
             "krav": [requirement()], "tallies": []}

    class Local(integrated.Operations):
        def operation(self, index, step, model, request, takes, check, *args, **kwargs):
            prompt = request["contents"][0]["parts"][-1]["text"]
            assert ("A s1 [1–6]" in prompt) == quality
            assert "Exempelvara" not in prompt
            return check(reply)

    ops = Local(reader, lines)

    def extract():
        return integrated.extract(ops, 1, PAGES, settings)[0][1]["krav"][0]

    checked = extract()
    assert checked.pop("rowContext", None) == (printed(PAGE, 1, 6) if quality else None)
    assert checked == reply["krav"][0] == requirement()
    reply["sidor"][0]["form"] = True
    assert extract() == requirement()
    reply["sidor"][0]["form"] = False
    reply["krav"][0]["refs"].append(dict(printed(PAGE, 3, 3), q="Artikel 999"))
    other = dict(requirement(), text="Montera X10 i hallen", refs=[printed(PAGE, 11, 11)])
    reply["krav"].append(other)
    assert extract() == requirement()
    assert len(ops.dropped["list-1"]) == 1
    valid = integrated.extract(ops, 1, PAGES, settings)[0][1]["krav"][1]
    assert valid == (dict(other, rowContext=printed(PAGE, 7, 12)) if quality else other)


def test_planner_and_delivery_must_keep_the_original_context_even_if_same_text_repeats():
    from eval.whole import fast_inputs
    from pipeline import evidence
    from pipeline.operations import part

    lines = {"A": [PAGE]}
    row = dict(requirement(), id="K1", rowContext=printed(PAGE, 1, 6))
    page = {"d": "A", "p": 1, "summary": "Artiklar", "bild": False, "form": False}
    answers = {"list-1": {"sidor": [page], "krav": [requirement()], "tallies": []}, "frame": {}}

    def verify(sent, delivered):
        parts = [{"text": ""}, part("KRAV", [sent]), part("RÅD", {}), part("ANTAL", []),
                 part("SIDOR", [page]), {"text": ""}]
        config = {"responseSchema": evidence.schema("frame", quality=True, legacy_frame=True)}
        calls = {"frame": {"request": {"contents": [{"parts": parts}], "generationConfig": config}}}
        return fast_inputs(calls, answers, {}, lines, set(), set(), quality=True, intake=DATA, final=[delivered])

    assert verify(row, row)
    for other in (dict(requirement(), id="K1"), dict(row, rowContext=printed(PAGE, 7, 12)),
                  dict(row, rowContext=dict(printed(PAGE, 1, 6), p=True))):
        assert not verify(row, other)
        assert not verify(other, row)
        assert not verify(other, other)
