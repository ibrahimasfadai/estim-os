"""A run end to end on an invented tender: a DOCX and a PDF product sheet. The run asks for the list of what the tender
asks first, in requests side by side of a few pages of one document, and builds the calculation from it. The AI
gateway (ai_gateway/) is faked at its edge, so the tests spend nothing: urlopen answers with canned JSON, and only to a
request of the shape the AI gateway takes. ESTIM_DATA points at a scratch folder without a manifest, so the runs also
show the defaults: runs/ and .env come from there."""
import email.message
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_gateway import serve  # noqa: E402
from eval import scorecard  # noqa: E402
from pipeline import intake as intake_module  # noqa: E402
from pipeline import read, run  # noqa: E402

POST = {"nr": "1.1", "sec": "1", "name": "Laddbox Witty Pro", "q": 14, "unit": "st", "t": 2.5, "lvl": "B",
        "refs": [{"d": "D1", "p": 1, "q": "14 st Hager Witty Pro laddboxar"},
                 {"d": "D1", "p": 1, "q": "står inte där"}],
        "krav": ["K1"]}
KRAV = [{"text": "Installera 14 laddboxar", "cat": "arbete",
         "refs": [{"d": "D1", "p": 1, "q": "komplett installation av 14 st"}]},
        {"text": "Installera lastbalansering", "cat": "arbete",
         "refs": [{"d": "D1", "p": 1, "q": "ska även installera lastbalansering"}]},
        {"text": "Skylta laddplatserna", "cat": "arbete", "refs": [{"d": "D1", "p": 1, "q": "Laddplatserna skyltas"}]},
        {"text": "Laddboxen är 11 kW", "cat": "produktdata", "refs": [{"d": "D2", "p": 1, "q": "Laddbox 11 kW"}]}]
TERM = {"text": "Garantitid fem år", "cat": "villkor", "refs": [{"d": "D1", "p": 1, "q": "Garantitiden är fem år."}]}
LISTED = [*KRAV, TERM]
BATCHED = [*KRAV[:3], TERM, KRAV[3]]   # the list as two batches write it, D1's rows then D2's


def batch(parts: list) -> dict:
    """A batch's answer: the rows of LISTED whose every quote stands in a document the batch shows, and each of its
    pages said to be read from its text."""
    shown = parts[1]["text"]
    pages = re.findall(r"--- (D\d+) sida (\d+)", shown)
    return {"krav": [k for k in LISTED if all(f"=== {r['d']} |" in shown for r in k["refs"])],
            "sidor": [{"d": d, "p": int(p), "bild": False} for d, p in pages]}
SHARED = {"id": "shared", "title": "Gemensamma uppgifter",
          "cols": [{"k": "uppgift", "label": "Uppgift"}, {"k": "värde", "label": "Värde", "num": True},
                   {"k": "enhet", "label": "Enhet"}, {"k": "grund", "label": "Grund"}],
          "rows": [{"id": "g1", "cells": {"uppgift": "Kabel per laddplats", "värde": 25, "enhet": "m",
                                          "grund": "Garagets mått"}, "lvl": "A",
                    "refs": [{"d": "D1", "p": 1, "q": "Laddplatserna skyltas."}], "posts": ["1.1"]}]}


def named_pages(asked: str) -> list[tuple[str, int]]:
    """The pages a docs request names, as `D1 sida 1, D3 sida 1–3`, in the order it names them."""
    out = []
    for named in asked.split("för dessa sidor: ")[1].split(". ")[0].split(", "):
        d, _, pages = named.partition(" sida ")
        first, _, last = pages.partition("–")
        out += [(d, p) for p in range(int(first), int(last or first) + 1)]
    return out


def summaries(asked: str) -> dict:
    """A document entry with a summary for each page the request names, last page first, and no field of a form."""
    docs: dict[str, list] = {}
    for d, p in reversed(named_pages(asked)):
        docs.setdefault(d, []).append({"p": p, "summary": f"{d} sida {p}"})
    return {"docs": [{"id": d, "name": f"Dokument {d}", "pages": pages} for d, pages in reversed(docs.items())],
            "form": []}


ANSWERS = {"list": ('{"krav": [...], "sidor": [...]}', batch),
           "frame": ("nycklarna: meta", {"meta": {"name": "Test"}, "sections": [{"k": "1", "name":
                     "Laddboxar"}], "tables": [SHARED], "fill": [],
                     "outline": [{"nr": "1.1", "sec": "1", "name": "Laddbox Witty Pro", "krav": ["K1"]}],
                     "aside": [{"id": "K3", "why": "Beställaren skyltar."}],
                     "pages": {"all": [{"d": "D1", "p": [1]}], "sections": {"1": [{"d": "D2", "p": [1, 7]}]}}}),
           "posts": ('{"posts": [...]}', {"posts": [POST]}),
           "review-a": ("nyckeln: flags", {"flags": []}),
           "review-b": ("nycklarna: checklist", {"checklist": [], "products": []}),
           "docs": ("för dessa sidor", lambda parts: summaries(parts[-1]["text"])),
           "antal": ('{"tallies": [...]}', {"tallies": []})}
MODEL = "gemini-4-neon"
URL = f"https://ai-gateway.test/generate/{MODEL}"
TOKEN = "gateway-token-from-env-file"
# sha256 of each request's bytes on the wire for this tender and CONTRACT_TS, by step, which is also the sha256 of the
# request its record holds, so a stored reading asks nothing again. Changing what a request asks changes its hash here.
# They changed when the answer limit went from 65,536 to 131,072 tokens: each step of a reading stored before that is
# asked again. Frame, posts and the steps that take them changed when the frame and the posts began to carry chosen
# pages. The list became a request per document at low thinking, which put the term before the product sheet's row, and
# the closing requests now take only the calculation or their pages. The docs request includes form fields.
WIRE = {"list-1": "23ecdec13f8250520070d9e5aaf244d9936354fa2037afbbb126b345ec262630",
        "list-2": "08bea7253ac4723e7d7a00a7e17c62486b2601c0c0ed84b897d42eddd967ac53",
        "frame": "4d3b6431c37447ede5e72a6b3c831233992b17f4e052e179ad98c86a691a8e68",
        "posts-1": "fa62bcd19db78cb7eaee621b16e1d9f762655b5b1448f4fe6333d89787aaa131",
        "review-a": "9a0168047fe8c9e35c0e29253d4fdfe47ab9047bea3e1dfaf94967c34643cc4b",
        "review-b": "7f4b156eb16aafb1a16badec72ea230510ad0a8648ae2a3c080c0e32b96f835c",
        "docs-1": "3a86f40cdd2fa2734e9217f75898a9cee610fbdd74679f6d4d8c5fc39be87da0",
        "antal": "d2afb87af6a8f5387769975c1b52d0b8f040bc4e443d7a2fa82bcdfe8130aab5"}
CONTRACT_TS = "export interface ProjectBundle { meta: { id: string } }\n"
BATCH = read.BATCH          # the list's request as written, before a test changes its wording
BUSY = ('{"error": {"code": 429, "message": "Resource exhausted. Please try again later.", '
        '"status": "RESOURCE_EXHAUSTED"}}')
BUSY_42S = ('{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": [{"@type": '
            '"type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "42s"}]}}')
REFUSED = ("Model requests are closed for today. Stop the work that needs the model now. Do not try again, do not "
           "wait for the AI gateway to open, and do not look for another way to reach the model.")


def pdf(lines) -> bytes:
    """A one-page PDF with a text layer in Helvetica."""
    content = "BT /F1 11 Tf 72 770 Td 14 TL " + " ".join(f"({t}) '" for t in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> "
            "/Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
            + b"".join(f"{a:010d} 00000 n \n".encode() for a in at))
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def http_error(code: int, body: str, **headers: str) -> urllib.error.HTTPError:
    message = email.message.Message()
    for k, v in headers.items():
        message[k] = v
    return urllib.error.HTTPError(URL, code, "error", message, io.BytesIO(body.encode()))


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The invented tender, $ESTIM_DATA with .env, and a fake AI gateway. `sent` lists each request as (step, token,
    sha256 of the wire bytes), `addresses` the address it asked, `named` its headers (X-Run, X-Step) and `bodies` the
    request as sent; `texts` keeps the last two parts of each step's request. `fail` takes a request's number (1, 2
    ...) and gives the HTTPError it gets instead of an answer, or None. `finish` takes a step and gives the finish
    reason of its answer; an answer that does not finish with STOP is its text cut in half. A wait is recorded in
    `slept` instead of slept, and how long each request waits for its answer in `waits`."""
    data, tender = tmp_path / "data", tmp_path / "tender"
    for d in (data, tender):
        d.mkdir()
    (data / ".env").write_text(f"AI_GATEWAY_URL=https://ai-gateway.test/\nAI_GATEWAY_TOKEN={TOKEN}\n")
    monkeypatch.setenv("ESTIM_DATA", str(data))
    monkeypatch.delenv("AI_GATEWAY_URL", raising=False)
    monkeypatch.delenv("AI_GATEWAY_TOKEN", raising=False)
    doc = Document()
    doc.add_paragraph("Arbetet omfattar komplett installation av 14 st Hager Witty Pro laddboxar (11 kW, 3-fas) "
                      "till ett pris av 12 500 kr per plats. Entreprenören ska även installera lastbalansering. "
                      "Laddplatserna skyltas.")
    doc.add_paragraph("Garantitiden är fem år.")
    doc.save(tender / "Beskrivning.docx")
    (tender / "Witty Pro.pdf").write_bytes(pdf(["Produktblad Witty Pro", "Laddbox 11 kW, 3-fas"]))
    w: dict[str, Any] = {"data": data, "args": [str(tender), "brf-test", "--mask-amounts"],
                         "sent": [], "addresses": [], "named": [], "bodies": [], "texts": {}, "slept": [], "waits": [],
                         "fail": lambda n: None, "finish": lambda step: "STOP"}

    def urlopen(req, timeout):
        w["addresses"].append(req.full_url)
        w["waits"].append(timeout)
        assert serve.unlike_reader(json.loads(req.data)) == ""
        parts = json.loads(req.data)["contents"][0]["parts"]
        step, answer = next((s, a) for s, (k, a) in ANSWERS.items() if k in parts[-1]["text"])
        answer = answer(parts) if callable(answer) else answer
        w["texts"][step] = [p.get("text") for p in parts[-2:]]
        w["named"].append((req.get_header("X-run"), req.get_header("X-step")))
        w["bodies"].append(json.loads(req.data))
        token = (req.get_header("Authorization") or "").removeprefix("Bearer ")
        w["sent"].append((step, token, hashlib.sha256(req.data).hexdigest()))
        if error := w["fail"](len(w["sent"])):
            raise error
        text, finish = json.dumps(answer), w["finish"](step)
        return io.BytesIO(json.dumps({
            "candidates": [{"content": {"parts": [{"text": text if finish == "STOP" else text[:len(text) // 2]}]},
                            "finishReason": finish}],
            "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100, "thoughtsTokenCount": 40,
                              "totalTokenCount": 1140},
            "modelVersion": "gemini-4-neon"}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(read.time, "sleep", w["slept"].append)
    return w


def leaks(data: Path) -> list:
    return [p for p in data.rglob("*") if p.is_file() and p.name != ".env" and TOKEN.encode() in p.read_bytes()]


def test_the_list_comes_first_and_a_rerun_makes_no_request(world, capsys):
    """The list is asked first, the contract terms in it, and the frame is asked with it, numbered. An entry no post
    takes is open, one a post takes is not, one the frame set aside keeps its reason, and a term is not open.
    Rerunning a finished run makes no model request and writes a byte-identical bundle.json. The reader counts no
    money: the AI gateway does. The report sums each kind of token over the records, the thinking too, and the
    scorecard's token lines, read from the records, add up to those sums."""
    first = run.main(world["args"])
    assert first.parent == world["data"] / "runs" / "brf-test"
    assert "guard: nothing to check" in capsys.readouterr().out
    assert [step for step, _, _ in world["sent"][:3]] == ["list", "list", "frame"]
    assert len(world["sent"]) == 8   # a list request a document, frame, a section, two reviews, pages with form, counts
    listed = world["texts"]["frame"][0]
    assert listed.startswith("KRAV\n") and [k["id"] for k in json.loads(listed[5:])] == ["K1", "K2", "K3", "K4", "K5"]
    bundle = (first / "bundle.json").read_bytes()
    b = json.loads(bundle)
    assert [r["q"] for r in b["posts"][0]["refs"]] == ["14 st Hager Witty Pro laddboxar"]
    assert "krav" not in b["posts"][0]
    assert [(k["id"], k["status"], k["posts"], k.get("why")) for k in b["krav"]] == [
        ("K1", "kalkyl", ["1.1"], None), ("K2", "fraga", [], None), ("K3", "ej", [], "Beställaren skyltar."),
        ("K4", "info", [], None), ("K5", "info", [], None)]
    report = json.loads((first / "report.json").read_text())
    assert {k: report["requirements"][k] for k in ("entries", "taken", "set_aside", "open")} == {
        "entries": 5, "taken": 1, "set_aside": 1, "open": 1}
    assert "asked_again" not in report     # no step was asked again
    assert {json.loads(p.read_text())["version"] for p in (first / "calls").glob("*.json")} == {"gemini-4-neon"}
    assert b["anbud"]["sections"] == [] and report["form"] == {"fields": 0, "filled": 0, "dropped": 0}
    assert "usd" not in report and not any("usd" in json.loads(p.read_text()) for p in (first / "calls").iterdir())
    assert report["tokens"] == {"prompt": 8000, "cached": 0, "output": 1120, "thoughts": 320}
    steps = scorecard.step_tokens(first, report["calls"])
    assert {k: sum(s[k] for s in steps) for k in ("input", "cached", "output", "thinking")} == {
        "input": 8000, "cached": 0, "output": 1120, "thinking": 320}
    assert [p.name for p in (world["data"] / "runs").iterdir()] == ["brf-test"]
    second = run.main([*world["args"], "--run-id", first.name])
    assert second == first and len(world["sent"]) == 8
    assert (second / "bundle.json").read_bytes() == bundle


