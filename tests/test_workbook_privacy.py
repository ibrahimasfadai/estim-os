"""Invented workbook prices and A1 addresses through the integrated reader's offline transport."""
import json
import re

import openpyxl
import pytest
import test_integrated as fixtures
from openpyxl.styles import Protection

from pipeline import load, run
from pipeline.check import workbook_boxes
from pipeline.intake import MASK
from pipeline.operations import masked, part

pilot = fixtures.pilot
workbook_form = fixtures.workbook_form


@pytest.mark.parametrize(("text", "hidden"), [
    ("89.731,00 kr", "89.731,00"), ("89,732.00 SEK", "89,732.00"), ("89.742.100 kr", "89.742.100"),
    ("Tillägg 89 733:- kr", "89 733"), ("89734,- SEK", "89734"), ("SEK: 89735", "89735"),
    ("89 747:– kr/st", "89 747"), ("89 748:50 kr", "89 748:50"),
    ("Hus 2_89748kr_rev.xlsx", "89748"),
    ("pris_SEK89749.xlsx", "89749"), ("SEK: -89\u202f750,85", "89\u202f750,85"), ("KR5", "5"),
])
def test_price_affixes_are_kept_and_the_whole_number_disappears(text, hidden):
    assert masked(text) == text.replace(hidden, MASK)
    assert masked(masked(text)) == masked(text)


@pytest.mark.parametrize("unit", ["kr", "SEK", "Kr"])
@pytest.mark.parametrize("template", [
    "{amount} ({unit})", "({unit}): {amount}", "{unit} ({amount})", "({amount}) {unit}", "{unit} –{amount}",
    "{unit} — ({amount})", "[{unit}] +{amount}", "Kalkyl_{amount}_{unit}_rev.xlsx", "Hus_{unit}_{amount}.xlsx",
])
def test_currency_affixes_keep_only_the_unit_sign_and_delimiters(template, unit):
    for amount in ("876544", "876 544", "876_544", "876.544,00", "876,544.00"):
        text = template.format(amount=amount, unit=unit)
        assert masked(text) == template.format(amount=MASK, unit=unit)
        assert masked(masked(text)) == masked(text)


def test_a_currency_between_two_candidate_amounts_cannot_reveal_either_one():
    # A filename component after kr_ can itself be the amount. No inference about years or revisions.
    for text in ("Tak 89745 kr_2026", "Hus 2 SEK_876543.xlsx"):
        shown = masked(text)
        assert shown.count(MASK) == 2 and not any(c.isdigit() for c in shown)
        assert masked(shown) == shown


def test_only_structural_addresses_are_exempt_from_masking():
    cells = ["KR5: SEK: 88123", "SEK15: 89123:- kr", "B7: KR5", "B8: 89123", "B9: 2 krav i 3 sektioner",
             "A5: - kr", "XFD15: – SEK"]
    pages = [[[0, i, 8, 1, t] for i, t in enumerate(cells)]]
    [visible] = workbook_boxes(pages)
    assert [b[4] for b in visible] == [f"KR5: SEK: {MASK}", f"SEK15: {MASK}:- kr", f"B7: KR{MASK}", *cells[3:]]
    row = {"cells": {"KR5": "SEK: 89123"}, "refs": [{**fixtures.ref(1), "q": "KR5"}]}
    payload = part("RAM", row, {"D2"})["text"]
    assert "89123" not in payload and "KR5" not in payload and payload.count(MASK) == 3


def test_prices_and_wide_sheet_addresses_survive_forwarding_and_offline_replay(pilot, workbook_form):
    path = workbook_form.rename(workbook_form.with_name("Hus 2_89748_kr_rev.xlsx"))
    book = openpyxl.load_workbook(path)
    sheet = book.worksheets[1]
    sheet["KR6"] = "SEK –89735"
    sheet["KR6"].protection = Protection(locked=False)
    sheet["KR15"] = "Fast pris 89.731,00 kr"
    sheet["C6"], sheet["C6"].number_format = 89733, '#,##0" (kr)"'
    sheet["H8"], sheet["H8"].number_format = 89734, '"SEK ("#,##0")"'
    sheet.row_dimensions[8].hidden = True
    book.save(path)
    reply, quotes = pilot["reply"], []

    def quoted(step, body):
        answer = reply(step, body)
        if step == "list-1":
            shown = body["contents"][0]["parts"][1]["text"]
            for n, q in re.findall(r"(?m)^\[(\d+)\] ((?:C6|H8|KR6|KR15): [^\n]*)", shown):
                quotes.append({**fixtures.ref(2), "line": int(n), "endLine": int(n), "q": q})
            assert len(quotes) == 4 and all(MASK in r["q"] for r in quotes)
            quotes.append({**quotes[1], "q": "KR6"})
            answer["krav"][1].update(text="Pris 89.731,00 kr, 89 733 (kr), SEK (89734), SEK –89735", refs=quotes)
        elif step == "form-1":
            answer["form"][0]["cell"] = "2!KR6"
        elif step == "review":
            answer["checklist"][0]["refs"] = quotes
        return answer

    pilot["reply"] = quoted
    folder = run.main(pilot["args"])
    for step, body in pilot["requests"].items():
        compact = re.sub(r"[.,\s]+", "", str(body))
        assert all(str(n) not in compact for n in (89731, 89733, 89734, 89735, 89748)), step
    for step in ("decision-price-001", "decision-pair-001", "posts-2", "review"):
        assert "KR6" in str(pilot["requests"][step]) and "KR[" not in str(pilot["requests"][step]), step
    parts = pilot["requests"]["form-1"]["contents"][0]["parts"]
    report, bundle = load(folder / "report.json"), load(folder / "bundle.json")
    assert json.loads(parts[-2]["text"].partition("\n")[2]) == report["integrated"]["forms"][0]["layout"]
    assert report["quotes"]["dropped"] == 0
    for row in (bundle["krav"][1], bundle["checklist"][0]):
        assert [r["q"] for r in row["refs"]] == [
            "C6: 89 733 (kr)", "KR6: SEK –89735", "H8: SEK (89 734)", "KR15: Fast pris 89.731,00 kr", "KR6"]
    path.unlink()
    rebuilt = run.rebuild(folder)
    for name in ("bundle.json", "report.json"):
        assert rebuilt[name] == (folder / name).read_bytes()
