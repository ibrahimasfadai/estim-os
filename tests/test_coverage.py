"""The check step counts the checked quotes and the hours, counts on every page the lines the result's checked quotes
cover, and joins the list of what the tender asks with the posts by id. Driven through build() on an invented tender:
page 1 has text, page 2 is a duplicate of page 1, page 3 has no text."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import build, is_open  # noqa: E402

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


def ref(q, p=1):
    return {"d": "D1", "p": p, "q": q}


def entry(id, cat, q):
    return {"id": id, "text": q, "cat": cat, "refs": [ref(q)]}


def run(posts=(), krav=(), flags=(), takes=(), entries=None, aside=None):
    """Post 1.1 quotes posts, and its outline row names the entries in takes; the one entry K1 quotes krav, unless
    entries is given."""
    draft = {"posts": [{"nr": "1.1", "sec": "1", "name": "Lastbalansering", "q": 1, "unit": "st", "t": 4, "lvl": "B",
                        "refs": list(posts)}],
             "outline": [{"nr": "1.1", "sec": "1", "name": "Lastbalansering", "krav": list(takes)}],
             "krav": entries if entries is not None else [
                 {"id": "K1", "text": "Lastbalansering", "cat": "arbete", "refs": list(krav)}],
             "flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [], "refs": list(flags)}]}
    if aside is not None:
        draft["aside"] = aside
    return build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})[:2]


# ---- quotes and hours ----

def test_a_quote_found_on_another_page_of_its_doc_counts_as_moved_and_points_there():
    bundle, report = run(posts=[ref("Arbetet omfattar"), ref("Lastbalansering ingår"), ref("Skyltning sker", p=3)])
    assert report["quotes"] == {"verified": 2, "moved": 1, "dropped": 0}
    assert [r["p"] for r in bundle["posts"][0]["refs"]] == [1, 1, 1]


def test_a_quote_stays_on_its_own_last_page_though_an_earlier_page_prints_it_and_one_past_the_end_moves():
    """A heading every page prints opens where the reading quoted it; a page the doc does not have is no page."""
    pages = [["Laddplatser i garaget"], ["Laddplatser i garaget", "Lastbalansering ingår"]]
    lines = {"D1": [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(page)] for page in pages]}
    intake = {"files": [{"id": "D1", "name": "Beskrivning.pdf", "sha256": "b", "kind": "pdf",
                         "pages": [{"p": n, "text": "\n".join(page)} for n, page in enumerate(pages, 1)]}]}
    draft = {"posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 1, "unit": "st", "t": 1, "lvl": "B",
                        "refs": [ref("Laddplatser i garaget", p=2), ref("Lastbalansering ingår", p=3)]}]}
    bundle, report, _ = build(draft, intake, lines, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    assert bundle["posts"][0]["refs"] == [ref("Laddplatser i garaget", p=2), ref("Lastbalansering ingår", p=2)]
    assert report["quotes"] == {"verified": 1, "moved": 1, "dropped": 0}


def test_a_false_quote_behind_a_quantity_is_dropped_and_listed():
    """The quotes of a post's quantity are checked as its own quotes are."""
    draft = {"posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 1, "lvl": "B",
                        "refs": [], "qtyRefs": [ref("sex laddboxar"), ref("åtta laddboxar")]}]}
    bundle, report, _ = build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    assert bundle["posts"][0]["qtyRefs"] == [ref("sex laddboxar")]
    assert [(d["item"], d["ref"]["q"], d["why"]) for d in report["dropped"]] == [
        ("1.1", "åtta laddboxar", "quote not found")]


def test_a_source_without_a_quote_is_dropped_and_the_check_goes_on():
    """A ref the model wrote without q is listed as having no quote, and the rest of the result is built."""
    bundle, report = run(posts=[{"d": "D1", "p": 1}, ref("Arbetet omfattar")])
    assert bundle["posts"][0]["refs"] == [ref("Arbetet omfattar")]
    assert [(d["ref"], d["why"]) for d in report["dropped"]] == [({"d": "D1", "p": 1}, "no quote")]


def sources(node):
    """Every source in node: a dict with a doc and a page, wherever it stands."""
    if isinstance(node, list):
        return [s for x in node for s in sources(x)]
    if not isinstance(node, dict):
        return []
    return ([node] if "d" in node and "p" in node else []) + [s for v in node.values() for s in sources(v)]


def test_a_source_keeps_its_doc_page_and_quote_and_loses_the_label_the_model_wrote():
    """A label the model writes on a source, as "D1 s. 3", is what the app's chip and the exported file would show in
    place of the document's name and page."""
    def labelled(q, p=1):
        return {**ref(q, p), "label": f"D1 s. {p}"}
    draft = {"posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 1, "lvl": "B",
                        "refs": [labelled("Arbetet omfattar")], "qtyRefs": [labelled("sex laddboxar", p=3)]}],
             "krav": [{"id": "K1", "text": "", "cat": "arbete", "refs": [labelled("Lastbalansering ingår")]}],
             "flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [],
                        "refs": [labelled("Skyltning sker")]}],
             "tallies": [{"what": "Laddboxar", "n": 6, "src": labelled("sex laddboxar"), "posts": ["1.1"]}],
             "form": [{"section": "Anbud", "label": "Antal laddboxar", "kind": "number",
                       "refs": [labelled("Arbetet omfattar")],
                       "answer": {"value": "6", "refs": [labelled("sex laddboxar")]}}]}
    bundle, report, _ = build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    assert report["quotes"] == {"verified": 6, "moved": 1, "dropped": 0}
    assert sources([bundle[k] for k in ("posts", "krav", "flags", "tables", "anbud")]) == [
        ref("Arbetet omfattar"), ref("sex laddboxar"), ref("Lastbalansering ingår"), ref("Skyltning sker"),
        ref("sex laddboxar"), ref("Arbetet omfattar"), ref("sex laddboxar")]


