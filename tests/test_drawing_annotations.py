"""Drawing hints show places to read. They do not claim a type, charge, length or count."""
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.sources import drawing_trace
from pipeline import evidence
from pipeline import fast_extract as fast

PAGE = [[25, 30, 2, .5, "ZZ 250"], [25, 30.7, 4, .5, "Z=1200 mm"],
        [25, 61, 4, .5, "LODRÄT ZZ 250"], [25, 61.7, 6, .5, "Z=1200 till 2400 mm"],
        [60, 54, 2, .5, "XX 50"], [60, 54.7, 4, .5, "Z=800 mm"],
        [92, 3, 5, .5, "ZZ = Lång förklaring"], [92, 7, 5, .5, "YY=Annan förklaring"]]


def hint(page, kind="pdf", *, marks=None, **kwargs):
    current = kwargs.pop("current", True)
    meta = {"p": 1, "w": 1600, "h": 800, "drawing": True, **kwargs}
    data = {"files": [{"id": "A", "kind": kind, "pages": [meta]}]}
    return fast.drawing_hint((("A", 1),), data, {"A": [page]}, current=current, marks=marks)


def test_same_sheet_pairs_preserve_positions_and_whole_rows_without_interpreting_symbols():
    result = hint(PAGE)
    assert "A s1" in result
    assert "[7] → [1–2] (25.0,30.0), [3–4] (25.0,61.0)" in result
    assert "? → [5–6] (60.0,54.0)" in result and "[8] → ?" in result
    assert "ZZ" not in result and "1200" not in result and "Lång" not in result
    assert len(result.encode()) <= 2048


def test_a_stray_number_distant_equation_and_legend_text_leave_the_later_pair():
    page = [[25, 10, 2, .5, "250"], [25, 10.7, 4, .5, "Z=900 mm"],
            [25, 15, 2, .5, "ZZ 200"], [25, 17, 4, .5, "Z=800 mm"],
            [91, 20, 2, .5, "ZZ 100"], [91, 20.7, 4, .5, "Z=600 mm"], *PAGE[:2], *PAGE[-2:]]
    result = hint(page)
    assert "[9] → [7–8]" in result
    assert all(pair not in result for pair in ("[1–2]", "[3–4]", "[5–6]"))


@pytest.mark.parametrize("kwargs", [
    {"drawing": False}, {"ocr": True}, {"kind": "image"}, {"original": ("B", 2)}, {"duplicate_of": "C p1"},
])
def test_plot_hints_only_on_original_native_drawing_pages(kwargs):
    assert not hint(PAGE, **kwargs)


@pytest.mark.parametrize("case", ["offset", "prefix", "unit", "conflict", "nearby", "same_position", "other_column"])
def test_ignore_unlinked_or_ambiguous_pairs(case):
    page = deepcopy(PAGE[:2] + PAGE[-2:])
    if case == "offset":
        page[1][0] += 3
    elif case == "prefix":
        page[0][4] = "ZZZ 250"
    elif case == "unit":
        page[0][4] = "ZZ 250 st"
    elif case == "conflict":
        page.append([92, 9, 3, .5, "ZZ = Annat"])
    elif case == "nearby":
        page[0][0] = page[1][0] = 92
    elif case == "same_position":
        page.append(page[0])
    else:
        page[-1][0] -= 50
    assert not hint(page)


def drawing_flags(tmp_path, page, rows, counts, quality=True):
    from pipeline import integrated

    lines = {"A": [page]}
    meta = {"p": 1, "w": 1600, "h": 800, "drawing": True}
    data = {"files": [{"id": "A", "name": "Plan.pdf", "kind": "pdf", "pages": [meta]}]}
    settings = {"fast": True, "quality": quality, "extract_thinking": "low"}
    reader = integrated.Reader(tmp_path, integrated.numbered_intake(data, lines, False), "test", "low",
                               stored=True, integrated=settings)
    reply = {"docs": [{"id": "A", "name": "Plan", "short": "A", "group": "EL", "type": "Ritning", "relevant": True}],
             "sidor": [{"d": "A", "p": 1, "summary": "Plan", "bild": True, "form": False}],
             "krav": rows, "tallies": counts}

    class Local(integrated.Operations):
        def operation(self, index, step, model, request, takes, check, *args, **kwargs):
            parts = request["contents"][0]["parts"]
            assert len(parts) == 2 and (hint(page) in parts[-1]["text"]) == quality
            return check(reply)

    ops = Local(reader, lines)
    answer = integrated.extract(ops, 1, (("A", 1),), settings)[0][1]
    assert answer == fast.expand("drawing", reply) and not ops.dropped["list-1"]
    existing = {"id": "drawing-A-1"}
    draft = dict(posts=[], aside=[], krav=[], tallies=[], flags=[existing], products=[], tables=[], checklist=[])
    integrated.closing.finalize(draft, {}, [], quality=quality, drawing_reviews=sorted(ops.drawing_reviews.items()))
    assert draft["flags"][0] == existing
    return draft["flags"][1:]