def rebuilt_report(folder):
    """Reproduce the exact estimate and all four sidecars. Later attempts can change only the rebuilt report."""
    names = ("b/labels.json", "b/overlaps.json", "b/guides.json", "b/files.json", "bundle.json")
    expected = {name: (folder / name).read_bytes() for name in names}
    rebuilt = run.rebuild(folder)
    report = rebuilt.pop("report.json")
    assert rebuilt == expected
    return report


def assert_rebuilt(folder):
    expected = (folder / "report.json").read_bytes()
    assert rebuilt_report(folder) == expected


def test_default_reading_through_the_local_gateway_and_provider(world, monkeypatch):
    """Run all the default steps through the gateway, including the two low-thinking list requests."""
    from datetime import UTC, datetime

    from test_ai_gateway import Clock, reader, settings

    from ai_gateway import fake

    def model(body):
        parts = body["contents"][0]["parts"]
        answer = next(a for marker, a in ANSWERS.values() if marker in parts[-1]["text"])
        status, response = fake.answer(body)
        answer = answer(parts) if callable(answer) else answer
        response["candidates"][0]["content"]["parts"][0]["text"] = json.dumps(answer)
        return status, response

    config = settings() | {"DAY_LIMIT_USD": "45", "MONTH_LIMIT_USD": "450"}
    cloud = fake.Cloud(model)
    gateway = serve.Gateway(config, Clock(datetime(2026, 12, 18, 12, tzinfo=UTC)))
    _, sent = reader(cloud, gateway, monkeypatch, lambda _: pytest.fail("unexpected retry"))
    first = run.main(world["args"])
    assert len(cloud.asked) == 8
    assert [b["generationConfig"]["thinkingConfig"]["thinkingLevel"].lower() for b in cloud.asked[:2]] == ["low"] * 2
    assert not any("/experiment/" in request for request in sent)
    assert not (first / "attempts.jsonl").exists()
    before = len(sent)
    run.main([*world["args"], "--run-id", first.name])
    assert len(sent) == before
    assert_rebuilt(first)


