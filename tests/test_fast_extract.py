"""Invented pages only. Exercise the boundary between the stored answer and the ordinary source checks."""
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_evidence import check_schema, page

from pipeline import evidence, fast_extract, integrated
from pipeline.operations import shape

TASKS = ("extract_fast", "drawing")


@pytest.mark.parametrize("kind,layout", [
    ("pdf", {"drawing": True}), ("pdf", {"labels": {"F8": [[5, 6]]}}),
    ("pdf", {"w": 595, "h": 420}), ("pdf", {"w": 420, "h": 595, "ocr": True}),
    ("pdf", {"w": 1190, "h": 842}), ("pdf", {"w": 842, "h": 1190}), ("image", {}),
])
def test_one_visual_page_routes_the_group_but_not_its_plain_sibling_after_a_split(kind, layout):
    data = {"files": [
        {"id": "D1", "name": "Ritning.pdf", "kind": "pdf",
         "pages": [{"p": 1, "w": 595, "h": 842, "text": "Se ritning."},
                   {"p": 2, "text": "", **layout}]},
        {"id": "D2", "name": "A", "kind": kind, "pages": [{"p": 1, "text": "", **layout}]},
    ]}
    lines = {"D1": [page("Se ritning."), page("Kort")], "D2": [page("Något helt annat")]}
    first, second, other = ("D1", 1), ("D1", 2), ("D2", 1)
    for intake in (data, integrated.numbered_intake(data, lines, False)):
        assert fast_extract.task((first,), intake) == "extract_fast"
        assert fast_extract.task((first, other), intake) == "drawing"
        assert fast_extract.task((other,), intake) == "drawing"
        if kind == "pdf":
            assert fast_extract.task((second,), intake) == "drawing"
            assert fast_extract.task((first, second), intake) == "drawing"


@pytest.mark.parametrize("quality", [False, True])
def test_instructions_retain_responsibilities_and_cover_unmarked_drawings_and_mixed_groups(quality):
    ordinary, drawing = (fast_extract.instruction(task, integrated.EXTRACT, quality=quality) for task in TASKS)
    assert ordinary != drawing and "zon för zon" in drawing
    assert "Hittar du en ritning" in ordinary and "vanlig text" in drawing
    assert "Sätt guide till null" in drawing and "Utelämna guide" in ordinary
    assert ("hela raden i src" in ordinary) == quality and "hela raden i src" not in drawing
    assert evidence.schema("drawing") != evidence.schema("extract_fast")
    for prompt in (ordinary, drawing):
        assert "pages med p" not in prompt and "posts tom" not in prompt
        assert "hela den mening" in prompt and "elentreprenörens del" in prompt
        assert "d, p, line, endLine och q" in prompt and "numrerade sidtexten" in prompt
        assert "sidor utan krav" in prompt and "en enda kort, konkret summary" in prompt
        assert ("also" in prompt) == (not quality) and "skilda celler" in prompt
        if quality:
            assert "artikelnummer" in prompt and "per rum" in prompt and "sidbyte" in prompt
            assert "undantag" in prompt and "egna refs" in prompt
        for category in ("arbete", "material", "villkor", "huvudentreprenör", "annans", "produktdata", "ritningsnot"):
            assert category + ":" in prompt
    if quality:
        assert "stråk" in drawing and "teckenförklaring" in drawing


BATCH = (("D1", 1), ("D1", 2), ("D2", 1))
LINES = {"D1": [page("Leverera, montera och prova", "3 st F8 på plan 5.", "F8", "F8"),
                page("Ritningen är endast vägledande.")],
         "D2": [page("Bygg ordnar infästning.", "Svar")]}
