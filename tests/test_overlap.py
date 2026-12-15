"""Two drawing pages that show one part of a floor are found by where identical labels stand on both, and a count over
both counts the places they share once. On invented label lists of two A1 sheets of one house: the first prints a
luminaire LA1 and its sensor SR1 at its right edge, the second prints them at its left edge, and each has rooms of its
own. Both print a row of three LB2, so the move that lands the most places maps one row on the other."""
import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.check import build, code_count, drawing_counts, overlaps

A1, LONG = (2384, 1684), (3370, 1191)
FIRST = {"LB2": [[20, 30], [30, 30], [40, 30]], "LD1": [[50, 40]], "LA1": [[45, 35], [84.0, 31.0]],
         "SR1": [[84.1, 30.5]]}
SECOND = {"LA1": [[26.0, 39.0], [55, 45]], "SR1": [[26.1, 38.5]], "LB2": [[60, 40], [70, 40], [80, 40]],
          "LD1": [[65, 50]]}
SHARED = {"LA1": [[26.0, 39.0]], "SR1": [[26.1, 38.5]]}


def pages(*found, sizes=None, dup=None):
    """overlaps on the pages D1 1, 2 ... with the labels found, each A1 unless sizes says otherwise; dup names the
    pages that are a copy of another, as intake writes duplicate_of."""
    size, dup = sizes or {}, dup or {}
    intake = {"files": [{"id": "D1", "pages": [{"p": n, "w": size.get(n, A1)[0], "h": size.get(n, A1)[1],
                                                **({"duplicate_of": dup[n]} if n in dup else {})}
                                               for n in range(1, len(found) + 1)]}]}
    return overlaps(intake, {"D1": {str(n): f for n, f in enumerate(found, 1)}})


def over(later, earlier, at):
    """later overlaps earlier, both pages of D1, with the places at, as b/overlaps.json holds it."""
    return {"D1": {str(later): {"d": "D1", "p": earlier, "at": at}}}


def moved(found, dx, dy):
    return {lab: [[round(x + dx, 1), round(y + dy, 1)] for x, y in at] for lab, at in found.items()}


def test_two_parts_of_one_floor_share_the_places_where_they_overlap():
    assert pages(FIRST, SECOND) == over(2, 1, SHARED)


def test_sheets_that_share_no_place_or_one_do_not_overlap():
    assert pages(FIRST, {"LA1": [[26.0, 39.0]], "LB2": [[60, 40]]}) == {}
    assert pages(FIRST, {"SM4": [[10, 10], [20, 20]]}) == {}


def test_places_of_one_label_alone_do_not_make_an_overlap():
    first = {**FIRST, "SR1": [], "LA1": [[84.0, 31.0], [84.1, 30.5]]}
    second = {**SECOND, "SR1": [], "LA1": [[26.0, 39.0], [26.1, 38.5]]}
    assert pages(first, second) == {}


@pytest.mark.parametrize(("place", "found"), [
    pytest.param([26.05, 38.75], False, id="in the area both sheets cover it means no overlap"),
    pytest.param([30, 42], True, id="beside that area, within its height, it is the sheet's own"),
])
def test_a_place_that_lands_on_nothing_counts_only_in_the_area_both_sheets_cover(place, found):
    assert pages(FIRST, {**SECOND, "SM2": [place]}) == (over(2, 1, SHARED) if found else {})


@pytest.mark.parametrize("off", [pytest.param(0, id="at the same place"),
                                 pytest.param(0.1, id="a rounding step off")])
def test_two_sheets_that_print_one_legend_at_the_same_place_do_not_overlap(off):
    legend = {"LG1": [[5, 80]], "LG2": [[5, 84]]}
    first = {**legend, "LA1": [[50, 10], [90, 30]]}
    second = {**moved(legend, off, 0), "SR1": [[95, 50], [96, 60]]}
    assert pages(first, second) == {}


def test_two_floors_alike_where_every_place_lands_do_not_overlap():
    assert pages(FIRST, moved(FIRST, 1, 1)) == {}


@pytest.mark.parametrize(("dx", "dy"), [pytest.param(-15, 10, id="beside it"),
                                      pytest.param(0, 10, id="straight above or below it")])
def test_a_sheet_that_shows_a_part_of_another_at_its_scale_overlaps_it(dx, dy):
    part = moved({"LB2": FIRST["LB2"], "LA1": FIRST["LA1"][:1]}, dx, dy)
    assert pages(FIRST, part) == over(2, 1, part)


def test_a_place_lands_on_one_place_only():
    first = {**FIRST, "SR1": [[84.1, 30.5], [84.1, 30.6]]}
    assert pages(first, SECOND) == {}
    assert pages(first, {**SECOND, "SM2": [[26.05, 38.75]]}) == {}, "as many places in the area as land, one twice"


def test_a_sheet_that_overlaps_two_sheets_overlaps_neither_unless_one_is_a_copy():
    assert pages(FIRST, SECOND, SECOND) == {}
    assert pages(FIRST, SECOND, SECOND, dup={3: "D1 p2"}) == over(2, 1, SHARED)


@pytest.mark.parametrize(("off", "found"), [
    pytest.param(0.1, True, id="a place a tenth of a percent off lands"),
    pytest.param(0.6, False, id="a place more than half a percent off does not"),
])
def test_a_place_lands_within_the_rounding_of_the_index(off, found):
    second = {**SECOND, "SR1": [[26.1 + off, 38.5]]}
    assert bool(pages(FIRST, second)) == found