def test_minimal_list_records_keep_their_settings_until_a_new_request_is_needed(world, capsys):
    folder = run.main(world["args"])
    records = sorted((folder / "calls").glob("*-list-*.json"))
    for path in records:
        record = json.loads(path.read_text())
        record["thinking"] = "minimal"
        record["request"]["generationConfig"]["thinkingConfig"]["thinkingLevel"] = "minimal"
        path.write_text(json.dumps(record))
    report = folder / "report.json"
    report.write_text(json.dumps({**json.loads(report.read_text()), "calls": read.records(folder)}))
    before = [p.read_bytes() for p in records]
    original = (folder / "bundle.json").read_bytes()
    args = [*world["args"], "--run-id", folder.name]
    world["sent"].clear()
    capsys.readouterr()
    run.main([*args, "--plan"])
    assert "nothing is asked" in capsys.readouterr().out
    run.main([*args, "--stored"])
    run.main(args)
    assert not world["sent"] and [p.read_bytes() for p in records] == before
    assert (folder / "bundle.json").read_bytes() == original
    changed = json.loads(before[0])
    changed["request"]["generationConfig"]["maxOutputTokens"] -= 1
    records[0].write_text(json.dumps(changed))
    run.main(args)
    assert len(world["sent"]) == 1 and world["named"][-1][1] == "list-1"
    assert world["bodies"][-1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert records[1].read_bytes() == before[1]


def test_each_model_step_ends_with_what_it_found_and_a_section_has_its_name(world):
    """The wait screen tells what each step found while the reading goes on: the end of a model step holds the length
    of each list in its answer, by the answer's key, and a section's posts step holds the section's name from its
    start. guard, intake and check write no counts."""
    first = run.main(world["args"])
    told = [json.loads(line) for line in (first / "events.jsonl").read_text().splitlines()]
    ends = {e["step"]: e.get("found") for e in told if e["event"] == "end" and e["step"] != "run"}
    assert ends == {"guard": None, "intake": None, "list-1": {"krav": 4, "sidor": 1, "dropped": 0},
                    "list-2": {"krav": 1, "sidor": 1, "dropped": 0},
                    "frame": {"sections": 1, "tables": 1, "fill": 0, "outline": 1, "aside": 1},
                    "posts-1": {"posts": 1}, "review-a": {"flags": 0}, "review-b": {"checklist": 0, "products": 0},
                    "antal": {"tallies": 0}, "docs-1": {"docs": 2, "form": 0}, "check": None}
    assert [(e["event"], e.get("section")) for e in told if e["step"] == "posts-1"] == [
        ("start", "Laddboxar"), ("end", "Laddboxar")]
    assert not any("section" in e for e in told if e["step"] != "posts-1")


def cloud_run_timeout() -> int:
    """The seconds after which Cloud Run ends a request to the AI gateway, as ai_gateway/golive.sh deploys it."""
    found = re.findall(r"--timeout[= ](\d+)", (ROOT / "ai_gateway" / "golive.sh").read_text())
    assert len(found) == 1, found
    return int(found[0])


def test_the_reader_waits_for_an_answer_longer_than_the_ai_gateway_can_take(world):
    """A request waits for its answer longer than Cloud Run lets the AI gateway take to give it. A reader that stopped
    first would ask again while the first answer was on its way, and the AI gateway would count both."""
    run.main(world["args"])
    assert len(world["waits"]) == 8 and min(world["waits"]) > cloud_run_timeout()


def test_a_pile_holds_whole_documents_of_at_most_pages_pages_and_every_page_once():
    """Every page of the tender is in exactly one pile, in intake's order, and a pile holds at most PAGES pages. A
    document of PAGES pages or fewer is never cut in two; a longer one is cut every PAGES pages."""
    sizes = {"D1": 50, "D2": 1, "D3": 49, "D4": 51, "D5": 120, "D6": 3, "D7": 30, "D8": 20}
    pages = [(d, p) for d, n in sizes.items() for p in range(1, n + 1)]
    piled = read.piles(pages)
    assert [p for pile in piled for p in pile] == pages
    assert all(len(pile) <= read.PAGES == 50 for pile in piled)
    assert [[(d, min(ps), max(ps)) for d in dict.fromkeys(e for e, _ in pile)
             for ps in [[p for e, p in pile if e == d]]] for pile in piled] == [
        [("D1", 1, 50)], [("D2", 1, 1), ("D3", 1, 49)], [("D4", 1, 50)], [("D4", 51, 51)], [("D5", 1, 50)],
        [("D5", 51, 100)], [("D5", 101, 120), ("D6", 1, 3)], [("D7", 1, 30), ("D8", 1, 20)]]


def request_pages(parts: list[dict]) -> list[tuple[str, int]]:
    """The pages whose text a request carries, by the line that heads each page in its tender part."""
    text = next((p["text"] for p in parts if p.get("text", "").startswith("FÖRFRÅGNINGSUNDERLAG")), "")
    return [(line.split(" ")[1], int(line.split(" ")[3])) for line in text.splitlines() if line.startswith("--- D")]


def shown_pages(first: Path, parts: list[dict]) -> list[tuple[str, int]]:
    """The pages of the PDFs a request shows: each file it names by its sha256, read as the page texts of the tender's
    PDFs, whole or cut."""
    intake = json.loads((first / "intake.json").read_text())
    texts = {(f["id"], p["p"]): p["text"].strip() for f in intake["files"] if "id" in f for p in f["pages"]}
    files = [*(Path(f["path"]) for f in intake["files"] if f.get("kind") == "pdf"), *(first / "cuts").glob("*.pdf")]
    by_sha = {hashlib.sha256(f.read_bytes()).hexdigest(): f for f in files}
    out = []
    for part in parts:
        if "inline_data" in part:
            pdf_file = pdfium.PdfDocument(by_sha[part["inline_data"]["sha256"]])
            seen = [pdf_file[i].get_textpage().get_text_range().strip() for i in range(len(pdf_file))]
            out += [next(k for k, t in texts.items() if t == page) for page in seen]
    return out


def test_each_closing_request_carries_only_what_its_task_needs(world, monkeypatch):
    """The two reviews and the counts carry the calculation and no page and no file, and their instructions say so:
    they say the whole tender follows no more, and that a quote must be one the calculation already holds. Each docs
    request carries the text and the PDF of its own pages and of no other, and its instructions say it holds pages of
    the tender. Every page of the tender is in exactly one docs request, and a document of PAGES pages or fewer is not
    cut in two. Every closing request asks gemini-4-hydrogen for an answer of at most 65,536 tokens, the counts at
    medium thinking and the others at high."""
    monkeypatch.setattr(read, "PAGES", 2)
    first, intake, plans = with_plans(world)
    assert plans == "D2"     # Beskrivning.docx D1 (1 page), Ritningar.pdf D2 (3 pages), Witty Pro.pdf D3 (1 page)
    every = [(f["id"], p["p"]) for f in intake["files"] if "id" in f for p in f["pages"]]
    records = {r["step"]: r for r in (json.loads(p.read_text()) for p in (first / "calls").glob("*.json"))}
    closing = [s for s in records if s in ("review-a", "review-b", "antal") or s.startswith("docs-")]
    assert sorted(closing) == ["antal", "docs-1", "docs-2", "docs-3", "review-a", "review-b"]
    frame = records["frame"]["request"]["contents"][0]["parts"][0]["text"]
    contract = frame.split(read.FORMAT)[1]
    assert "interface ProjectBundle" in contract and read.CONTRACT.read_text().startswith(contract)
    assert all(field not in contract for field in ("qualityReview", "rowContext", "materialIds"))
    for step in closing:
        r = records[step]
        assert r["request"]["contents"][0]["parts"][0]["text"].endswith(read.FORMAT + contract)
        assert (r["model"], r["thinking"], r["request"]["generationConfig"]["maxOutputTokens"]) == (
            "gemini-4-hydrogen", "medium" if step == "antal" else "high", 65536), step
    for step in ("review-a", "review-b", "antal"):
        head, kalkyl, last = records[step]["request"]["contents"][0]["parts"]
        assert read.WHOLE not in head["text"] and read.CALCULATED in head["text"]
        assert kalkyl["text"].startswith("KALKYL\n") and "docs" not in json.loads(kalkyl["text"][7:])
        assert last == {"text": (read.TALLY if step == "antal" else read.REVIEW[step])[1]}
    held = {}
    for step in sorted(s for s in closing if s.startswith("docs-")):
        parts = records[step]["request"]["contents"][0]["parts"]
        assert read.WHOLE not in parts[0]["text"] and read.SOME in parts[0]["text"]
        held[step] = request_pages(parts)
        assert held[step] == named_pages(parts[-1]["text"])
        assert shown_pages(first, parts) == [p for p in held[step] if p[0] != "D1"]    # D1 is a DOCX: text alone
    assert held == {"docs-1": [("D1", 1)], "docs-2": [("D2", 1), ("D2", 2)], "docs-3": [("D2", 3), ("D3", 1)]}
    assert sorted(p for pages in held.values() for p in pages) == sorted(every)


def test_the_page_summaries_and_the_form_fields_of_every_pile_make_one_result_in_the_tenders_order(world, monkeypatch):
    """Each docs request answers the summaries of its pages and the fields of the tender form that stand on them. The
    result has every page's summary, and the fields of all the requests as one form in the tender's order, also when a
    later pile answers first. A rerun asks none of them again."""
    lines = {("D2", 1): "Plan 1 hall", ("D2", 2): "Plan 2 kok", ("D2", 3): "Plan 3 bad",
             ("D3", 1): "Produktblad Witty Pro"}
    def answered(parts: list) -> dict:
        asked = parts[-1]["text"]
        pages = named_pages(asked)
        if ("D2", 1) in pages:      # the first pile with a field answers once the last one's record is written
            for _ in range(1000):
                if list((world["data"] / "runs").glob("*/*/calls/*-docs-3.json")):
                    break
                threading.Event().wait(0.01)
        fields = [{"section": "Anbud", "label": lines[p], "kind": "text", "unit": "",
                   "refs": [{"d": p[0], "p": p[1], "q": lines[p]}], "answer": None} for p in pages if p in lines]
        return {**summaries(asked), "form": fields}

    monkeypatch.setitem(ANSWERS, "docs", (ANSWERS["docs"][0], answered))
    monkeypatch.setattr(read, "PAGES", 2)
    first, _, _ = with_plans(world)
    b = json.loads((first / "bundle.json").read_text())
    assert [(d["id"], [pg["summary"] for pg in d["pages"]]) for d in b["docs"]] == [
        ("D1", ["D1 sida 1"]), ("D2", ["D2 sida 1", "D2 sida 2", "D2 sida 3"]), ("D3", ["D3 sida 1"])]
    assert [(s["title"], [(f["label"], f["src"]["d"], f["src"]["p"]) for f in s["fields"]])
            for s in b["anbud"]["sections"]] == [
        ("Anbud", [("Plan 1 hall", "D2", 1), ("Plan 2 kok", "D2", 2), ("Plan 3 bad", "D2", 3),
                   ("Produktblad Witty Pro", "D3", 1)])]
    sent = len(world["sent"])
    run.main([*world["args"], "--run-id", first.name])
    assert len(world["sent"]) == sent


def test_the_contract_terms_are_asked_in_the_lists_request_and_are_rows_of_it(world):
    """The list's request also asks for every contract term that is not yet a row of it, also one the tender addresses
    to the main contractor, quoted by the whole sentence that states it. A term its page leaves open says so and quotes
    the sentence that leaves it open. A request of a few pages sees neither the rest of its document nor the other
    documents, so it is not asked whether a term's amount is given anywhere or whether a document a term names is in
    the tender. A term is a row of kind villkor, and no post has to take it."""
    first = run.main(world["args"])
    _, asked = world["texts"]["list"]
    assert "varje avtalsvillkor som inte redan står som en egen rad" in asked
    assert "också när underlaget riktar det till entreprenören i allmänhet, totalentreprenören" in asked
    assert "q hela den mening där just det villkoret står" in asked
    assert ("Ta också med ett villkor som underlaget självt lämnar öppet, med en mening som säger att det bestäms "
            "senare, enligt överenskommelse eller senare besked, eller som lämnar en uppgift tom: säg i text vad som "
            "är öppet och citera den meningen.") in asked
    assert not any(t in asked for t in ("någonstans", "inte finns i underlaget", "Skriv inte att något saknas"))
    b = json.loads((first / "bundle.json").read_text())
    assert [(k["id"], k["cat"], k["status"], [r["q"] for r in k["refs"]]) for k in b["krav"] if k["cat"] == "villkor"
            ] == [("K4", "villkor", "info", ["Garantitiden är fem år."])]


FORM = [{"section": "Anbud", "label": "Anbudssumma", "kind": "price", "unit": "kr",
         "refs": [{"d": "D3", "p": 1, "q": "Anbudssumma"}],
         "answer": {"value": "175 000", "refs": [{"d": "D1", "p": 1, "q": "till ett pris av [belopp maskerat] kr"}]}},
        {"section": "A-priser", "label": "Timpris elektriker", "kind": "price", "unit": "kr/tim",
         "refs": [{"d": "D3", "p": 1, "q": "Timpris elektriker"}], "answer": None},
        {"section": "A-priser", "label": "Paslag material", "kind": "pct", "unit": "%",
         "refs": [{"d": "D3", "p": 1, "q": "Paslag material"}],
         "answer": {"value": "10", "refs": [{"d": "D1", "p": 1, "q": "Laddplatserna skyltas."}]}},
        {"section": "Villkor", "label": "Garantitid", "kind": "text", "unit": "",
         "refs": [{"d": "D3", "p": 1, "q": "Garantitid"}],
         "answer": {"value": "fem år", "refs": [{"d": "D1", "p": 1, "q": "Garantitiden är fem år."}]}},
        {"section": "Villkor", "label": "Anbudet galler till", "kind": "text", "unit": "",
         "refs": [{"d": "D3", "p": 1, "q": "Anbudet galler till"}],
         "answer": {"value": "2027-01-31", "refs": [{"d": "D1", "p": 1, "q": "Anbudet gäller till 2027-01-31."}]}},
        {"section": "Underskrift", "label": "Namnteckning", "kind": "text", "unit": "",
         "refs": [{"d": "D3", "p": 1, "q": "Namnteckning"}], "answer": None},
        {"section": "Underskrift", "label": "Befattning", "kind": "text", "unit": "",
         "refs": [{"d": "D3", "p": 1, "q": "Befattning"}], "answer": None}]


def test_the_form_fields_keep_their_source_and_only_a_checked_answer_fills_one(world, monkeypatch):
    """With a tender form in the tender, the docs request that carries its pages lists the form's fields with a quote of
    each label. A field keeps the checked quote as its source, and one whose label quote is not on the page is
    dropped. An answer fills a field only when its quote checked and the field is not a price or a percentage; every
    other field is the estimator's to fill. A second run makes no model request and writes the same bundle."""
    tender = Path(world["args"][0])
    (tender / "anbudsformular.pdf").write_bytes(pdf(["Anbudsformular", "Anbud", "Anbudssumma kr", "A-priser",
                                                     "Timpris elektriker kr/tim", "Paslag material %", "Villkor",
                                                     "Garantitid",
                                                     "Anbudet galler till", "Underskrift", "Namnteckning"]))
    monkeypatch.setitem(ANSWERS, "docs", (ANSWERS["docs"][0],
                                          lambda parts: {**summaries(parts[-1]["text"]), "form": FORM}))
    first = run.main(world["args"])
    sent = len(world["sent"])
    assert sorted(step for step, _, _ in world["sent"][-4:]) == ["antal", "docs", "review-a", "review-b"]
    assert (first / "calls" / "009-docs-1.json").is_file()
    before, asked = world["texts"]["docs"]
    assert before is None and "form är fälten i anbudsformuläret" in asked    # the tender's last PDF, no calculation
    bundle = (first / "bundle.json").read_bytes()
    b = json.loads(bundle)
    assert [(s["id"], s["title"], [f["id"] for f in s["fields"]]) for s in b["anbud"]["sections"]] == [
        ("s1", "Anbud", ["A1"]), ("s2", "A-priser", ["A2", "A3"]), ("s3", "Villkor", ["A4", "A5"]),
        ("s4", "Underskrift", ["A6"])]
    fields = [f for s in b["anbud"]["sections"] for f in s["fields"]]
    assert [(f["label"], f["kind"], f.get("unit"), f["src"]) for f in fields] == [
        ("Anbudssumma", "price", "kr", {"d": "D3", "p": 1, "q": "Anbudssumma"}),
        ("Timpris elektriker", "price", "kr/tim", {"d": "D3", "p": 1, "q": "Timpris elektriker"}),
        ("Paslag material", "pct", "%", {"d": "D3", "p": 1, "q": "Paslag material"}),
        ("Garantitid", "readonly", None, {"d": "D3", "p": 1, "q": "Garantitid"}),
        ("Anbudet galler till", "text", None, {"d": "D3", "p": 1, "q": "Anbudet galler till"}),
        ("Namnteckning", "text", None, {"d": "D3", "p": 1, "q": "Namnteckning"})]
    assert [(f["label"], f.get("value"), f.get("valueSrc")) for f in fields if "value" in f or "valueSrc" in f] == [
        ("Garantitid", "fem år", {"d": "D1", "p": 1, "q": "Garantitiden är fem år."})]
    report = json.loads((first / "report.json").read_text())
    assert report["form"] == {"fields": 6, "filled": 1, "dropped": 1}
    assert [(d["kind"], d["item"], d["ref"]["q"]) for d in report["dropped"] if d["kind"] == "form"] == [
        ("form", "Anbudet galler till", "Anbudet gäller till 2027-01-31."), ("form", "Befattning", "Befattning")]
    second = run.main([*world["args"], "--run-id", first.name])
    assert second == first and len(world["sent"]) == sent
    assert (second / "bundle.json").read_bytes() == bundle


TALLIES = [{"what": "Laddboxar", "n": 14, "how": "Står i beskrivningen.",
            "src": {"d": "D1", "p": 1, "q": "14 st Hager Witty Pro laddboxar"}, "refs": [], "posts": ["1.1", "9.9"]},
           {"what": "Laddplatser", "n": 14, "how": "En per laddbox.", "src": None,
            "refs": [{"d": "D1", "p": 1, "q": "komplett installation av 14 st"}], "posts": ["1.1"]},
           {"what": "Skyltar", "n": 14, "how": "En per plats.",
            "src": {"d": "D1", "p": 1, "q": "Laddplatserna skyltas."}, "refs": []},
           {"what": "Mätare", "n": 2, "how": "Antaget.", "src": {"d": "D1", "p": 1, "q": "2 st mätare"}, "refs": []},
           {"what": "Produktblad", "n": 1, "how": "Ett blad.", "src": {"d": "D2", "p": 1, "q": "Laddbox 11 kW, 3-fas"},
            "refs": []},
           {"what": "Lastbalanseringar", "n": None, "how": "Anges inte.", "src": None, "refs": []},
           {"what": "", "n": 3, "how": "", "src": None, "refs": []}]


def test_a_count_is_stated_only_when_the_line_the_reading_names_checked(world, monkeypatch):
    """The counts the calculation rests on are asked beside the review, given the calculation, and become the first
    quantity table, each row marked. A count is stated (B) when the line the reading names as stating it, in digits or
    in words, checked; a count whose number only another quote holds, or whose line is not on the page, is the
    reading's own (A), and one with no number is unknown (SM). On a tender with an AF a count of risers quoted the
    risers' labels and read as stated, so a quote of refs never states a count. A null line is no ref and no dropped
    quote."""
    monkeypatch.setitem(ANSWERS, "antal", (ANSWERS["antal"][0], {"tallies": TALLIES}))
    frame = {**ANSWERS["frame"][1], "tables": [{"id": "rum", "title": "Rum", "cols": [], "rows": []}]}
    monkeypatch.setitem(ANSWERS, "frame", (ANSWERS["frame"][0], frame))
    first = run.main(world["args"])
    calc, asked = world["texts"]["antal"]
    assert calc.startswith("KALKYL\n") and "raden där underlaget anger just detta antal" in asked
    assert "i singular" in asked
    b = json.loads((first / "bundle.json").read_text())
    table = b["tables"][0]
    assert [t["id"] for t in b["tables"]] == ["counts", "rum"]
    assert [c["k"] for c in table["cols"]] == ["what", "n", "how"]
    assert [(r["cells"]["what"], r["cells"].get("n"), r["lvl"], [x["q"] for x in r["refs"]], r.get("posts"))
            for r in table["rows"]] == [
        ("Laddboxar", 14, "B", ["14 st Hager Witty Pro laddboxar"], ["1.1"]),
        ("Laddplatser", 14, "A", ["komplett installation av 14 st"], ["1.1"]),
        ("Skyltar", 14, "B", ["Laddplatserna skyltas."], None),
        ("Mätare", 2, "A", [], None),
        ("Produktblad", 1, "B", ["Laddbox 11 kW, 3-fas"], None),
        ("Lastbalanseringar", None, "SM", [], None)]
    report = json.loads((first / "report.json").read_text())
    assert report["counts"] == {"stated": 3, "counted": 0, "worked_out": 2, "unknown": 1}
    assert [(d["kind"], d["ref"]["q"]) for d in report["dropped"] if d["kind"] == "tallies"] == [
        ("tallies", "2 st mätare")]


def test_the_body_is_the_request_in_recorded_form_and_no_token_is_kept(world, monkeypatch, tmp_path, capsys):
    """The body on the wire is byte for byte the request in recorded form, each file named by its sha256. Every request
    carries the AI gateway's token and names its run and step. No token lands in a file of the data home or the
    output."""
    (tmp_path / "contract.ts").write_text(CONTRACT_TS)
    monkeypatch.setattr(read, "CONTRACT", tmp_path / "contract.ts")
    wires, inner = {}, urllib.request.urlopen

    def urlopen(req, timeout):
        wires[req.get_header("X-step")] = hashlib.sha256(req.data).hexdigest()
        return inner(req, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    first = run.main(world["args"])
    sent = world["sent"]
    assert wires == WIRE, "the request body is no longer the one built before"
    assert {token for _, token, _ in sent} == {TOKEN}
    assert set(world["addresses"]) == {f"https://ai-gateway.test/generate/{read.LIST['model']}",
                                       f"https://ai-gateway.test/generate/{read.CALCULATION['model']}"}
    assert {r for r, _ in world["named"]} == {f"brf-test/{first.name}"}
    assert sorted(s for _, s in world["named"]) == sorted(WIRE)
    out = capsys.readouterr()
    assert leaks(world["data"]) == [] and TOKEN not in out.out + out.err


def test_plan_on_a_stored_reading_asks_nothing(world, monkeypatch, tmp_path, capsys):
    """Each record holds its request as it went on the wire (WIRE), so --plan on a stored reading says nothing is
    asked, and continuing it asks nothing."""
    (tmp_path / "contract.ts").write_text(CONTRACT_TS)
    monkeypatch.setattr(read, "CONTRACT", tmp_path / "contract.ts")
    first = run.main(world["args"])
    held = [json.loads(p.read_text()) for p in (first / "calls").glob("*.json")]
    assert {r["step"]: hashlib.sha256(json.dumps(r["request"]).encode()).hexdigest() for r in held} == WIRE
    world["sent"].clear()
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    assert "nothing is asked; every step's request is the one its record holds" in capsys.readouterr().out
    run.main([*world["args"], "--run-id", first.name])
    assert world["sent"] == []


def test_the_ai_gateways_refusal_stops_the_run_at_once_and_it_continues_later(world, capsys):
    """The AI gateway refuses the section request with its own 429. The run stops at once with the AI gateway's words,
    tries nothing again and waits for nothing, and --run-id continues it once the AI gateway lets requests through."""
    world["fail"] = lambda n: http_error(429, REFUSED, **{"X-AI-Gateway": "refused"}) if n == 4 else None
    with pytest.raises(SystemExit) as stopped:
        run.main(world["args"])
    [stopped_run] = (world["data"] / "runs" / "brf-test").iterdir()
    assert str(stopped.value) == f"stopped: {REFUSED}\nrerun with --run-id {stopped_run.name} to continue"
    assert [step for step, _, _ in world["sent"]] == ["list", "list", "frame", "posts"] and world["slept"] == []
    world["fail"] = lambda n: None
    run.main([*world["args"], "--run-id", stopped_run.name])
    assert sorted(step for step, _, _ in world["sent"][4:]) == ["antal", "docs", "posts", "review-a", "review-b"]
    assert [i["outcome"] for i in json.loads((stopped_run / "run.json").read_text())["invocations"]] == [
        f"stopped: {REFUSED}", "done"]


def test_a_busy_vertex_is_waited_out(world):
    """Vertex AI answers 429 RESOURCE_EXHAUSTED for five minutes of waiting, as it did when eight section requests ran
    at once. The run waits it out by itself and finishes. The wait after the answer that names a delay is that
    delay."""
    world["fail"] = lambda n: http_error(429, BUSY_42S if n == 1 else BUSY) if sum(world["slept"]) < 300 else None
    finished = run.main(world["args"])
    assert [i["outcome"] for i in json.loads((finished / "run.json").read_text())["invocations"]] == ["done"]
    assert (finished / "report.json").is_file() and 42 in world["slept"]
    assert sorted(p.name for p in (finished / "calls").glob("*-list-*")) == ["001-list-1.json", "002-list-2.json"]


@pytest.mark.parametrize(("finish", "reason"), [("MAX_TOKENS", "cut"), ("SAFETY", "incomplete")])
def test_an_answer_cut_at_the_answer_limit_ends_the_run_with_its_own_reason_and_it_continues(world, finish, reason):
    """The frame's answer reaches the model's answer limit and is cut off in the middle. The run stops, keeps the cut
    text beside the records and says where, and the frame's failure and the run's end say why in one word, cut, which
    the app says to the estimator in its own words. An answer that ends for another reason keeps the word incomplete.
    Once a cut answer said incomplete too, and the app could say only that something went wrong. --run-id asks the
    frame again and finishes."""
    world["finish"] = lambda step: finish if step == "frame" else "STOP"
    with pytest.raises(SystemExit) as ended:
        run.main(world["args"])
    [stopped] = (world["data"] / "runs" / "brf-test").iterdir()
    kept = stopped / "calls" / "003-frame.incomplete.json"
    assert str(ended.value) == (f"stopped: frame: the answer is not complete ({finish}); its raw text is kept in "
                                f"{kept}\nrerun with --run-id {stopped.name} to continue")
    told = [json.loads(line) for line in (stopped / "events.jsonl").read_text().splitlines()]
    assert [(e["step"], e["event"], e.get("outcome"), e["reason"]) for e in told[-2:]] == [
        ("frame", "fail", None, reason), ("run", "end", "stopped", reason)]
    assert json.loads(kept.read_text())["finish"] == finish
    world["finish"] = lambda step: "STOP"
    run.main([*world["args"], "--run-id", stopped.name])
    assert [step for step, _, _ in world["sent"][:4]] == ["list", "list", "frame", "frame"]
    assert (stopped / "report.json").is_file()


NO_TOKEN = "The AI gateway needs the caller's token, AI_GATEWAY_TOKEN, as a bearer token."   # its own 401, plain text


def test_a_token_refused_on_every_try_stops_the_run_and_it_continues(world):
    """The AI gateway refuses the token on all TRIES tries of the section request, and the token in .env has changed
    after each 401. The run stops with the plain message of any stop, and --run-id continues it without asking a step
    that has a record. Once the last 401 ended the tries with no answer and the reading crashed on it."""
    def refused(n):
        if not 4 <= n < 4 + read.TRIES:
            return None
        (world["data"] / ".env").write_text(f"AI_GATEWAY_URL=https://ai-gateway.test/\nAI_GATEWAY_TOKEN={TOKEN}-{n}\n")
        return http_error(401, NO_TOKEN)
    world["fail"] = refused
    with pytest.raises(SystemExit) as stopped:
        run.main(world["args"])
    [stopped_run] = (world["data"] / "runs" / "brf-test").iterdir()
    assert str(stopped.value) == f"stopped: HTTP 401: {NO_TOKEN}\nrerun with --run-id {stopped_run.name} to continue"
    assert [step for step, _, _ in world["sent"]] == ["list", "list", "frame"] + ["posts"] * read.TRIES
    assert world["slept"] == []
    run.main([*world["args"], "--run-id", stopped_run.name])
    assert sorted(step for step, _, _ in world["sent"][3 + read.TRIES:]) == [
        "antal", "docs", "posts", "review-a", "review-b"]
    assert [i["outcome"][:17] for i in json.loads((stopped_run / "run.json").read_text())["invocations"]] == [
        "stopped: HTTP 401", "done"]


def test_a_vertex_busy_on_every_try_stops_the_run(world):
    """Vertex AI answers 429 on all TRIES tries of each of the list's two requests. Each waits between tries and not
    after the last, then the run stops with the plain message of any stop."""
    world["fail"] = lambda n: http_error(429, BUSY)
    with pytest.raises(SystemExit) as stopped:
        run.main(world["args"])
    assert str(stopped.value).startswith(f"stopped: HTTP 429: {BUSY}\nrerun with --run-id ")
    assert len(world["sent"]) == 2 * read.TRIES and len(world["slept"]) == 2 * (read.TRIES - 1)


@pytest.mark.parametrize(("env", "fail", "says"), [
    ("AI_GATEWAY_TOKEN=x\n", lambda n: None, "no AI_GATEWAY_URL in the environment or "),
    ("AI_GATEWAY_URL=https://ai-gateway.test\n", lambda n: None, "no AI_GATEWAY_TOKEN in the environment or "),
    (None, lambda n: http_error(400, f'{{"error": "bad request from {TOKEN}"}}') if n == 1 else None, "HTTP 400"),
], ids=["no gateway", "no token", "an error echoes the token"])
def test_gateway_failure_says_what_to_do(world, capsys, env, fail, says):
    """Without the AI gateway's address or token the run stops with one sentence that names what is missing. An error
    message that echoes the token is kept without it."""
    if env is not None:
        (world["data"] / ".env").write_text(env)
    world["fail"] = fail
    with pytest.raises(SystemExit) as stopped:
        run.main(world["args"])
    assert says in str(stopped.value) and TOKEN not in str(stopped.value)
    out = capsys.readouterr()
    assert leaks(world["data"]) == [] and TOKEN not in out.out + out.err


def files(folder: Path) -> dict:
    """{path: bytes} of every file under folder."""
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def reword_frame(monkeypatch, aside=None):
    """Change the frame's closing instruction; with aside, its answer sets aside those entries instead."""
    monkeypatch.setattr(read, "FRAME", (read.FRAME[0], read.FRAME[1] + " Var noggrann."))
    if aside is not None:
        key, frame = ANSWERS["frame"]
        monkeypatch.setitem(ANSWERS, "frame", (key, {**frame, "aside": aside}))


def steps(world) -> list:
    return sorted(step for step, _, _ in world["sent"])


def test_a_changed_wording_asks_that_step_and_each_later_step_whose_request_changed(world, monkeypatch):
    """With the frame's wording changed, continuing a finished run asks the frame. When its new answer differs, the
    section, the two reviews and the counts, whose requests carry it, are asked too; when it is the same, nothing else
    is. The list and the summaries, whose requests are as before, are never asked again."""
    first = run.main(world["args"])
    world["sent"].clear()
    reword_frame(monkeypatch, aside=[])
    run.main([*world["args"], "--run-id", first.name])
    assert steps(world) == ["antal", "frame", "posts", "review-a", "review-b"]
    world["sent"].clear()
    monkeypatch.setattr(read, "FRAME", (read.FRAME[0], read.FRAME[1] + " Var noggrann igen."))
    run.main([*world["args"], "--run-id", first.name])
    assert steps(world) == ["frame"]


def test_a_replaced_record_is_moved_aside_and_kept(world, monkeypatch):
    """The record a new answer replaces is moved to calls-<time>/ as it was, never removed."""
    first = run.main(world["args"])
    before = (first / "calls" / "003-frame.json").read_bytes()
    reword_frame(monkeypatch)
    run.main([*world["args"], "--run-id", first.name])
    [moved] = first.glob("calls-*")
    assert [p.name for p in moved.iterdir()] == ["003-frame.json"]
    assert (moved / "003-frame.json").read_bytes() == before
    assert (first / "calls" / "003-frame.json").read_bytes() != before


@pytest.mark.parametrize("fresh", [False, True])
def test_a_cut_intake_continued_reads_only_the_files_left_and_fresh_reads_every_file(world, monkeypatch, fresh):
    """Intake cut at the product sheet has kept the description it read before. Continued, the run does not read the
    description again, and keeps nothing of the cut once intake.json is written. --fresh is asked for when intake
    changed, so it reads that file again and uses nothing an older intake kept."""
    def cut(*args):
        raise KeyboardInterrupt
    pdf_pages = intake_module.pdf_pages
    monkeypatch.setattr(intake_module, "pdf_pages", cut)
    with pytest.raises(KeyboardInterrupt):
        run.main(world["args"])
    monkeypatch.setattr(intake_module, "pdf_pages", pdf_pages)
    [made] = (world["data"] / "runs" / "brf-test").iterdir()
    page = made / "b" / "pages" / "D1-1.webp"
    drawn = page.stat().st_mtime_ns
    run.main([*world["args"], "--run-id", made.name, *(["--fresh"] if fresh else [])])
    assert (page.stat().st_mtime_ns != drawn) == fresh
    assert not (made / "intake").exists()


def test_a_record_written_before_requests_were_compared_is_kept_when_its_request_is_the_same(world):
    """A record written before this change also holds what its request cost, and its report lists no records.
    Continuing such a reading with unchanged code asks nothing and leaves the records as they were."""
    first = run.main(world["args"])
    for p in (first / "calls").glob("*.json"):
        p.write_text(json.dumps({**json.loads(p.read_text()), "usd": 0.0123}, ensure_ascii=False, indent=1))
    report = json.loads((first / "report.json").read_text())
    (first / "report.json").write_text(json.dumps({k: v for k, v in report.items() if k != "calls"}))
    old = files(first / "calls")
    world["sent"].clear()
    run.main([*world["args"], "--run-id", first.name])
    assert world["sent"] == [] and files(first / "calls") == old


def test_plan_asks_nothing_writes_nothing_and_names_the_step_and_the_part(world, monkeypatch, capsys):
    """--plan on an unchanged reading says nothing is asked. With the frame's wording changed it names the frame and
    the part of its request that differs, and each later step that takes its answer, and asks and writes nothing."""
    first = run.main(world["args"])
    world["sent"].clear()
    before = files(world["data"])
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    assert "nothing is asked; every step's request is the one its record holds" in capsys.readouterr().out
    reword_frame(monkeypatch)
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    out = capsys.readouterr().out.splitlines()
    assert world["sent"] == [] and files(world["data"]) == before
    assert out[2].startswith("frame: asked, the closing instruction from character ")
    assert out[2].endswith(': stored " poster tar citerar.", now " poster tar citerar. Var noggrann."')
    assert out[3:] == [f"{s}: asked when the new answer of frame differs from the stored one"
                       for s in ("posts-1", "review-a", "review-b", "antal")]


def test_from_copies_a_reading_and_leaves_its_source_byte_for_byte(world, monkeypatch, tmp_path):
    """--from starts a run in --runs as a copy of a stored one and continues it there; the source is not changed."""
    source = run.main(world["args"])
    before = files(source)
    world["sent"].clear()
    reword_frame(monkeypatch)
    copy = run.main([*world["args"], "--from", str(source), "--runs", str(tmp_path / "copies")])
    assert copy.parent == tmp_path / "copies" / "brf-test" and steps(world) == ["frame"]
    assert files(source) == before
    assert json.loads((copy / "run.json").read_text())["from"] == str(source)
    assert (copy / "bundle.json").is_file()


def test_a_reading_stored_before_the_file_check_keeps_its_result_until_it_is_built_again(world, monkeypatch):
    """A reading stored before the file check has an intake that lists a DWG as unread and nothing more, and a result
    that names it in a group of its own (unrendered). --only, and a continue that stops before the result, leave that
    result as it was and write no file check beside it, so the app counts the DWG once, from the group. A continue to
    the end writes the result without the group and, beside it, b/files.json with the DWG as a drawing not read."""
    tender = Path(world["args"][0])
    (tender / "Plan.dwg").write_bytes(b"AC1032")
    first = run.main(world["args"])
    stored = json.loads((first / "intake.json").read_text())
    stored["files"] = [{k: v for k, v in f.items() if k not in ("why", "reason")} for f in stored["files"]]
    (first / "intake.json").write_text(json.dumps(stored))
    (first / "files.json").unlink()
    (first / "b" / "files.json").unlink(missing_ok=True)     # absent before the result wrote one
    old = {**json.loads((first / "bundle.json").read_text()), "unrendered": [
        {"label": "DWG", "files": 1, "note": "Filformatet kan inte läsas; innehållet är inte med i kalkylen."}]}
    (first / "bundle.json").write_text(json.dumps(old))
    result = (first / "bundle.json").read_bytes()

    run.main([*world["args"], "--run-id", first.name, "--only", "list-1"])
    assert not (first / "b" / "files.json").exists() and (first / "bundle.json").read_bytes() == result
    reword_frame(monkeypatch)
    world["fail"] = lambda n: http_error(429, REFUSED, **{"X-AI-Gateway": "refused"})
    with pytest.raises(SystemExit):
        run.main([*world["args"], "--run-id", first.name])
    assert not (first / "b" / "files.json").exists() and (first / "bundle.json").read_bytes() == result

    world["fail"] = lambda n: None
    run.main([*world["args"], "--run-id", first.name])
    assert "unrendered" not in json.loads((first / "bundle.json").read_text())
    assert [(f["name"], f["kind"], f.get("reason")) for f in json.loads((first / "b" / "files.json").read_text())] == [
        ("Beskrivning.docx", "docx", None), ("Plan.dwg", "unread", "dwg"), ("Witty Pro.pdf", "pdf", None)]


def test_only_asks_one_step_and_leaves_the_result_the_report_and_the_other_records(world, monkeypatch, capsys):
    """--only asks the one step whose wording changed, keeps its answer in calls/ and builds no result: the other
    records, bundle.json and report.json are as they were, and the scorecard does not judge the run. --plan then names
    the part of each later request that carries the new answer. Continuing the run asks those steps, once, and the run
    is judged again."""
    first = run.main(world["args"])
    before = files(first)
    world["sent"].clear()
    reword_frame(monkeypatch, aside=[])
    run.main([*world["args"], "--run-id", first.name, "--only", "frame"])
    assert steps(world) == ["frame"]
    after = files(first)
    changed = {p.relative_to(first).as_posix() for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
    assert {"calls-" if c.startswith("calls-") else c for c in changed} == {
        "calls/003-frame.json", "calls-", "run.json", "events.jsonl"}
    assert scorecard.mixed(first) == "step frame was asked again after its result was built"
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    assert [line.split(", which carries ")[0] for line in capsys.readouterr().out.splitlines()[2:]] == [
        "posts-1: asked, the part RAM", "review-a: asked, the part KALKYL", "review-b: asked, the part KALKYL",
        "antal: asked, the part KALKYL"]
    world["sent"].clear()
    run.main([*world["args"], "--run-id", first.name])
    assert steps(world) == ["antal", "posts", "review-a", "review-b"] and scorecard.mixed(first) is None


def test_only_asks_nothing_when_the_steps_request_is_unchanged(world, capsys):
    """--only on a step whose request is the one its record holds asks nothing and changes no record."""
    first = run.main(world["args"])
    before = files(first)
    world["sent"].clear()
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--only", "list-1"])
    assert world["sent"] == []
    assert capsys.readouterr().out.splitlines()[-1] == (
        "only list-1: its request is the one its record holds, so nothing was asked")
    after = files(first)
    assert sorted(p.name for p in before.keys() | after.keys() if before.get(p) != after.get(p)) == [
        "events.jsonl", "run.json"]


def ask_terms_again(world, monkeypatch, first: Path, n: int, *quotes: str) -> None:
    """--only list-1 with its wording changed for the n-th time, the new answer's term quoting quotes."""
    monkeypatch.setitem(ANSWERS, "list", (ANSWERS["list"][0], {"krav": [
        *KRAV, {**TERM, "refs": [{"d": "D1", "p": 1, "q": q} for q in quotes]}]}))
    monkeypatch.setattr(read, "BATCH", (BATCH[0], BATCH[1] + " Var noggrann." * n))
    run.main([*world["args"], "--run-id", first.name, "--only", "list-1"])


def compare(world, first: Path) -> list:
    """What eval/compare.py prints for the list of first after the header, with one known miss of the tender, the
    term's sentence, and one of another tender."""
    (world["data"] / "eval").mkdir(exist_ok=True)
    (world["data"] / "eval" / "misses.json").write_text(json.dumps([
        {"id": "m1", "slug": "brf-test", "kind": "contract term", "where": [
            {"file": "Beskrivning.docx", "p": 1, "q": "Garantitiden är fem år."}]},
        {"id": "m2", "slug": "another tender", "kind": "contract term", "where": []}]))
    out = subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "compare.py"), str(first), "list-1"],
                         capture_output=True, text=True, env={**os.environ, "ESTIM_DATA": str(world["data"])})
    assert out.returncode == 0, out.stderr
    return out.stdout.splitlines()[3:]