@pytest.mark.parametrize("lvl", ["SM", "EXT", "SP"])
def test_a_post_of_unknown_quantity_outside_hours_or_proposed_adds_no_hours(lvl):
    """SM: the quantity is missing; EXT: not in hours; SP: a proposal the estimator has not accepted."""
    post = {"sec": "1", "unit": "st", "refs": []}
    draft = {"posts": [{**post, "nr": "1.1", "name": "Laddbox", "q": 2, "t": 1.5, "lvl": "B"},
                       {**post, "nr": "1.2", "name": "Kabel", "q": 4, "t": 2, "lvl": lvl}]}
    _, report, _ = build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    assert (report["hours"], report["hours_by_section"]) == (3.0, {"1": 3.0})     # 2 st × 1.5 h of post 1.1 only


def report_of(*posts):
    """The report of a result with these posts, each at B in section 1 unless it says otherwise."""
    draft = {"posts": [{"sec": "1", "name": p["nr"], "unit": "st", "lvl": "B", "refs": [], **p} for p in posts]}
    return build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})[1]


def test_a_post_outside_the_contract_adds_no_hours():
    """An option or an exclusion is shown in the list, never in the total."""
    report = report_of({"nr": "1.1", "q": 2, "t": 1.5}, {"nr": "1.2", "q": 4, "t": 2, "outside": True})
    assert (report["hours"], report["hours_by_section"]) == (3.0, {"1": 3.0})


def test_a_percent_post_takes_its_rate_of_the_hours_it_names_and_not_its_quantity_times_its_rate():
    """Its base is the hours of the sections and posts before it that it names, whatever quantity it shows."""
    report = report_of({"nr": "1.1", "q": 2, "t": 1.5}, {"nr": "2.1", "sec": "2", "q": 10, "t": 2},
                       {"nr": "3.1", "sec": "3", "unit": "%", "q": 10, "t": 0.1,
                        "pctOf": {"secs": ["1"], "posts": ["2.1"], "label": "Moment 1 och post 2.1"}})
    assert (report["hours"], report["hours_by_section"]) == (25.3, {"1": 3.0, "2": 20.0, "3": 2.3})


def test_a_post_with_no_quantity_or_no_time_adds_no_hours():
    """A quantity or a time of 0 is none, never 1."""
    report = report_of({"nr": "1.1", "q": 2, "t": 1.5}, {"nr": "1.2", "q": 0, "t": 2}, {"nr": "1.3", "q": 4, "t": 0})
    assert report["hours"] == 3.0


def test_the_report_gives_the_total_hours_to_one_decimal():
    """The project list shows the report's hours (api/store.py)."""
    assert report_of({"nr": "1.1", "q": 6, "t": 0.42})["hours"] == 2.5


# ---- what each page gave ----

def test_a_cited_line_counts_as_used():
    bundle, report = run(posts=[ref("Lastbalansering ingår")])
    page = bundle["docs"][0]["pages"][0]
    assert (page["lines"], page["used"]) == (7, 1)
    assert page["by"] == {"posts": 1, "krav": 0, "flags": 0, "other": 0}
    assert report["coverage"] == {"pages": 2, "lines": 7, "lines_used": 1}


def test_a_quote_over_three_printed_lines_covers_three_lines():
    bundle, _ = run(krav=[ref("sex laddboxar på vägg och ansluta dem till befintlig central")])
    page = bundle["docs"][0]["pages"][0]
    assert page["used"] == 3 and page["by"]["krav"] == 1


def test_a_duplicate_page_reports_nothing_and_its_quotes_count_on_the_original():
    bundle, report = run(flags=[ref("Arbetet omfattar laddplatser", p=2)])
    pages = bundle["docs"][0]["pages"]
    assert pages[1] == {"status": "read", "summary": "", "duplicateOf": {"d": "D1", "p": 1}}
    assert pages[0]["used"] == 1 and pages[0]["by"]["flags"] == 1
    assert {k: pages[2][k] for k in ("lines", "used")} == {"lines": 0, "used": 0}
    assert report["coverage"]["pages"] == 2


# ---- what the tender asks, joined with the posts ----

ENTRIES = [entry("K1", "arbete", "ska montera sex laddboxar"),
           entry("K2", "arbete", "Lastbalansering ingår"),
           entry("K3", "material", "Skyltning sker"),
           entry("K4", "villkor", "Arbetet omfattar laddplatser"),
           entry("K5", "annans", "enligt beställarens anvisning"),
           entry("K6", "produktdata", "central i källaren")]