@pytest.mark.parametrize("quality", [True, False])
def test_only_quality_flags_uncited_marks_without_changing_work_or_counts(tmp_path, quality):
    page = deepcopy(PAGE + SYMBOL)
    page[5][4] = "Z=800 kr"  # masked amounts must never appear in a review
    pair = dict(d="A", p=1, line=1, endLine=2, q="ZZ 250\nZ=1200 mm")
    key = dict(d="A", p=1, line=7, endLine=7, q=page[6][4])
    flags = drawing_flags(tmp_path, page, [dict(cat="arbete", text="Montera", refs=[pair, key])], [], quality)
    assert len(flags) == int(quality)
    if quality:
        flag, = flags
        assert flag["id"] != "drawing-A-1" and flag["internal"] and not flag["posts"]
        assert [(r["line"], r["endLine"], r["q"]) for r in flag["refs"]] == [
            (7, 7, "ZZ = Lång förklaring"), (3, 4, "LODRÄT ZZ 250\nZ=1200 till 2400 mm"),
            (9, 9, "T9"), (10, 10, "Utförande vid entrén"), (11, 11, "T9"), (13, 13, "T9"),
        ]


def test_over_budget_does_not_send_a_partial_index():
    page = [[92, 3, 5, .5, "ZZ = Lång förklaring"], [92, 7, 5, .5, "YY=Annan förklaring"]]
    for x in range(5, 65, 5):
        for y in range(10, 90, 5):
            page.extend([[x, y, 2, .5, "ZZ 250"], [x, y + .7, 4, .5, "Z=1200 mm"]])
    assert not hint(page)


SYMBOL = [[90, 2, 1, .5, "T9"], [91.2, 2, 7, .5, "Utförande vid entrén"],
          [15, 30, 1, .5, "T9"], [15, 30, 1, .5, "T9"], [30, 20, 1, .5, "T9"], [90, 50, 1, .5, "T9"]]


def test_only_a_work_row_citing_the_full_position_and_legend_closes_its_review(tmp_path):
    key, note, copy, second = [dict(d="A", p=1, line=i, endLine=i, q=SYMBOL[i - 1][4]) for i in (1, 2, 4, 5)]
    count = dict(what="T9", n=2, how="Räknad", refs=[key, note, copy, second], src=None, guide=None)

    def work(*refs):
        return dict(cat="arbete", text="Montera", refs=list(refs))

    def pending(*rows):
        flags = drawing_flags(tmp_path, SYMBOL, list(rows), [count])
        return [r["line"] for f in flags for r in f["refs"]]

    assert pending() == [1, 2, 3, 5]
    assert pending(dict(work(key, note, copy, second), cat="annans")) == [1, 2, 3, 5]
    assert pending(work(key, note, second), work(copy)) == [1, 2, 3]
    assert pending(work(key, dict(note, q="Utförande"), copy, second)) == [1, 2, 3, 5]
    assert pending(work(key, note, copy)) == [1, 2, 5]  # 4 overprints 3
    assert not pending(work(key, note, copy), work(key, note, second))


def test_local_symbols_show_separate_lines_once_per_place_outside_the_legend():
    result = hint(SYMBOL)
    assert "[1] + [2] → [3] (15.0,30.0), [5] (30.0,20.0)\n" in result
    assert "T9" not in result and "entrén" not in result
    assert not hint(SYMBOL, current=False)
    assert not hint(SYMBOL[:2]) and not hint(SYMBOL[2:])
    for conflict in ([[91.3, 2, 5, .5, "Oklart"]], [[91.2, 50, 7, .5, "Annan förklaring"]],
                     [[16.2, 30, 7, .5, "Annan förklaring"], [16.3, 30, 2, .5, "Oklart"]],
                     [[15, 30, 1, .5, "Q4"]]):
        marks = []
        assert not hint(SYMBOL + conflict, marks=marks) and not marks