def test_compare_says_which_answer_quotes_each_known_miss_and_how_many_quotes_fail(world, monkeypatch):
    """After --only asks the list again, eval/compare.py says for the tender's known miss whether the old and the new
    answer quote its line, and how many quotes of each fail the quote check."""
    first = run.main(world["args"])
    ask_terms_again(world, monkeypatch, first, 1, "står inte där")
    assert compare(world, first) == [
        "  m1 (contract term): old quotes its line, new does not quote its line",
        "  quotes that fail the check: old 0, new 1",
        "  of 1 known misses of brf-test the new answer loses 1 and gains 0"]


def test_compare_takes_the_answer_the_last_only_replaced(world, monkeypatch):
    """Asked twice with --only, the list has two records moved aside. eval/compare.py compares the answer in calls/
    with the one the second --only replaced, the answer of the first, not with the reading's first answer."""
    first = run.main(world["args"])
    ask_terms_again(world, monkeypatch, first, 1, "står inte där")
    ask_terms_again(world, monkeypatch, first, 2, "står inte där", "inte heller detta")
    assert len(list(first.glob("calls-*"))) == 2
    assert compare(world, first) == [
        "  m1 (contract term): old does not quote its line, new does not quote its line",
        "  quotes that fail the check: old 1, new 2",
        "  of 1 known misses of brf-test the new answer loses 0 and gains 0"]