def test_an_entry_no_post_takes_is_open_and_one_a_post_takes_is_not():
    bundle, report = run(takes=["K1"], entries=[dict(e) for e in ENTRIES[:2]])
    k1, k2 = bundle["krav"]
    assert (k1["status"], k1["posts"], is_open(k1)) == ("kalkyl", ["1.1"], False)
    assert (k2["status"], k2["posts"], is_open(k2)) == ("fraga", [], True)
    assert "outline" not in bundle
    assert {k: report["requirements"][k] for k in ("entries", "taken", "set_aside", "open")} == {
        "entries": 2, "taken": 1, "set_aside": 0, "open": 1}


def test_work_set_aside_with_a_reason_is_not_open_and_keeps_the_reason():
    bundle, report = run(takes=["K1"], entries=[dict(e) for e in ENTRIES],
                         aside=[{"id": "K3", "why": "Beställaren skyltar själv."}, {"id": "K2"}])
    by = {k["id"]: k for k in bundle["krav"]}
    assert (by["K3"]["status"], by["K3"]["why"], is_open(by["K3"])) == ("ej", "Beställaren skyltar själv.", False)
    assert is_open(by["K2"]) and "why" not in by["K2"]          # an aside without a reason sets nothing aside
    assert report["requirements"]["set_aside"] == 1 and report["requirements"]["open"] == 1


def test_an_entry_of_another_kind_needs_no_post():
    bundle, report = run(entries=[dict(e) for e in ENTRIES[3:]])
    assert [(k["status"], is_open(k)) for k in bundle["krav"]] == [("info", False), ("ej", False), ("info", False)]
    assert report["requirements"]["kinds"] == {"villkor": 1, "annans": 1, "produktdata": 1}
    assert report["requirements"]["open"] == 0


def test_an_id_no_entry_has_is_counted_and_takes_nothing():
    bundle, report = run(takes=["K9", "K1"], entries=[dict(e) for e in ENTRIES[:1]])
    assert bundle["krav"][0]["posts"] == ["1.1"]
    assert report["requirements"]["unknown_ids_named"] == 1


def test_an_entry_two_posts_take_names_both():
    draft = {"posts": [{"nr": n, "sec": "1", "name": n, "q": 1, "unit": "st", "t": 1, "lvl": "A", "refs": []}
                       for n in ("1.1", "1.2")],
             "outline": [{"nr": n, "krav": ["K1"]} for n in ("1.1", "1.2")],
             "krav": [entry("K1", "arbete", "ska montera sex laddboxar")]}
    bundle, *_ = build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    assert bundle["krav"][0]["posts"] == ["1.1", "1.2"]


def test_only_the_outline_row_of_a_post_that_was_written_takes():
    """The posts request writes a post without the entries, or with entries of its own: only its outline row counts.
    A row whose post no section request wrote takes nothing."""
    draft = {"posts": [{"nr": "1.1", "sec": "1", "name": "1.1", "q": 1, "unit": "st", "t": 1, "lvl": "A", "refs": [],
                        "krav": ["K2"]}],
             "outline": [{"nr": "1.1", "krav": ["K1"]}, {"nr": "1.2", "krav": ["K3"]}],
             "krav": [entry(f"K{n}", "arbete", "ska montera sex laddboxar") for n in (1, 2, 3)]}
    bundle, report, _ = build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    assert [(k["id"], k["status"], k["posts"]) for k in bundle["krav"]] == [
        ("K1", "kalkyl", ["1.1"]), ("K2", "fraga", []), ("K3", "fraga", [])]
    assert "krav" not in bundle["posts"][0] and report["requirements"]["open"] == 2


# ---- the purchase list ----

def test_a_product_keeps_its_e_nummer_only_where_a_checked_quote_prints_it():
    lines = {"D1": [[[10, 10, 70, 2, "Laddbox Volta Home, E-nr 18 422 07"], [10, 14, 70, 2, "Vägghållare Volta VH 2"]]]}
    intake = {"files": [{"id": "D1", "name": "Material.pdf", "sha256": "m", "kind": "pdf",
                         "pages": [{"p": 1, "text": "Laddbox Volta Home, E-nr 18 422 07\nVägghållare Volta VH 2"}]}]}
    product = {"code": "", "name": "", "q": 6, "unit": "st", "lvl": "B", "posts": []}
    draft = {"products": [{**product, "id": "P1", "enr": "1842207", "refs": [ref("E-nr 18 422 07")]},
                          {**product, "id": "P2", "enr": "18 422 11", "refs": [ref("Vägghållare Volta VH 2")]},
                          {**product, "id": "P3", "enr": "18 422 07", "refs": [ref("Står inte på sidan")]}]}
    bundle, report, _ = build(draft, intake, lines, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    assert [p.get("enr") for p in bundle["products"]] == ["1842207", None, None]
    assert report["enr"] == {"kept": 1, "dropped": [{"item": "P2", "enr": "18 422 11"},
                                                    {"item": "P3", "enr": "18 422 07"}]}