def test_large_symbol_group_never_truncates_or_displaces_the_route_clues():
    page = PAGE + SYMBOL[:2] + [[10, i / 5, 1, .5, "T9"] for i in range(400)]
    marks = []
    assert hint(page, marks=marks) == hint(PAGE) != ""
    review = fast.drawing_reviews(marks, {"krav": []}, {"A": [page]})
    assert [r["line"] for r in review["A", 1]] == [7, 1, 3, 5]


def test_mixed_request_keeps_each_position_with_its_own_legend_and_wrapped_note():
    sheet = [*SYMBOL[:2], [91.2, 2.7, 7, .5, "Läge 800 mm över golv"], *SYMBOL[2:]]
    other = deepcopy(sheet)
    other[2][4] = "Läge 900 mm över golv"
    other[3][0] = other[4][0] = 45
    data = {"files": [{"id": "A", "kind": "pdf",
                       "pages": [{"p": p, "w": 1600, "h": 800, "drawing": True} for p in (1, 2)]}]}
    lines = {"A": [sheet, other]}
    pages = (("A", 1), ("A", 2))
    marks = []
    prompt = fast.drawing_hint(pages, data, lines, marks=marks)
    for page, first_x in zip(pages, (15, 45), strict=True):
        alone = fast.drawing_hint((page,), data, lines)
        assert f"[1] + [2–3] → [4] ({first_x}.0,30.0), [6] (30.0,20.0)" in alone
        assert alone.split("A s")[1].strip() in prompt
    assert "800" not in prompt and "900" not in prompt
    # One example position and part of the description do not account for the rest.
    refs = [dict(d="A", p=1, line=i, endLine=i, q=sheet[i - 1][4]) for i in (1, 2, 5)]
    reviewed = fast.drawing_reviews(marks, {"krav": [dict(cat="arbete", refs=refs)]}, lines)
    assert [(r["line"], r["endLine"]) for r in reviewed["A", 1]] == [(1, 1), (2, 3), (4, 4), (6, 6)]
    assert [r["q"] for r in reviewed["A", 2]] == ["T9", "Utförande vid entrén\nLäge 900 mm över golv", "T9", "T9"]


def test_numbered_and_single_letter_keys_and_local_callouts_stay_on_the_sheet():
    sheet = [[90, 2, .2, .5, "7"], [91, 2, 7, .5, "Förbered för annan utförare"],
             [91, 2.7, 5, .5, "Två rör per läge"],
             [90, 5, .2, .5, "Z"], [91, 5, 6, .5, "Placera ovanför dörr"],
             [15, 30, .2, .5, "7"], [30, 20, .2, .5, "Z"],
             [45, 50, 9, .5, "Undantag vid trappan"], [45, 50.7, 8, .5, "Monteras vid 1200 mm"]]
    prompt = hint(sheet)
    assert "[1] + [2–3] → [6] (15.0,30.0)" in prompt
    assert "[4] + [5] → [7] (30.0,20.0)" in prompt
    assert "[8–9] (45.0,50.0)" in prompt
    assert not hint(sheet[:3] + sheet[5:6])  # an isolated number beside text is not a legend


def test_centered_number_and_joined_letters_keep_one_location_per_box_and_ignore_grid_and_superscript():
    page = [[90, 2.3, .2, .5, "6"], [91, 2, 7, .5, "Utförs av annan entreprenör"],
            [91, 2.7, 6, .5, "Inkl. anslutning"], [90, 5, .2, .5, "X"], [91, 5, 6, .5, "Fäste för belysning"],
            [20, 20, .1, .25, "6"], [30, 30, .4, .5, "XX"], [30, 40, .6, .5, "X X"],
            [45, 50, 2, .6, "Mått"], [47, 49.8, .2, .5, "6"], [23, 1, .3, .7, "X"]]
    prompt = hint(page)
    assert "[1] + [2–3] → [6] (20.0,20.0)\n" in prompt
    assert "[4] + [5] → [7] (30.0,30.0), [8] (30.0,40.0)\n" in prompt
    assert "[10]" not in prompt and "[11]" not in prompt