def test_a_record_no_step_uses_any_more_is_moved_aside_so_the_result_comes_from_every_record(world, monkeypatch):
    """When the frame's new answer has no section, the section's record is used by no step: it is moved aside with the
    records the frame, the reviews and the counts replaced, and the result is built from every record left in
    calls/."""
    first = run.main(world["args"])
    reword_frame(monkeypatch)
    key, frame = ANSWERS["frame"]
    monkeypatch.setitem(ANSWERS, "frame", (key, {**frame, "sections": [], "outline": []}))
    run.main([*world["args"], "--run-id", first.name])
    [moved] = first.glob("calls-*")
    assert sorted(p.name for p in moved.iterdir()) == [
        "003-frame.json", "004-posts-1.json", "005-review-a.json", "006-review-b.json", "007-antal.json"]
    assert "004-posts-1.json" not in scorecard.records(first) and scorecard.mixed(first) is None


def tender_text(world, first: Path) -> None:
    intake = json.loads((first / "intake.json").read_text())
    intake["files"][0]["pages"][0]["text"] += "\nEn ny rad."
    (first / "intake.json").write_text(json.dumps(intake, ensure_ascii=False))


@pytest.mark.parametrize(("change", "part", "carry"), [
    (lambda world, first, mp: mp.setattr(read, "TASK", read.TASK + " Var noggrann."), "the instructions",
     ["list-1", "list-2", "frame", "posts-1", "review-a", "review-b", "antal", "docs-1"]),
    (lambda world, first, mp: tender_text(world, first), "the tender text from character ",
     ["list-1", "frame", "posts-1", "docs-1"]),
    (lambda world, first, mp: (Path(world["args"][0]) / "Witty Pro.pdf").write_bytes(
        pdf(["Produktblad Witty Pro", "Laddbox 11 kW, 3-fas", "En ny rad"])),
     "the tender part [bifogad PDF: D2 | Witty Pro.pdf], its file", ["frame", "posts-1", "docs-1"]),
], ids=["the instructions", "the tender text", "an attached file"])
def test_a_change_to_what_requests_share_asks_each_step_that_carries_it(world, monkeypatch, capsys, change, part,
                                                                        carry):
    """The instructions are in every request, the shared ones or a closing request's own, and the tender text and an
    attached file are in each request that carries their page. A change to one of them makes --plan name that part for
    each step that carries it, and each step that takes their answers as asked when those differ; continuing the run
    asks the steps that carry it again, and no other."""
    first = run.main(world["args"])
    change(world, first, monkeypatch)
    world["sent"].clear()
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    planned = dict(line.split(": asked", 1) for line in capsys.readouterr().out.splitlines()[2:])
    assert list(planned) == [*(s for s in carry if s.startswith("list-")), "frame", "posts-1",
                             "review-a", "review-b", "antal", "docs-1"]
    assert all(planned[s].startswith(f", {part}") for s in carry)
    assert all(planned[s] == f" when the new answer of {carry[0]} differs from the stored one"
               for s in planned if s not in carry)
    run.main([*world["args"], "--run-id", first.name])
    assert steps(world) == sorted(s.split("-")[0] if s[:4] in ("list", "post", "docs") else s for s in carry)


def test_plan_says_the_reviews_are_asked_when_a_sections_lines_change(world, monkeypatch, capsys):
    """With the section request's wording changed, --plan names the section, and the two reviews and the counts,
    which carry its lines, as asked when its new answer differs."""
    first = run.main(world["args"])
    monkeypatch.setattr(read, "POSTS", (read.POSTS[0], read.POSTS[1] + " Var noggrann."))
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    out = capsys.readouterr().out.splitlines()[2:]
    assert out[0].startswith("posts-1: asked, the closing instruction from character ")
    assert out[1:] == [f"{s}: asked when the new answer of posts-1 differs from the stored one"
                       for s in ("review-a", "review-b", "antal")]