def test_sheets_of_two_shapes_at_one_scale_overlap_in_points_within_the_larger_sheets_tolerance():
    """LM3 on the long sheet stands half a percent of its height, 6 pt, below where it lands: within 0.2 % of the long
    sheet's side, 6.7 pt, and not of the A1 sheet's, 4.8 pt, whichever sheet comes first."""
    second = {lab: [[round(x * A1[0] / LONG[0], 1), round(y * A1[1] / LONG[1], 1)] for x, y in at]
              for lab, at in SECOND.items()}
    shared = {lab: [[round(x * A1[0] / LONG[0], 1), round(y * A1[1] / LONG[1], 1)] for x, y in at]
              for lab, at in SHARED.items()}
    a1, long = {**FIRST, "LM3": [[84.05, 31.2]]}, {**second, "LM3": [[18.4, round(39.2 * A1[1] / LONG[1] + 0.5, 1)]]}
    assert pages(a1, long, sizes={2: LONG}) == over(2, 1, {**shared, "LM3": long["LM3"]})
    assert pages(long, a1, sizes={1: LONG}) == over(2, 1, {lab: [a1[lab][-1]] for lab in ("LA1", "SR1", "LM3")})


def test_two_large_parts_of_one_floor_are_found_in_a_bounded_time():
    """A floor of 28 x 6 luminaires LA1 and 7 x 2 sensors SR1, their places jittered on the index's 0.1 % grid, on two
    A1 sheets that share all of it but three columns at each end: 162 places on each. On the second sheet a place
    stands off by more than half the tolerance or not at all, each way, so only a move from a place that does not stand
    off lands them all, and then a place finds its partner on every side of where it lands. A move is left at the first
    place in the shared area that lands on nothing, and a place looks for its partner only next to where it lands:
    0.02 s here, where landing every place of every move against every place of its label took 12 s."""
    rng = random.Random(13)
    floor = {"LA1": [[round(2 + 4 * i + rng.randrange(5) / 10, 1), round(5 + 8 * j + rng.randrange(5) / 10, 1)]
                     for i in range(28) for j in range(6)],
             "SR1": [[round(4 + 16 * i + rng.randrange(5) / 10, 1), round(9 + 24 * j + rng.randrange(5) / 10, 1)]
                     for i in range(7) for j in range(2)]}
    first = {lab: [p for p in at if p[0] < 100] for lab, at in floor.items()}
    second = {lab: [[round(x - 12 + rng.choice((-0.15, 0, 0.15)), 2), round(y + rng.choice((-0.2, 0, 0.2)), 2)]
                    for x, y in at if x >= 12] for lab, at in floor.items()}
    t0 = time.perf_counter()
    found = pages(first, second)
    assert time.perf_counter() - t0 < 3
    assert found == over(2, 1, {lab: [p for p in at if p[0] < 87] for lab, at in second.items()})


OVERLAP = over(2, 1, SHARED)
INDEX = {("D1", 1): FIRST, ("D1", 2): SECOND}


def ref(p, q):
    return {"d": "D1", "p": p, "q": q}


@pytest.mark.parametrize(("refs", "code"), [
    pytest.param([ref(1, "LA1"), ref(2, "LA1")], 3, id="a label named on both sheets counts a shared place once"),
    pytest.param([ref(2, "LA1"), ref(1, "LA1")], 3, id="in whatever order the line quotes them"),
    pytest.param([ref(2, "LA1")], 2, id="a line that quotes one of them counts every place on it"),
    pytest.param([ref(1, "LD1"), ref(2, "LA1")], 3, id="a label named on one sheet counts every place of it"),
    pytest.param([ref(1, "LA1 SR1"), ref(2, "SR1"), ref(1, "SR1"), ref(2, "LA1")], 4, id="each label once"),
])
def test_a_count_over_two_overlapping_sheets_counts_their_shared_places_once(refs, code):
    assert code_count(drawing_counts(refs, INDEX, {}, OVERLAP)) == code


@pytest.mark.parametrize(("overlap", "lvl"), [
    pytest.param(OVERLAP, "A", id="counted once code gets 3, not the 4 the post says"),
    pytest.param({}, "R", id="without the overlap code gets 4"),
])
def test_a_post_over_two_overlapping_sheets_is_marked_by_codes_count_of_the_shared_places_once(overlap, lvl):
    text = ["Plan 3", "LA1", "SR1", "LA1"]
    intake = {"files": [{"id": "D1", "name": "Plan.pdf", "sha256": "a", "kind": "pdf",
                         "pages": [{"p": n, "w": A1[0], "h": A1[1], "text": "\n".join(text)} for n in (1, 2)]}]}
    lines = {"D1": [[[10, 10, 20, 2, t] for t in text]] * 2}
    post = {"nr": "1.1", "sec": "1", "name": "Armatur LA1", "q": 4, "unit": "st", "t": 1, "lvl": "R", "refs": [],
            "qtyRefs": [ref(1, "LA1"), ref(2, "LA1")]}
    labels = {"D1": {"1": FIRST, "2": SECOND}}
    assert overlaps(intake, labels) == OVERLAP
    bundle, *_ = build({"posts": [post]}, intake, lines, "test", "2026-01-01T00:00:00+00:00", labels, overlap)
    assert len(bundle["posts"][0]["qtyRefs"]) == 2
    assert bundle["posts"][0]["lvl"] == lvl