WORK = {"d": "D1", "p": 1, "line": 1, "endLine": 2, "q": "Leverera, montera och prova\n3 st F8 på plan 5."}
GUIDE = {"d": "D1", "p": 2, "line": 1, "endLine": 1, "q": "Ritningen är endast vägledande."}
OTHER = {"d": "D2", "p": 1, "line": 1, "endLine": 1, "q": "Bygg ordnar infästning."}
SYMBOLS = [dict(WORK, line=i, endLine=i, q="F8") for i in (3, 4)]
RAW = {
    "krav": [
        {"refs": [WORK], "text": "Leverera F8", "cat": "material",
         "also": [{"text": "Montera F8", "cat": "arbete"}, {"text": "Prova F8", "cat": "arbete"}]},
        {"refs": [GUIDE], "text": "Vägledande ritning", "cat": "villkor"},
        {"refs": [OTHER], "text": "Bygg ordnar infästning", "cat": "annans"},
    ],
    "docs": [
        {"id": "D2", "name": "Svar", "short": "S", "group": "AF", "type": "Blankett", "relevant": True},
        {"id": "D1", "name": "Plan", "short": "P", "group": "El", "type": "Ritning", "relevant": True,
         "sheet": {"code": "B", "title": "Plan fem", "scale": "1:50", "size": "A4"}},
    ],
    "sidor": [
        {"d": "D1", "p": 1, "summary": "F8 på plan 5", "bild": True, "form": False},
        {"d": "D1", "p": 2, "summary": "Vägledning för plan 5", "bild": False, "form": False},
        {"d": "D2", "p": 1, "summary": "Infästning och svar", "bild": True, "form": True},
    ],
    "tallies": [
        {"what": "F8 på plan 5", "n": 3, "how": "Angivet", "src": WORK, "refs": [], "guide": None},
        {"what": "F8 på plan 5", "n": 2, "how": "Räknade symboler", "src": None, "refs": SYMBOLS, "guide": GUIDE},
        {"what": "Infästningar", "n": None, "how": "Ej angivet", "src": None, "refs": [OTHER], "guide": None},
    ],
}


@pytest.mark.parametrize("task", TASKS)
def test_quality_requires_independent_evidence_even_for_adjacent_rows_with_a_shared_source(task):
    spec = evidence.schema(task, quality=True)
    check_schema(spec)
    assert "also" not in spec["properties"]["krav"]["items"]["properties"]
    with pytest.raises(ValueError):
        shape(RAW, spec)
    # One common clause legitimately requires three actions. All three still have explicit refs.
    expanded = fast_extract.expand(task, RAW)
    raw = fast_extract.compact(task, expanded, quality=True)
    shape(raw, spec)
    assert fast_extract.expand(task, raw) == expanded
    assert all(r["refs"] == [WORK] for r in raw["krav"][:3])
    # A bad line on the second claim cannot borrow the first one's placement.
    raw["krav"][1]["refs"][0]["q"] = "Fel"
    checked, dropped = evidence.resolve(fast_extract.expand(task, raw), LINES, frozenset(BATCH), "list-1")
    assert len(dropped) == 1
    assert [r["refs"] for r in checked["krav"][:3]] == [[WORK], [], [WORK]]
    del raw["krav"][1]["refs"]
    with pytest.raises(ValueError):
        shape(raw, spec)
    shape(RAW, evidence.schema(task))  # stored replies keep the original contract