def test_a_reading_whose_frame_wrote_the_page_summaries_asks_the_frame_its_takers_and_the_pages(
        world, monkeypatch, capsys):
    """A reading made while the frame wrote the page summaries holds them in the frame's answer and has no record of a
    docs-N step. --plan names the frame by its closing instruction, the steps that take its answer, and each docs-N
    step as having no record. The stored summaries are no longer passed on, so the part that carries the frame's
    answer differs whatever the frame answers now. Continuing asks those steps and no other, and no later request
    carries the frame's summaries."""
    frame, piles, (key, answer) = read.FRAME, read.piles, ANSWERS["frame"]
    monkeypatch.setattr(read, "FRAME", (("meta", "docs", *frame[0][1:]),
                                        frame[1].replace("nycklarna: meta, ", "nycklarna: meta, docs, ")))
    monkeypatch.setattr(read, "piles", lambda pages: [])
    monkeypatch.setitem(ANSWERS, "frame", (key, {**answer, "docs": [
        {"id": "D1", "name": "Beskrivning", "pages": [{"p": 1, "summary": "Ramens sammanfattning"}]}]}))
    first = run.main(world["args"])
    monkeypatch.setattr(read, "FRAME", frame)
    monkeypatch.setattr(read, "piles", piles)
    world["sent"].clear()
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    out = capsys.readouterr().out.splitlines()[2:]
    assert out[0].startswith("frame: asked, the closing instruction from character ")
    assert [line.split(", which carries ")[0] for line in out[1:]] == [
        "posts-1: asked, the part RAM", "review-a: asked, the part KALKYL", "review-b: asked, the part KALKYL",
        "antal: asked, the part KALKYL", "docs-1: asked, no record"]
    assert all('\\"docs\\"' in line.split("stored ")[1].split(", now ")[0] for line in out[1:4])
    run.main([*world["args"], "--run-id", first.name])
    assert steps(world) == ["antal", "docs", "frame", "posts", "review-a", "review-b"]
    for step, part in (("posts", "RAM\n"), ("review-a", "KALKYL\n"), ("review-b", "KALKYL\n"), ("antal", "KALKYL\n")):
        assert "docs" not in json.loads(world["texts"][step][0].removeprefix(part)), step
    b = json.loads((first / "bundle.json").read_text())
    assert [(d["id"], [pg["summary"] for pg in d["pages"]]) for d in b["docs"]] == [
        ("D1", ["D1 sida 1"]), ("D2", ["D2 sida 1"])]


def test_plan_refuses_a_run_made_with_another_model(world):
    """--plan with another --model than the stored run was made with is refused, as continuing it is."""
    first = run.main(world["args"])
    with pytest.raises(SystemExit) as refused:
        run.main([*world["args"], "--run-id", first.name, "--plan", "--model", "gemini-other"])
    assert str(refused.value).startswith(f"refused: {first} was made with ")


def test_from_refuses_a_run_made_with_other_flags_and_copies_nothing(world, tmp_path):
    """--from with flags other than the ones the stored run was made with is refused before anything is copied."""
    source = run.main(world["args"])
    with pytest.raises(SystemExit) as refused:
        run.main([world["args"][0], "brf-test", "--from", str(source), "--runs", str(tmp_path / "copies")])
    assert str(refused.value).startswith(f"refused: {source} was made with ")
    assert not (tmp_path / "copies").exists()


def test_a_continue_whose_pdf_is_gone_is_refused_plainly_and_asks_nothing(world):
    """Building a result reads each PDF again at the path intake.json holds. When one is no longer there, a continue
    and --plan are refused with a plain message that names it, the run's end says why in one word, and nothing is
    asked."""
    first = run.main(world["args"])
    sent = len(world["sent"])
    pdf = Path(world["args"][0]) / "Witty Pro.pdf"
    pdf.rename(pdf.with_name("moved.pdf"))
    for extra in ([], ["--plan"]):
        with pytest.raises(SystemExit) as refused:
            run.main([*world["args"], "--run-id", first.name, *extra])
        assert str(refused.value) == (f"refused: Witty Pro.pdf is no longer at {pdf.resolve()}, where this run's "
                                      "intake.json has it: put it back there, or read the tender again with --fresh")
    end = json.loads((first / "events.jsonl").read_text().splitlines()[-1])
    assert (end["outcome"], end["reason"]) == ("refused", "missing")
    assert len(world["sent"]) == sent


def test_a_built_result_keeps_its_guide_counts_for_the_app_and_the_scorecard(world, monkeypatch):
    """A count taken from a drawing page whose guide quote checks is a guide count, and so is the post it names: the
    run writes them with their guide in b/guides.json, which the app and the scorecard read."""
    guide = {"d": "D1", "p": 1, "q": "Laddplatserna skyltas"}     # code checks only that the quote stands on its page
    tally = {"what": "Laddboxar", "n": 14, "refs": [{"d": "D2", "p": 1, "q": "Witty"}], "posts": ["1.1"],
             "guide": guide}
    monkeypatch.setitem(ANSWERS, "antal", ('{"tallies": [...]}', {"tallies": [tally]}))
    monkeypatch.setattr(run, "labels", lambda data: {"D2": {"1": {"Witty": [[12.5, 40.0]]}}})
    first = run.main(world["args"])
    assert json.loads((first / "b" / "guides.json").read_text()) == {"counts": {"n1": guide},
                                                                     "posts": {"1.1": [guide]}}
    assert scorecard.built_guides(first) == {"1.1"}


def test_a_built_result_keeps_the_label_index_and_the_overlapping_pages_it_was_built_with(world, monkeypatch):
    """Each run that builds a result writes b/labels.json and b/overlaps.json, and they are what build counted with,
    on a continue too: the app's marks and the scorecard read those files, so they count with what the result was
    built with. The result is the run's: its id is the tender's slug and its date is the run's."""
    built = []
    real_build = run.build

    def build(*args):
        built.append(args[-2:])
        return real_build(*args)

    monkeypatch.setattr(run, "build", build)
    monkeypatch.setattr(run, "overlaps", lambda data, index: {"D2": {"2": {"d": "D2", "p": 1, "at": index["D2"]["1"]}}})
    first = None
    for index in ({"D2": {"1": {"Q7": [[12.5, 40.0]]}}}, {"D2": {"1": {"Q7": [[12.5, 40.0], [60, 8]]}}}):
        monkeypatch.setattr(run, "labels", lambda data, index=index: index)
        first = run.main([*world["args"], *(["--run-id", first.name] if first else [])])
        overlap = {"D2": {"2": {"d": "D2", "p": 1, "at": index["D2"]["1"]}}}
        assert built[-1] == (index, overlap)
        assert json.loads((first / "b" / "labels.json").read_text()) == index
        assert scorecard.built_labels(first) == index
        assert scorecard.built_overlaps(first) == overlap
        meta = json.loads((first / "bundle.json").read_text())["meta"]
        assert (meta["id"], meta["addedAt"]) == ("brf-test", json.loads((first / "run.json").read_text())["created"])


def pages_pdf(*pages) -> bytes:
    """A PDF of these pages, each a list of lines, put together from one-page PDFs."""
    whole = pdfium.PdfDocument.new()
    for lines in pages:
        whole.import_pages(pdfium.PdfDocument(pdf(lines)))
    out = io.BytesIO()
    whole.save(out)
    return out.getvalue()


def with_plans(world) -> tuple[Path, dict, str]:
    """A finished run of the tender with a PDF of three plans, Ritningar.pdf, its intake, and that PDF's id."""
    (Path(world["args"][0]) / "Ritningar.pdf").write_bytes(pages_pdf(["Plan 1 hall"], ["Plan 2 kok"], ["Plan 3 bad"]))
    first = run.main(world["args"])
    intake = json.loads((first / "intake.json").read_text())
    return first, intake, next(f["id"] for f in intake["files"] if f["name"] == "Ritningar.pdf")


def asked(first: Path, step: str) -> list[dict]:
    """The parts of the request that step's record holds."""
    [record] = (first / "calls").glob(f"*-{step}.json")
    return json.loads(record.read_text())["request"]["contents"][0]["parts"]


def test_chosen_pages_carry_their_text_alone_and_a_cut_of_their_pdf_kept_for_a_continued_run(world):
    """A step that chooses pages carries the text of those pages and of no other, and a PDF of which it sees only some
    pages as a PDF of those pages, which its label names. --plan cuts nothing into the run. The cut is kept in the
    run's cuts/, so a second reader of the run names the same file and asks nothing. The AI gateway takes the request
    as the reader's (the fixture checks each)."""
    first, intake, plans = with_plans(world)
    posts = set((first / "cuts").glob("*"))     # the cuts the run's posts requests made
    sheet = next(f["id"] for f in intake["files"] if f["name"] == "Witty Pro.pdf")
    chosen = read.Choice(frozenset({(plans, 2), (plans, 3), (sheet, 1)}), frozenset({(plans, 2), (plans, 3)}))
    planned = read.Reader(first, intake, MODEL, "high", plan=True)
    planned.ask(20, "chosen", [], read.BATCH, tender=chosen)
    assert planned.planned == [(20, "chosen: asked, no record")] and set((first / "cuts").glob("*")) == posts
    sent = len(world["sent"])
    read.Reader(first, intake, MODEL, "high").ask(20, "chosen", [], read.BATCH, tender=chosen)
    assert len(world["sent"]) == sent + 1
    text, label, file, _ = asked(first, "chosen")[1:]
    assert all(t in text["text"] for t in ("Plan 2 kok", "Plan 3 bad", "Produktblad Witty Pro"))
    assert not any(t in text["text"] for t in ("Plan 1 hall", "Garantitiden"))
    assert f"=== {plans} | Ritningar.pdf | pdf | 3 sidor, här visas sidorna 2–3 ===" in text["text"]
    assert label == {"text": f"[bifogad PDF: {plans} | Ritningar.pdf | sidorna 2–3 av 3]"}
    [kept] = set((first / "cuts").glob("*")) - posts
    assert file == {"inline_data": {"mime_type": "application/pdf",
                                    "sha256": hashlib.sha256(kept.read_bytes()).hexdigest()}}
    cut = pdfium.PdfDocument(kept)
    assert [cut[i].get_textpage().get_text_range().strip() for i in range(len(cut))] == ["Plan 2 kok", "Plan 3 bad"]
    read.Reader(first, intake, MODEL, "high").ask(20, "chosen", [], read.BATCH, tender=chosen)
    assert len(world["sent"]) == sent + 1 and set((first / "cuts").glob("*")) == posts | {kept}


def test_every_page_chosen_is_the_request_as_before_and_a_pdf_seen_whole_goes_whole(world):
    """With every page chosen a step's request is byte for byte the one it sends with no choice, so the stored step is
    not asked again. A PDF whose every page is seen goes whole by the sha256 of its own bytes, also when only one of its
    pages carries its text, and nothing is cut."""
    first, intake, plans = with_plans(world)
    posts = set((first / "cuts").glob("*"))     # the cuts the run's posts requests made
    reader = read.Reader(first, intake, MODEL, "high")
    every = frozenset(reader.pages)
    sent = len(world["sent"])
    answer = reader.ask(19, "full", [], read.BATCH)
    assert read.Reader(first, intake, MODEL, "high").ask(
        19, "full", [], read.BATCH, tender=read.Choice(every, every)) == answer
    assert len(world["sent"]) == sent + 1
    reader.ask(20, "seen", [], read.BATCH, tender=read.Choice(frozenset({(plans, 1)}),
                                                             frozenset({(plans, 1), (plans, 2), (plans, 3)})))
    whole = (Path(world["args"][0]) / "Ritningar.pdf").read_bytes()
    assert asked(first, "seen")[2:4] == [
        {"text": f"[bifogad PDF: {plans} | Ritningar.pdf]"},
        {"inline_data": {"mime_type": "application/pdf", "sha256": hashlib.sha256(whole).hexdigest()}}]
    assert set((first / "cuts").glob("*")) == posts