def test_count_cannot_substitute_for_work_or_hide_a_changed_digit_in_its_legend():
    lines = {"A": [[*SYMBOL, [30, 23, 3, .5, "Montage vid 310 mm"]]]}
    key = dict(d="A", p=1, line=1, endLine=1, q="T9")
    desc = dict(key, line=2, endLine=2, q="Utförande vid entrén")
    first = dict(key, line=3, endLine=3)
    second = dict(key, line=5, endLine=5)
    note = dict(key, line=7, endLine=7, q="Montage vid 310 mm")
    work: dict = dict(cat="arbete", text="Montera på två platser", refs=[first, second, key, desc, note])
    count = dict(what="T9", n=2, refs=[first, key, desc, note], src=None, guide=None)
    raw = {"krav": [work], "tallies": [count]}

    def trace():
        return drawing_trace(raw, lines, "A", 1, [(3, 3), (5, 5)], [(1, 1), (2, 2), (7, 7)])

    assert trace() == {"work": [3, 5], "count": [3], "partial": [], "rejected": [], "other": []}
    work["refs"][-1] = dict(note, q="Montage vid 810 mm")
    assert trace() == {"work": [], "count": [3], "partial": [3, 5], "rejected": [7], "other": []}
    resolved, dropped = evidence.resolve(raw, lines, frozenset({("A", 1)}), "list-1", quality=True)
    assert resolved["krav"][0]["refs"] == [first, second, key, desc]
    assert [r["ref"] for r in dropped] == [work["refs"][-1]]
    work["refs"][-1] = note
    work["cat"] = "annans"
    assert trace()["other"] == [3, 5] and not trace()["work"]
    raw["krav"].clear()
    assert trace() == {"work": [], "count": [3], "partial": [], "rejected": [], "other": []}


def test_stored_lists_reproduce_their_own_review_links():
    def replay(text):
        request = {"contents": [{"parts": [{"text": text}]}]}
        marks = []
        hint(SYMBOL, current=fast.copied_markers(request), marks=marks)
        answer = {"krav": [], "tallies": [{"refs": [dict(d="A", p=1, line=4, endLine=4, q="T9")]}]}
        reviews = fast.drawing_reviews(marks, answer, {"A": [SYMBOL]})
        return [r["line"] for refs in reviews.values() for r in refs]

    assert replay("Äldre läsning") == []
    assert replay("A s1\n[1] + [2] → [3], [5]" + fast.LINE_MARKERS) == [5]
    instruction = fast.instruction("drawing", "", quality=True)
    assert "tallies.refs" in instruction
    assert replay(instruction + hint(SYMBOL) + fast.LINE_MARKERS) == [1, 2, 3, 5]


def test_a_separate_key_cannot_extend_the_previous_legend_or_double_a_position():
    page = [[90, 2, .2, .5, "L"], [90, 2.8, .6, .5, "LL"],
            [91, 2, 6, .5, "Monteras vid dörr"], [91, 2.8, 6, .5, "Monteras vid fönster"],
            [20, 20, .2, .5, "L"], [30, 30, .6, .5, "LL"]]
    prompt = hint(page)
    assert "[1] + [3] → [5] (20.0,20.0)\n" in prompt
    assert "[2] + [4] → [6] (30.0,30.0)\n" in prompt


def test_unplaced_and_touching_keys_keep_their_own_notes():
    page = [[90, 2, .6, .5, "K1"], [90, 2.8, .6, .5, "K2"],
            [91, 2, 6, .5, "Monteras vid dörr"], [91, 2.8, 6, .5, "Monteras vid fönster"],
            [20, 20, .6, .5, "K1"]]
    assert "[1] + [3] → [5]" in hint(page)
    page = [[90, 2, .2, .5, "A"], [90, 2.5, .2, .5, "B"],
            [91, 2, 6, .5, "Monteras vid dörr"], [91, 2.5, 6, .5, "Monteras vid fönster"],
            [20, 20, .2, .5, "A"], [30, 30, .2, .5, "B"]]
    prompt = hint(page)
    assert "[1] + [3] → [5]" in prompt and "[2] + [4] → [6]" in prompt
    page[1][1] = page[3][1] = 2.4  # both keys now overlap both notes
    assert not hint(page)


def test_a_full_sibling_sheet_never_displaces_or_rounds_two_nearby_marks():
    dense = SYMBOL[:2] + [[10, i, 1, .5, "T9"] for i in range(1, 99)]
    close = SYMBOL[:2] + [[10, y, 1, .5, "T9"] for y in (20.011, 20.013)]
    data = {"files": [{"id": name, "kind": "pdf", "pages": [{"p": 1, "w": 1600, "h": 800, "drawing": True}]}
                      for name in "ABCD"]}
    lines = {"A": [close], **{name: [dense] for name in "BCD"}}
    mixed = fast.drawing_hint(tuple((d, 1) for d in "BCDA"), data, lines)
    assert len(mixed.encode()) > 5120
    assert hint(close) in mixed
    assert "[3] (10.0,20.011), [4] (10.0,20.013)" in mixed