def test_quality_decodes_only_markers_copied_at_the_printed_breaks(tmp_path):
    from eval.sources import page_breaks

    data = {"files": [{"id": "D1", "name": "Krav.pdf", "kind": "pdf", "pages": [{"p": 1}]}]}
    lines = {"D1": [page("Montera", "3 st F8", "i hallen ", "[4] Ingår")]}
    marked = "Montera\n[2] 3 st F8\n[3] i hallen"
    ref = dict(WORK, endLine=3, q=marked)
    clean = "Montera\n3 st F8\ni hallen"
    printed = dict(ref, q=clean)
    literal = dict(ref, line=3, endLine=4, q="i hallen \n[4] Ingår")
    bad = [dict(ref, q=marked.replace(a, b)) for a, b in
           [("[3]", "[2]"), ("3 st", "4 st"), ("3 st", "3 St"), ("F8\n[3] i", "F\n[3] 8 i")]]
    bad.extend([dict(ref, endLine=4), dict(ref, q="Montera\n[2] 3 st F8 i hallen"), dict(ref, q=marked + "  ")])
    raw = {"docs": [RAW["docs"][1]], "sidor": RAW["sidor"][:1],
           "krav": [dict(RAW["krav"][1], refs=[dict(ref, q=marked + " "), literal, *bad])],
           "tallies": [dict(RAW["tallies"][0], src=ref)]}
    settings = {"fast": True, "quality": True, "extract_thinking": "low"}
    reader = integrated.Reader(tmp_path, data, "test", "low", stored=True, integrated=settings)
    calls = {}

    class Local(integrated.Operations):
        def operation(self, index, step, model, request, takes, check, *args, **kwargs):
            calls[step] = {"request": request}
            return check(raw)

    ops = Local(reader, lines)
    answer = integrated.extract(ops, 1, BATCH[:1], settings)[0][1]
    assert answer["krav"][0]["refs"] == [printed, literal] and answer["tallies"][0]["src"] == printed
    assert [r["ref"] for r in ops.dropped["list-1"]] == bad
    expanded = fast_extract.expand("extract_fast", raw)
    page_breaks(calls, {"list-1": expanded}, data, lines)
    assert expanded["krav"][0]["refs"] == [dict(printed, q=clean + " "), literal, *bad]
    assert expanded["tallies"][0]["src"] == printed
    assert raw["tallies"][0]["src"]["q"] == marked

    # Rebuild earlier quality reads with the rules in their saved request.
    calls["list-1"]["request"]["contents"][0]["parts"][-1]["text"] = "Tidigare läsning"
    saved = tmp_path / "list.json"
    saved.write_text(json.dumps(calls["list-1"]))
    reader.found["list-1"] = saved
    old = integrated.extract(ops, 1, BATCH[:1], settings)[0][1]
    assert old["krav"][0]["refs"] == [literal] and old["tallies"][0]["quantityReason"]


def test_marker_copies_cannot_rescue_ambiguous_partial_out_of_scope_or_workbook_evidence():
    for left, right, q, pages, workbooks in [
        ("XXX", "XXX", "XX\n[2] XX", BATCH, set()),
        ("ABC", "ABCABCX", "\n[2] ABCABC", BATCH, set()),
        ("ABCABC", "ABC", "ABCABC\n[2] ", BATCH, set()),
        ("Rum", "124 uttag", "Rum\n[2] 12", BATCH, set()),
        ("Rum", "124 uttag", "Rum\n[2] 124", BATCH[1:], set()),
        ("Rum", "124 kr", "Rum\n[2] 124 kr", BATCH, {"D1"}),
    ]:
        answer = {"krav": [{"refs": [dict(WORK, q=q)]}], "tallies": []}
        fast_extract.restore_markers(answer, {"D1": [page(left, right)]}, pages, workbooks)
        assert answer["krav"][0]["refs"][0]["q"] == q


@pytest.mark.parametrize("task", TASKS)
def test_raw_schema_expansion_and_checked_list_keep_every_obligation_and_every_source(task):
    raw = json.loads(json.dumps(RAW))
    spec = evidence.schema(task)
    check_schema(spec)
    shape(raw, spec)
    assert set(spec["required"]) == set(RAW)
    assert "pages" not in spec["properties"]["docs"]["items"]["properties"]
    spec["properties"].clear()
    shape(raw, evidence.schema(task))

    expanded = fast_extract.expand(task, raw)
    shape(expanded, evidence.schema("extract"))
    checked, dropped = evidence.resolve(expanded, LINES, frozenset(BATCH), "list-1")
    integrated.check_group(checked, BATCH)
    assert not dropped and checked == expanded
    assert checked["sidor"] == RAW["sidor"]
    assert checked["docs"] == [
        dict(RAW["docs"][0], pages=[{"p": 1, "summary": "Infästning och svar"}]),
        dict(RAW["docs"][1], pages=[{"p": 1, "summary": "F8 på plan 5"}, {"p": 2, "summary": "Vägledning för plan 5"}]),
    ]
    assert checked["krav"] == [{"text": verb + " F8", "cat": cat, "refs": [WORK]} for verb, cat in
                               [("Leverera", "material"), ("Montera", "arbete"), ("Prova", "arbete")]] + RAW["krav"][1:]
    assert checked["tallies"] == [dict(t, posts=[]) for t in RAW["tallies"]]
    expanded["krav"][1]["refs"][0]["q"] = "Fel"
    expanded["docs"][1]["sheet"]["code"] = "Fel"
    assert expanded["krav"][0]["refs"] == [WORK] and raw == RAW