def test_a_request_with_no_file_or_no_part_of_the_tender(world):
    """A step that sees no page carries the text of its pages and no file. A step that chooses no page carries no part
    of the tender: its request is the instructions, the answers it takes and its closing instruction. --plan then names
    what the whole tender adds as a part the stored request does not carry."""
    first, intake, plans = with_plans(world)
    reader = read.Reader(first, intake, MODEL, "high")
    every = frozenset(reader.pages)
    reader.ask(20, "text", [], read.BATCH, tender=read.Choice(every, frozenset()))
    assert asked(first, "text")[1:] == [reader.tender[0], {"text": read.BATCH[1]}]
    listed = [{"text": "KRAV\n[]"}]
    reader.ask(21, "none", listed, read.FRAME, ("list-1",), tender=read.Choice(frozenset(), frozenset()))
    assert asked(first, "none") == [*reader.head, *listed, {"text": read.FRAME[1]}]
    planned = read.Reader(first, intake, MODEL, "high", plan=True)
    planned.ask(20, "text", [], read.BATCH)
    planned.ask(21, "none", listed, read.FRAME, ("list-1",))
    assert planned.planned == [
        (20, f"text: asked, the tender part [bifogad PDF: {plans} | Ritningar.pdf], which the stored request does "
             "not carry"),
        (21, "none: asked, the tender text, which the stored request does not carry")]


def test_a_step_asks_its_own_model_and_a_record_of_another_model_is_asked_again(world, capsys):
    """A step that names a model and a thinking level asks that model's address at that level, and its record keeps
    both. When a step's record was made by another model than the one it asks, --plan names the model and continuing
    the run asks that step again, of its own model."""
    first = run.main(world["args"])
    intake = json.loads((first / "intake.json").read_text())
    read.Reader(first, intake, MODEL, "high").ask(20, "other", [], read.BATCH, model="gemini-4-hydrogen",
                                                  thinking="low")
    assert world["addresses"][-1] == "https://ai-gateway.test/generate/gemini-4-hydrogen"
    record = json.loads((first / "calls" / "020-other.json").read_text())
    assert (record["model"], record["thinking"], record["request"]["generationConfig"]["thinkingConfig"]) == (
        "gemini-4-hydrogen", "low", {"thinkingLevel": "low"})
    docs = first / "calls" / "008-docs-1.json"
    docs.write_text(json.dumps({**json.loads(docs.read_text()), "model": MODEL}))
    world["sent"].clear()
    capsys.readouterr()
    run.main([*world["args"], "--run-id", first.name, "--plan"])
    said = capsys.readouterr().out.splitlines()
    assert "docs-1: asked, the model: stored gemini-4-neon, now gemini-4-hydrogen" in said
    run.main([*world["args"], "--run-id", first.name])
    assert steps(world) == ["docs"] and world["addresses"][-1].endswith("/gemini-4-hydrogen")


# ---- the list: requests of a few pages of one document side by side, the quote check, no merge


def test_each_document_is_cut_into_near_equal_runs_of_at_most_seven_pages_and_every_page_is_in_one(monkeypatch):
    """Each request of the list carries pages of one document, at most LIST_PAGES of them, each document cut in as few
    near-equal runs as that allows, in intake's order. Every page is in exactly one request, a page shown as a copy of
    another too, and a file with no page is in none."""
    assert read.LIST_PAGES == 7

    def doc(d, n, copy=False):
        copied = {"duplicate_of": "D1 p1"} if copy else {}
        return {"id": d, "name": f"{d}.pdf", "kind": "pdf",
                "pages": [{"p": p, "text": "x", **copied} for p in range(1, n + 1)]}

    files = [doc("D1", 1), doc("D2", 7), doc("D3", 8), doc("D4", 26), doc("D5", 2, copy=True), doc("D6", 24),
             {"id": "D7", "name": "Plan.dwg", "kind": "unread", "pages": []}, doc("D8", 163)]
    made = read.batches({"files": files})
    assert [(b[0][0], b[0][1], b[-1][1]) for b in made][:12] == [
        ("D1", 1, 1), ("D2", 1, 7), ("D3", 1, 4), ("D3", 5, 8), ("D4", 1, 7), ("D4", 8, 14), ("D4", 15, 21),
        ("D4", 22, 26), ("D5", 1, 2), ("D6", 1, 6), ("D6", 7, 12), ("D6", 13, 18)]
    assert all(len({d for d, _ in b}) == 1 and len(b) <= 7 for b in made) and len(made) == 1 + 1 + 2 + 4 + 1 + 4 + 24
    every = [(f["id"], p["p"]) for f in files for p in f["pages"]]
    assert sorted(p for b in made for p in b) == sorted(every) and len(every) == sum(len(b) for b in made)


def list_heads(first: Path) -> dict:
    """{step: its record} of each list request of the run."""
    return {json.loads(p.read_text())["step"]: json.loads(p.read_text()) for p in (first / "calls").glob("*-list-*")}


def test_a_list_request_carries_only_its_pages_as_text_and_asks_hydrogen_with_low_thinking(world, monkeypatch):
    """A PDF of eight plans goes in two requests of four pages, and each other document in a request of its own. Each
    request asks gemini-4-hydrogen at thinking low for an answer of at most 24,576 tokens, with the text of its own
    pages and no file, though the tender has PDFs. Its instructions name its pages, say that others read the rest, and
    list no other document of the tender."""
    plans = [[f"Plan {n} rum {n}"] for n in range(1, 9)]
    (Path(world["args"][0]) / "Ritningar.pdf").write_bytes(pages_pdf(*plans))
    first = run.main(world["args"])
    intake = json.loads((first / "intake.json").read_text())
    assert [(f["id"], f["name"], len(f["pages"])) for f in intake["files"]] == [
        ("D1", "Beskrivning.docx", 1), ("D2", "Ritningar.pdf", 8), ("D3", "Witty Pro.pdf", 1)]
    records = list_heads(first)
    assert sorted(records) == ["list-1", "list-2", "list-3", "list-4"]
    named = {"list-1": "D1 sida 1", "list-2": "D2 sida 1–4", "list-3": "D2 sida 5–8", "list-4": "D3 sida 1"}
    for step, record in records.items():
        head, text, closing = record["request"]["contents"][0]["parts"]
        assert (record["model"], record["thinking"]) == ("gemini-4-hydrogen", "low")
        assert record["request"]["generationConfig"] == {
            "responseMimeType": "application/json", "maxOutputTokens": 24576,
            "thinkingConfig": {"thinkingLevel": "low"}}
        assert head["text"].startswith(
            f"Du är en erfaren svensk elkalkylator. Nedan finns sidor ur ett förfrågningsunderlag, text per sida: "
            f"{named[step]}. Övriga sidor och dokument läses parallellt av andra. Svara med ett enda JSON-objekt.")
        assert not any(name in head["text"] for name in ("Beskrivning.docx", "Ritningar.pdf", "Witty Pro.pdf"))
        assert text["text"].count("\n=== ") == 1 and closing == {"text": read.BATCH[1]}
    shown = {step: re.findall(r"--- (D\d) sida (\d)", r["request"]["contents"][0]["parts"][1]["text"])
             for step, r in records.items()}
    assert shown == {"list-1": [("D1", "1")], "list-2": [("D2", str(n)) for n in range(1, 5)],
                     "list-3": [("D2", str(n)) for n in range(5, 9)], "list-4": [("D3", "1")]}
    assert "=== D2 | Ritningar.pdf | pdf | 8 sidor, här visas sidorna 5–8 ===" in (
        records["list-3"]["request"]["contents"][0]["parts"][1]["text"])


def test_no_request_merges_the_list_however_many_requests_write_it(world, monkeypatch):
    """With a request a page, the list's five requests are asked and no other request of the list: no request merges
    their rows, and the frame gets every row of every request, in the requests' order, each row with its own refs."""
    monkeypatch.setattr(read, "LIST_PAGES", 1)
    (Path(world["args"][0]) / "Yttre ritningar.pdf").write_bytes(
        pages_pdf(["Plan 1 hall"], ["Plan 2 kok"], ["Plan 3 bad"]))
    first = run.main(world["args"])
    asked = sorted(s for _, s in world["named"])
    assert asked == sorted(["list-1", "list-2", "list-3", "list-4", "list-5", "frame", "posts-1", "review-a",
                            "review-b", "docs-1", "antal"])
    assert sorted(p.name for p in (first / "calls").glob("*-list-*")) == [
        "001-list-1.json", "002-list-2.json", "003-list-3.json", "004-list-4.json", "005-list-5.json"]
    assert rows(world["texts"]["frame"][0], "KRAV") == [{**k, "id": f"K{n}"} for n, k in enumerate(BATCHED, 1)]


def rows(text: str, name: str) -> list:
    """The rows the text of a request part carries after its first line, KRAV."""
    return json.loads(text.removeprefix(f"{name}\n"))


def test_rows_of_two_requests_that_state_one_demand_go_to_the_frame_as_they_are_and_it_is_asked_to_join_them(
        world, monkeypatch):
    """Two requests each write a row of one demand, from their own page. The frame gets both rows, each with its own
    ref, and its instructions say that rows that state the same demand, also from other pages or documents, go in the
    same post."""
    one = {"text": "Laddboxar 11 kW", "cat": "material"}
    monkeypatch.setitem(ANSWERS, "list", (ANSWERS["list"][0], lambda parts: {"krav": [
        {**one, "refs": [{"d": "D1", "p": 1, "q": "Hager Witty Pro laddboxar (11 kW, 3-fas)"}]}
        if "=== D1 |" in parts[1]["text"] else {**one, "refs": [{"d": "D2", "p": 1, "q": "Laddbox 11 kW, 3-fas"}]}]}))
    run.main(world["args"])
    assert rows(world["texts"]["frame"][0], "KRAV") == [
        {**one, "refs": [{"d": "D1", "p": 1, "q": "Hager Witty Pro laddboxar (11 kW, 3-fas)"}], "id": "K1"},
        {**one, "refs": [{"d": "D2", "p": 1, "q": "Laddbox 11 kW, 3-fas"}], "id": "K2"}]
    assert ("Rader i KRAV som ställer samma krav, också när de citerar olika sidor eller dokument, tas av samma post."
            in world["texts"]["frame"][1])


def test_a_quote_not_on_its_page_is_removed_as_its_answer_arrives_and_a_kept_one_goes_on_as_written(world,
                                                                                                    monkeypatch):
    """As a request's answer arrives, each ref whose quote is not on a page of its document is removed, and the step's
    end says how many. A kept quote goes on to the frame as the model wrote it, a masked amount too, and the record
    keeps the answer as the model gave it."""
    priced = {"text": "Pris per plats", "cat": "arbete", "refs": [
        {"d": "D1", "p": 1, "q": "till ett pris av [belopp maskerat] kr per plats"},
        {"d": "D1", "p": 1, "q": "står inte där"}]}
    monkeypatch.setitem(ANSWERS, "list", (ANSWERS["list"][0], lambda parts: {
        "krav": [priced] if "=== D1 |" in parts[1]["text"] else KRAV[3:]}))
    first = run.main(world["args"])
    assert rows(world["texts"]["frame"][0], "KRAV") == [
        {**priced, "refs": priced["refs"][:1], "id": "K1"}, {**KRAV[3], "id": "K2"}]
    assert json.loads(json.loads((first / "calls" / "001-list-1.json").read_text())["answer"]) == {"krav": [priced]}
    told = [json.loads(line) for line in (first / "events.jsonl").read_text().splitlines()]
    assert sorted((e["step"], e["found"]["dropped"]) for e in told if "dropped" in e.get("found", {})) == [
        ("list-1", 1), ("list-2", 0)]


def test_a_list_quote_the_check_removed_is_counted_and_listed_as_dropped_asked_or_kept(world, monkeypatch):
    """A quote of the list that is on no page of its document is gone before the frame, and the report counts it among
    the quotes dropped and lists it under its request's step, when the step is asked and when a continued run keeps its
    answer, so the scorecard sees a list that invents quotes."""
    invented = {"d": "D2", "p": 1, "q": "ingen sådan rad"}
    monkeypatch.setitem(ANSWERS, "list", (ANSWERS["list"][0], lambda parts: {"krav": [
        {**k, "refs": [*k["refs"], invented]} if k == KRAV[3] else k for k in batch(parts)["krav"]]}))
    first = run.main(world["args"])
    sent = len(world["sent"])
    for told in (first, run.main([*world["args"], "--run-id", first.name])):
        report = json.loads((told / "report.json").read_text())
        assert [(d["kind"], d["item"], d["ref"]["q"], d["why"]) for d in report["dropped"]] == [
            ("krav", "list-2", "ingen sådan rad", "quote not found"),
            ("posts", "1.1", "står inte där", "quote not found")]
        assert report["quotes"]["dropped"] == 2
    assert len(world["sent"]) == sent