@pytest.mark.parametrize("task", TASKS)
def test_offline_compaction_normalizes_only_the_repeated_summary_and_round_trips_in_order(task):
    expected = fast_extract.expand(task, RAW)
    expected["krav"] += [{"text": "Senare hänvisning", "cat": "arbete", "refs": [WORK]},
                         {"text": "Annan plats", "cat": "arbete", "refs": [WORK, OTHER]}]
    original = deepcopy(expected)
    original["docs"][1]["pages"][0]["summary"] = "Annan sammanfattning"
    before = deepcopy(original)
    raw = fast_extract.compact(task, original)
    assert original == before
    shape(raw, evidence.schema(task))
    assert len(json.dumps(raw, ensure_ascii=False)) < len(json.dumps(original, ensure_ascii=False))
    assert raw["sidor"] == original["sidor"] and all("pages" not in d for d in raw["docs"])
    assert ("guide" in raw["tallies"][0]) == (task == "drawing")
    assert fast_extract.expand(task, raw) == expected


@pytest.mark.parametrize("task", TASKS)
def test_inexact_shared_quotes_missing_evidence_and_bad_count_sources_still_fail_per_occurrence(task):
    raw = json.loads(json.dumps(RAW))
    wrong = dict(WORK, q=WORK["q"].replace("3", "7"))
    raw["krav"][0]["refs"] = [wrong]
    raw["krav"][-1]["refs"] = []
    raw["tallies"][0]["src"] = wrong
    raw["tallies"][1]["guide"] = dict(GUIDE, d="D3")
    raw["tallies"][1]["refs"][0]["endLine"] = 4
    shape(raw, evidence.schema(task))
    checked, dropped = evidence.resolve(fast_extract.expand(task, raw), LINES, frozenset(BATCH), "list-1")
    assert [r["ref"] for r in dropped] == [wrong] * 3 + [None, wrong, raw["tallies"][1]["refs"][0],
                                                        raw["tallies"][1]["guide"]]
    assert [r["refs"] for r in checked["krav"]] == [[], [], [], [GUIDE], []]
    stated, counted, _ = checked["tallies"]
    assert stated["n"] == 3 and "src" not in stated and stated["quantityReason"]
    assert counted["refs"] == SYMBOLS[1:] and "guide" not in counted


@pytest.mark.parametrize("section,key,bad", [
    ("krav", "refs", [dict(WORK, p=True)]), ("krav", "refs", [dict(WORK, line="1")]),
    ("krav", "refs", [dict(WORK, endLine=1.5)]), ("krav", "refs", [dict(WORK, q=None)]),
    ("krav", "also", [{"text": "X", "cat": "okänd"}]), ("docs", "pages", []),
    ("sidor", "bild", 1), ("sidor", "form", None), ("tallies", "posts", []),
    ("tallies", "guide", {"q": "X"}), ("tallies", "src", dict(WORK, line=False)), ("tallies", "n", True),
])
def test_compact_schema_rejects_malformed_and_unexpected_fields(section, key, bad):
    raw = deepcopy(RAW)
    raw[section][0][key] = bad
    for task in TASKS:
        with pytest.raises(ValueError):
            shape(raw, evidence.schema(task))


def test_missing_pages_and_nonempty_links_cannot_be_hidden_by_conversion():
    raw = deepcopy(RAW)
    del raw["tallies"][0]["guide"]
    with pytest.raises(ValueError):
        shape(raw, evidence.schema("drawing"))
    raw = deepcopy(RAW)
    raw["sidor"].pop()
    with pytest.raises(ValueError):
        integrated.check_group(fast_extract.expand("extract_fast", raw), BATCH)
    canonical = fast_extract.expand("drawing", RAW)
    canonical["tallies"][0]["posts"] = ["K1"]
    with pytest.raises(ValueError):
        fast_extract.compact("drawing", canonical)
    canonical["tallies"][0]["posts"] = []
    canonical["docs"][0]["pages"].clear()
    with pytest.raises(ValueError):
        fast_extract.compact("drawing", canonical)


CONTINUED = (("D1", 2), ("D1", 3))
TAIL = {"d": "D1", "p": 1, "line": 2, "endLine": 3, "q": "Leverera följande\nföre första provet."}
HERE = {"d": "D1", "p": 2, "line": 1, "endLine": 1, "q": "Mätprotokoll"}


@pytest.fixture
def continuation():
    data = {"files": [{"id": "D1", "name": "Krav.pdf", "kind": "pdf", "pages": [{"p": i} for i in range(1, 4)]}]}
    lines = {"D1": [page("Rubrik", "Leverera följande", "före första provet."), page("Mätprotokoll"), page("Annat")]}
    return data, lines


def test_boundary_quote_skips_other_formats_copies_images_and_repeated_footers(continuation):
    data, lines = continuation
    assert fast_extract.page_break(CONTINUED, data, lines) == TAIL
    assert fast_extract.page_break((("D1", 1),), data, lines) is None
    for kind in ("xlsx", "image", "csv"):
        assert fast_extract.page_break(CONTINUED, {"files": [dict(data["files"][0], kind=kind)]}, lines) is None
    for index in (0, 1):
        for key in ("ocr", "drawing", "original", "duplicate_of"):
            altered = deepcopy(data)
            altered["files"][0]["pages"][index][key] = True
            assert fast_extract.page_break(CONTINUED, altered, lines) is None
    lines["D1"][2] = lines["D1"][0][1:]
    assert fast_extract.page_break(CONTINUED, data, lines) is None


@pytest.mark.parametrize("tail,following", [
    ([], "Annat"), ([" ", " "], "Annat"), (["Två", "å" * 128], "Annat"),
    (["Belopp", "125 000 kr"], "Annat"), (["SEK", "125 000", "Annat"], "Annat"),
    (["Belopp", "125 000"], "kr"),
])
def test_boundary_excludes_empty_oversized_and_even_partly_masked_text(continuation, tail, following):
    data, lines = continuation
    lines["D1"][:2] = [page(*tail), page(following)]
    assert fast_extract.page_break(CONTINUED, data, lines) is None


@pytest.mark.parametrize("quality", [False, True])
def test_exact_boundary_ref_must_accompany_checked_first_page_evidence_only(continuation, quality, tmp_path):
    data, lines = continuation
    settings = {"fast": True, "quality": quality, "extract_thinking": "low"}
    reader = integrated.Reader(tmp_path, integrated.numbered_intake(data, lines, False), "test", "low",
                               stored=True, integrated=settings)
    reply = {"docs": [RAW["docs"][1]], "sidor": [dict(RAW["sidor"][1], p=p) for _, p in CONTINUED],
             "krav": [{"cat": "arbete", "text": "Lämna mätprotokoll före första provet.", "refs": [TAIL, HERE]}],
             "tallies": []}

    class Local(integrated.Operations):
        def operation(self, index, step, model, request, takes, check, *args, **kwargs):
            parts = request["contents"][0]["parts"]
            assert parts[1:-1] == ([integrated.part("SIDBYTE", {"refs": [TAIL]})] if quality else [])
            assert ("SIDBYTE" in parts[-1]["text"]) == quality
            return check(deepcopy(reply))

    ops = Local(reader, lines)

    def extract():
        return integrated.extract(ops, 1, CONTINUED, settings)[0][1]

    answer = extract()
    assert answer["sidor"] == reply["sidor"]
    assert answer["krav"][0]["refs"] == ([TAIL, HERE] if quality else [HERE])
    if not quality:
        assert ops.dropped["list-1"][0]["ref"] == TAIL
        return
    assert not ops.dropped["list-1"]
    refs = reply["krav"][0]["refs"]
    refs[0] = dict(TAIL, line=3, q="före första provet.")
    with pytest.raises(evidence.ChangedCitation):
        extract()
    refs[:] = [TAIL, HERE, TAIL]
    with pytest.raises(ValueError):
        extract()
    for other in ([], [dict(HERE, q="Fel")], [dict(HERE, p=3, q="Annat")]):
        refs[:] = [TAIL, *other]
        with pytest.raises(ValueError):
            extract()
    refs[:] = [HERE]
    reply["tallies"] = [dict(RAW["tallies"][0], src=TAIL)]
    with pytest.raises(ValueError):
        extract()