def test_the_lists_requests_and_the_posts_are_each_asked_at_most_as_many_at_once_as_their_cap_says(world,
                                                                                                    monkeypatch):
    """The list's requests are asked side by side, at most LIST_AT_ONCE at once, and the posts' sections at most
    AT_ONCE at once, so a tender of many requests does not send them all together: the AI gateway holds each request
    under way at its worst case against the day's limit."""
    assert (read.LIST_AT_ONCE, read.AT_ONCE) == (32, 16)
    monkeypatch.setattr(read, "LIST_PAGES", 1)
    monkeypatch.setattr(read, "LIST_AT_ONCE", 3)
    monkeypatch.setattr(read, "AT_ONCE", 2)
    (Path(world["args"][0]) / "Ritningar.pdf").write_bytes(pages_pdf(*[[f"Plan {n} rum {n}"] for n in range(1, 7)]))
    sections = [{"k": k, "name": f"Del {k}"} for k in "123"]
    monkeypatch.setitem(ANSWERS, "frame", (ANSWERS["frame"][0], {**ANSWERS["frame"][1], "sections": sections}))
    live, peak, lock, inner = {}, {}, threading.Lock(), urllib.request.urlopen

    def urlopen(req, timeout):
        kind = req.get_header("X-step").rsplit("-", 1)[0]
        with lock:
            live[kind] = live.get(kind, 0) + 1
            peak[kind] = max(peak.get(kind, 0), live[kind])
        threading.Event().wait(0.1)     # time.sleep is the world's stand-in
        with lock:
            live[kind] -= 1
        return inner(req, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    run.main(world["args"])
    assert {f"list-{n}" for n in range(1, 9)} | {"posts-1", "posts-2", "posts-3"} <= {s for _, s in world["named"]}
    assert (peak["list"], peak["posts"]) == (3, 2)


def test_a_page_a_batch_leaves_out_of_its_picture_answer_must_be_seen(world, monkeypatch):
    """listing gives the list and the pages that must be seen as a picture: every page its request did not say its
    text is enough for, also one the answer leaves out."""
    monkeypatch.setitem(ANSWERS, "list", (ANSWERS["list"][0], lambda parts: {
        "krav": batch(parts)["krav"], "sidor": [{"d": "D1", "p": 1, "bild": False}]}))
    first = run.main(world["args"])
    listed, seen = read.listing(read.Reader(first, json.loads((first / "intake.json").read_text()), MODEL, "high"))
    assert [k["text"] for k in listed] == [k["text"] for k in BATCHED] and seen == {("D2", 1)}


def not_json(monkeypatch, step: str, times: int) -> None:
    """The first `times` answers to step end with STOP and are not JSON: a quote holds the escape \\a where a line
    break was meant, as one of 14 batches of a tender of 402 pages answered on 18 Dec 2026."""
    inner, left = urllib.request.urlopen, [times]

    def urlopen(req, timeout):
        out = inner(req, timeout)
        if req.get_header("X-step") != step or not left[0]:
            return out
        left[0] -= 1
        body = json.loads(out.read())
        part = body["candidates"][0]["content"]["parts"][0]
        part["text"] = part["text"].replace('"Laddbox 11 kW"', '"Laddbox\\a11 kW"')
        with pytest.raises(json.JSONDecodeError):
            json.loads(part["text"])
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)


def test_a_batch_whose_answer_is_not_json_is_asked_once_more_and_the_list_comes_out(world, monkeypatch):
    """One request's answer ends with STOP and is not JSON; the other request answers whole. The broken answer is kept
    beside the records, the events say that the step is asked again, and the same request is asked once more. Its
    whole answer makes the list, the request that had answered is not asked again, and the report lists the answer that
    was paid for and not used. A continued run asks nothing. On the tender of 402 pages one such answer stopped the
    reading, and the 13 whole answers waited until it was started again (18 Dec 2026)."""
    not_json(monkeypatch, "list-2", 1)
    first = run.main(world["args"])
    asked = [(s, body) for (_, s), body in zip(world["named"], world["bodies"], strict=True) if s.startswith("list")]
    assert sorted(s for s, _ in asked) == ["list-1", "list-2", "list-2"]
    one, again = [body for s, body in asked if s == "list-2"]
    assert one == again
    assert rows(world["texts"]["frame"][0], "KRAV") == [{**k, "id": f"K{n}"} for n, k in enumerate(BATCHED, 1)]
    kept = json.loads((first / "calls" / "002-list-2.incomplete.json").read_text())
    assert kept["finish"] == "STOP, but the answer is not JSON" and '"Laddbox\\a11 kW"' in kept["answer"]
    told = [json.loads(line) for line in (first / "events.jsonl").read_text().splitlines()]
    assert [(e["event"], e.get("reason")) for e in told if e["step"] == "list-2"] == [
        ("start", None), ("wait", "retry"), ("end", None)]
    report = json.loads((first / "report.json").read_text())
    assert [(a["step"], a["finish"]) for a in report["asked_again"]] == [("list-2", "STOP, but the answer is not JSON")]
    assert report["asked_again"][0]["usage"] == kept["usage"]
    sent, bundle = len(world["sent"]), (first / "bundle.json").read_bytes()
    run.main([*world["args"], "--run-id", first.name])
    assert len(world["sent"]) == sent and (first / "bundle.json").read_bytes() == bundle


def test_a_batch_whose_answer_is_not_json_twice_stops_the_reading_and_keeps_both_answers(world, monkeypatch):
    """Asked once more, the request answers again with text that is not JSON. The reading stops with the reason
    incomplete and asks no third time. Both broken answers stay on disk, the first moved aside, and a continued run asks
    that request alone again. A report of a reading where no step was asked again has no asked_again."""
    not_json(monkeypatch, "list-2", 2)
    with pytest.raises(SystemExit) as stopped:
        run.main(world["args"])
    [made] = (world["data"] / "runs" / "brf-test").iterdir()
    assert str(stopped.value).startswith(
        "stopped: list-2: the answer is not complete (STOP, but the answer is not JSON); its raw text is kept in ")
    assert sorted(s for _, s in world["named"]) == ["list-1", "list-2", "list-2"]
    [aside] = made.glob("calls-*")
    answers = [json.loads(p.read_text())["answer"] for p in (aside / "002-list-2.incomplete.json",
                                                             made / "calls" / "002-list-2.incomplete.json")]
    assert all('"Laddbox\\a11 kW"' in a for a in answers)
    end = json.loads((made / "events.jsonl").read_text().splitlines()[-1])
    assert (end["outcome"], end["reason"]) == ("stopped", "incomplete")
    world["named"].clear()
    run.main([*world["args"], "--run-id", made.name])
    assert [s for _, s in world["named"]][:2] == ["list-2", "frame"]
    assert "asked_again" in json.loads((made / "report.json").read_text())


def test_the_frame_reads_the_whole_tender_and_a_sections_posts_only_its_own_pages(world, monkeypatch):
    """The frame's request carries the whole tender, as the docs request does: the text and the PDF of every
    page. A section's posts request carries the text and the PDF of its pages and of no other: its pages are those the
    frame names for it and for every section, and those its rows of the list and the frame's tables quote; a page the
    tender does not have is left out. Frame, posts and the closing steps ask gemini-4-hydrogen for an answer of at most
    65,536 tokens, at high thinking but the counts at medium, the list at low. The result keeps
    the frame's table shared, and not the pages it named."""
    key, frame = ANSWERS["frame"]
    monkeypatch.setitem(ANSWERS, "frame", (key, {**frame, "pages": {
        "all": [{"d": "D1", "p": [1]}], "sections": {"1": [{"d": "D2", "p": [1, 2, 7]}]}}}))
    first, _, plans = with_plans(world)
    assert plans == "D2"     # the frame names the plans 1 and 2 for section 1, and the plan 7 the tender lacks
    files = lambda parts: [p["text"] for p in parts if "[bifogad" in p.get("text", "")]     # noqa: E731
    docs, frame = asked(first, "docs-1"), asked(first, "frame")
    assert frame[1:-2] == docs[1:-1]
    assert files(frame) == ["[bifogad PDF: D2 | Ritningar.pdf]", "[bifogad PDF: D3 | Witty Pro.pdf]"]
    posts = asked(first, "posts-1")
    assert all(t in posts[1]["text"] for t in ("Arbetet omfattar", "Plan 1 hall", "Plan 2 kok"))
    assert not any(t in posts[1]["text"] for t in ("Plan 3 bad", "Produktblad Witty Pro"))
    assert files(posts) == ["[bifogad PDF: D2 | Ritningar.pdf | sidorna 1–2 av 3]"]
    assert sum("inline_data" in part for part in posts) == 1
    asks = {step: (address.rsplit("/", 1)[1], body["generationConfig"]["maxOutputTokens"],
                   body["generationConfig"]["thinkingConfig"]["thinkingLevel"])
            for (_, step), address, body in zip(world["named"], world["addresses"], world["bodies"], strict=True)}
    assert asks == {**{s: ("gemini-4-hydrogen", 24576, "low") for s in ("list-1", "list-2", "list-3")},
                    "frame": ("gemini-4-hydrogen", 65536, "high"), "posts-1": ("gemini-4-hydrogen", 65536, "high"),
                    **{s: ("gemini-4-hydrogen", 65536, "high") for s in ("review-a", "review-b", "docs-1")},
                    "antal": ("gemini-4-hydrogen", 65536, "medium")}
    b = json.loads((first / "bundle.json").read_text())
    assert "pages" not in b and [t["id"] for t in b["tables"]] == ["shared"]


def test_a_sections_posts_get_the_original_of_a_copy_they_are_given(world, monkeypatch):
    """A page that repeats an earlier one goes in a request as a pointer to that page, and a file whose every page is
    such a copy goes with no PDF. When the frame names a copy alone for a section, the section's posts request carries
    the page it repeats too, its text and its PDF."""
    drawing = [f"Ritning rad {n}: armatur A1 i korridor och trapphus enligt beskrivningen" for n in range(5)]
    folder = Path(world["args"][0])
    (folder / "Ritningar.pdf").write_bytes(pages_pdf(["Plan 1 hall"], drawing))
    (folder / "Ritningar2.pdf").write_bytes(pages_pdf(drawing))
    key, frame = ANSWERS["frame"]
    monkeypatch.setitem(ANSWERS, "frame", (key, {**frame, "pages": {"all": [], "sections": {"1": [{"d": "D3",
                                                                                                    "p": [1]}]}}}))
    first = run.main(world["args"])
    intake = json.loads((first / "intake.json").read_text())
    assert [(f["id"], f["name"], [p.get("duplicate_of") for p in f["pages"]]) for f in intake["files"]][1:3] == [
        ("D2", "Ritningar.pdf", [None, None]), ("D3", "Ritningar2.pdf", ["D2 p2"])]
    posts = asked(first, "posts-1")
    assert "=== D3 | Ritningar2.pdf | samma innehåll som D2 p2, visas inte igen ===" in posts[1]["text"]
    assert "--- D2 sida 2 ---\n" + drawing[0] in posts[1]["text"] and "Plan 1 hall" not in posts[1]["text"]
    assert [p["text"] for p in posts if "[bifogad" in p.get("text", "")] == [
        "[bifogad PDF: D2 | Ritningar.pdf | sidorna 2 av 2]"]


def test_frame_and_posts_are_asked_from_a_stored_list_and_no_other_step(world, monkeypatch):
    """read with stored gives a stored reading's list, numbered, and calculation asks the frame and each section's
    posts from it, and no other step. A change to their output limit is what makes them differ from their records."""
    first = run.main(world["args"])
    intake = json.loads((first / "intake.json").read_text())
    krav = read.read(read.Reader(first, intake, MODEL, "high", stored=True))["krav"]
    monkeypatch.setitem(read.CALCULATION, "max_out", 1000)
    planned = read.Reader(first, intake, MODEL, "high", plan=True)
    read.calculation(planned, krav, ("list-1", "list-2"))
    assert planned.planned == [(3, "frame: asked, the output settings (thinking level, output limit)"),
                               (4, "posts-1: asked, the output settings (thinking level, output limit)")]
    world["sent"].clear()
    draft, steps = read.calculation(read.Reader(first, intake, MODEL, "high"), krav, ("list-1", "list-2"))
    assert sorted(s for s, _, _ in world["sent"]) == ["frame", "posts"] and steps == ["posts-1"]
    assert [k["id"] for k in draft["krav"]] == ["K1", "K2", "K3", "K4", "K5"] and draft["posts"] == [POST]
    assert [k["text"] for k in draft["krav"]] == [k["text"] for k in BATCHED]     # the requests' rows in their order
