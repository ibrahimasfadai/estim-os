"""A run end to end on an invented tender: a DOCX and a PDF product sheet. The run asks for the list of what the
tender asks first and builds the calculation from it. Vertex AI and gcloud are faked at their edges, so the tests
spend nothing: urlopen answers with canned JSON, and gcloud is a script on PATH that prints a new
token each time it is called. ESTIM_DATA points at a scratch folder without a manifest, so the runs also show the
defaults: runs/ and .env come from there."""
import email.message
import hashlib
import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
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
ANSWERS = {"krav": ('{"krav": [...]}', {"krav": KRAV}),
           "villkor": ('{"villkor": [...]}', {"villkor": [TERM]}),
           "frame": ("nycklarna: meta", {"meta": {"name": "Test"}, "docs": [], "sections": [{"k": "1", "name":
                     "Laddboxar"}], "tables": [], "fill": [],
                     "outline": [{"nr": "1.1", "sec": "1", "name": "Laddbox Witty Pro", "krav": ["K1"]}],
                     "aside": [{"id": "K3", "why": "Beställaren skyltar."}]}),
           "posts": ('{"posts": [...]}', {"posts": [POST]}),
           "review-a": ("nyckeln: flags", {"flags": []}),
           "review-b": ("nycklarna: checklist", {"checklist": [], "products": []}),
           "form": ('{"form": [...]}', {"form": []}),
           "antal": ('{"tallies": [...]}', {"tallies": []})}
URL = ("https://aiplatform.eu.rep.googleapis.com/v1/projects/project-from-env-file/locations/eu/publishers/google/"
       "models/gemini-4-neon:generateContent")
# sha256 of each request's bytes on the wire for this tender and CONTRACT_TS. Changing the door must not change one
# byte of the body; changing what a request asks changes its hash here.
WIRE = {"krav": "4b659b48def913cbe57a89aee318ca9032d6f33b390240895d1892d82dcba841",
        "villkor": "29acb023927d5f21d844229521d3f91e620abc9531cc1a2cf419ac3a0903ac37",
        "frame": "ff3a4141c468d9c8254c3d2a2acc50eb4eaaaccb3ed7b0e314d3c31cf7bf2f51",
        "posts": "11410fffe84d641a26f8b2b4923985321ea40fb30d0b5b37c08d6ab4cbe47dfc",
        "review-a": "5ab3811893685b3d48ebf40e2d06d63a9d20a97e3afe053268a42683bf6163d4",
        "review-b": "ee453da43b040b031a13cd6844b54bb591c0ff084b23bcc5cf5dff430838d69a",
        "form": "58a1b0d166f50012b2fe55479663231e3f539f6d91d4baf6467cd641b1b699f7",
        "antal": "c223bcea4bd2a59b9031c1670c036a265a8a8d95a3ebea77aa16168889900b59"}
CONTRACT_TS = "export interface ProjectBundle { meta: { id: string } }\n"
BUSY = ('{"error": {"code": 429, "message": "Resource exhausted. Please try again later.", '
        '"status": "RESOURCE_EXHAUSTED"}}')
BUSY_42S = ('{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": [{"@type": '
            '"type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "42s"}]}}')
GCLOUD = '#!/bin/sh\nn=0; [ -f "$0.n" ] && read n < "$0.n"; n=$((n+1)); echo $n > "$0.n"; echo "ya29.fake-$n"\n'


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


def http_error(code: int, body: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(URL, code, "error", email.message.Message(), io.BytesIO(body.encode()))


@pytest.fixture
def world(tmp_path, monkeypatch):
    """The invented tender, $ESTIM_DATA with .env, a fake gcloud alone on PATH, and a fake Vertex AI. `sent` lists
    each request as (step, token, sha256 of the wire bytes); `texts` keeps the parts of each step's request after
    the tender. `fail` takes a request's number (1, 2 ...) and gives the HTTPError it gets instead of an answer,
    or None. A wait is recorded in `slept` instead of slept."""
    data, bin_, tender = tmp_path / "data", tmp_path / "bin", tmp_path / "tender"
    for d in (data, bin_, tender):
        d.mkdir()
    (data / ".env").write_text("GOOGLE_CLOUD_PROJECT=project-from-env-file\nGOOGLE_CLOUD_LOCATION=eu\n")
    monkeypatch.setenv("ESTIM_DATA", str(data))
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    (bin_ / "gcloud").write_text(GCLOUD)
    (bin_ / "gcloud").chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_))
    doc = Document()
    doc.add_paragraph("Arbetet omfattar komplett installation av 14 st Hager Witty Pro laddboxar (11 kW, 3-fas) "
                      "till ett pris av 12 500 kr per plats. Entreprenören ska även installera lastbalansering. "
                      "Laddplatserna skyltas.")
    doc.add_paragraph("Garantitiden är fem år.")
    doc.save(tender / "Beskrivning.docx")
    (tender / "Witty Pro.pdf").write_bytes(pdf(["Produktblad Witty Pro", "Laddbox 11 kW, 3-fas"]))
    w: dict[str, Any] = {"data": data, "gcloud": bin_ / "gcloud", "args": [str(tender), "brf-test", "--mask-amounts"],
                         "sent": [], "texts": {}, "slept": [], "fail": lambda n: None}

    def urlopen(req, timeout):
        assert req.full_url == URL
        parts = json.loads(req.data)["contents"][0]["parts"]
        step, answer = next((s, a) for s, (k, a) in ANSWERS.items() if k in parts[-1]["text"])
        w["texts"][step] = [p.get("text") for p in parts[-2:]]
        token = (req.get_header("Authorization") or "").removeprefix("Bearer ")
        w["sent"].append((step, token, hashlib.sha256(req.data).hexdigest()))
        if error := w["fail"](len(w["sent"])):
            raise error
        return io.BytesIO(json.dumps({
            "candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100, "totalTokenCount": 1100},
            "modelVersion": "gemini-4-neon"}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(read.time, "sleep", w["slept"].append)
    return w


def leaks(data: Path) -> list:
    return [p for p in data.rglob("*") if p.is_file() and b"ya29.fake" in p.read_bytes()]


def test_the_list_comes_first_and_a_rerun_makes_no_request(world, capsys):
    """The list is asked first, then the contract terms it lacks, and the frame is asked with both, numbered. An entry
    no post takes is open, one a post takes is not, one the frame set aside keeps its reason, and a term is not open.
    Rerunning a finished run makes no model request and writes a byte-identical bundle.json."""
    first = run.main(world["args"])
    assert first.parent == world["data"] / "runs" / "brf-test"
    assert "guard: nothing to check" in capsys.readouterr().out
    assert [step for step, _, _ in world["sent"][:3]] == ["krav", "villkor", "frame"]
    assert len(world["sent"]) == 8          # the list, the terms, the frame, a section, the review in two, form, counts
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
    assert {json.loads(p.read_text())["version"] for p in (first / "calls").glob("*.json")} == {"gemini-4-neon"}
    assert b["anbud"]["sections"] == [] and report["form"] == {"fields": 0, "filled": 0, "dropped": 0}
    second = run.main([*world["args"], "--run-id", first.name])
    assert second == first and len(world["sent"]) == 8
    assert (second / "bundle.json").read_bytes() == bundle


def test_the_contract_terms_are_asked_after_the_list_and_join_it(world):
    """After the list, a request of its own, given the numbered list, asks for every contract term that is not yet a row
    of it, also one the tender addresses to the main contractor, quoted by the whole sentence that states it. A term the
    tender itself leaves open says so and quotes the sentence that leaves it open, and so does a term that needs an
    amount, percentage or date the tender gives nowhere, but no general duty is said to lack one. Its rows join the list
    after the others as kind villkor, and no post has to take them. Asked inside the list request, the terms of a
    tender whose AF speaks to the main contractor reached the list on one reading and not on the next. Asked to say
    "not given" of any term, the request said it of general duties too, most of its such rows empty and some false."""
    first = run.main(world["args"])
    listed, asked = world["texts"]["villkor"]
    assert [k["id"] for k in json.loads(listed.removeprefix("KRAV\n"))] == ["K1", "K2", "K3", "K4"]
    assert "varje avtalsvillkor i underlaget som inte redan står som en egen rad i KRAV" in asked
    assert "också när underlaget riktar det till entreprenören i allmänhet, totalentreprenören" in asked
    assert "hela den mening där just det villkoret står" in asked
    assert ("Ta också med ett villkor som underlaget självt lämnar öppet, med en mening som säger att det bestäms "
            "senare, enligt överenskommelse eller senare besked, som lämnar en uppgift tom eller som hänvisar till en "
            "handling som inte finns i underlaget: säg i text vad som är öppet och citera den meningen.") in asked
    assert ("Säg också i text när ett villkor behöver ett belopp, en procentsats eller ett datum för att kunna "
            "prissättas eller uppfyllas och underlaget inte anger det någonstans.") in asked
    assert "Skriv inte att något saknas om ett allmänt åtagande som aldrig anger sådant." in asked
    b = json.loads((first / "bundle.json").read_text())
    assert [(k["id"], k["cat"], k["status"], [r["q"] for r in k["refs"]]) for k in b["krav"][4:]] == [
        ("K5", "villkor", "info", ["Garantitiden är fem år."])]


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
    """With a tender form in the tender, a request of its own, given the tender alone, lists the form's fields with a
    quote of each label. A field keeps the checked quote as its source, and one whose label quote is not on the page is
    dropped. An answer fills a field only when its quote checked and the field is not a price or a percentage; every
    other field is the estimator's to fill. A second run makes no model request and writes the same bundle."""
    tender = Path(world["args"][0])
    (tender / "anbudsformular.pdf").write_bytes(pdf(["Anbudsformular", "Anbud", "Anbudssumma kr", "A-priser",
                                                     "Timpris elektriker kr/tim", "Paslag material %", "Villkor",
                                                     "Garantitid",
                                                     "Anbudet galler till", "Underskrift", "Namnteckning"]))
    monkeypatch.setitem(ANSWERS, "form", (ANSWERS["form"][0], {"form": FORM}))
    first = run.main(world["args"])
    sent = len(world["sent"])
    assert sorted(step for step, _, _ in world["sent"][-4:]) == ["antal", "form", "review-a", "review-b"]
    assert (first / "calls" / "07-form.json").is_file()
    before, asked = world["texts"]["form"]
    assert before is None and "fälten i anbudsformuläret" in asked     # the tender's last PDF, no list or calculation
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


def test_a_count_is_stated_only_when_its_own_line_prints_it(world, monkeypatch):
    """The counts the calculation rests on are asked beside the review, given the calculation, and become the first
    quantity table, each row marked. A count is stated (B) only when the line the reading names as printing it checked
    and prints its number; a count whose number only another quote prints, whose line prints no number, or whose line
    is not on the page is the reading's own (A), and one with no number is unknown (SM). On a tender with an AF a count
    of 9 risers quoted the riser labels 1 to 9 and read as stated. A null line is no ref and no dropped quote."""
    monkeypatch.setitem(ANSWERS, "antal", (ANSWERS["antal"][0], {"tallies": TALLIES}))
    frame = {**ANSWERS["frame"][1], "tables": [{"id": "rum", "title": "Rum", "cols": [], "rows": []}]}
    monkeypatch.setitem(ANSWERS, "frame", (ANSWERS["frame"][0], frame))
    first = run.main(world["args"])
    calc, asked = world["texts"]["antal"]
    assert calc.startswith("KALKYL\n") and "raden där underlaget trycker just detta antal med siffror" in asked
    b = json.loads((first / "bundle.json").read_text())
    table = b["tables"][0]
    assert [t["id"] for t in b["tables"]] == ["counts", "rum"]
    assert [c["k"] for c in table["cols"]] == ["what", "n", "how"]
    assert [(r["cells"]["what"], r["cells"].get("n"), r["lvl"], [x["q"] for x in r["refs"]], r.get("posts"))
            for r in table["rows"]] == [
        ("Laddboxar", 14, "B", ["14 st Hager Witty Pro laddboxar"], ["1.1"]),
        ("Laddplatser", 14, "A", ["komplett installation av 14 st"], ["1.1"]),
        ("Skyltar", 14, "A", ["Laddplatserna skyltas."], None),
        ("Mätare", 2, "A", [], None),
        ("Produktblad", 1, "A", ["Laddbox 11 kW, 3-fas"], None),
        ("Lastbalanseringar", None, "SM", [], None)]
    report = json.loads((first / "report.json").read_text())
    assert report["counts"] == {"stated": 1, "worked_out": 4, "unknown": 1}
    assert [(d["kind"], d["ref"]["q"]) for d in report["dropped"] if d["kind"] == "tallies"] == [
        ("tallies", "2 st mätare")]


def test_body_is_as_before_the_door_moved_and_no_token_is_kept(world, monkeypatch, tmp_path, capsys):
    """The body on the wire is byte for byte the one this branch built before the door moved. One token serves the
    run; a 401 fetches a new one. No token lands in a file of the run, the ledger or the output."""
    (tmp_path / "contract.ts").write_text(CONTRACT_TS)
    monkeypatch.setattr(read, "CONTRACT", tmp_path / "contract.ts")
    world["fail"] = lambda n: http_error(401, '{"error": {"code": 401}}') if n == 1 else None
    run.main(world["args"])
    sent = world["sent"]
    assert {step: wire for step, _, wire in sent} == WIRE, "the request body is no longer the one built before"
    assert [token for _, token, _ in sent] == ["ya29.fake-1"] + ["ya29.fake-2"] * 8
    out = capsys.readouterr()
    assert leaks(world["data"]) == [] and "ya29.fake" not in out.out + out.err


def test_a_busy_vertex_is_waited_out(world):
    """Vertex AI answers 429 RESOURCE_EXHAUSTED for five minutes of waiting, as it did when eight section requests ran
    at once. The run waits it out by itself and finishes. The first wait is the delay Google's answer names."""
    world["fail"] = lambda n: http_error(429, BUSY_42S if n == 1 else BUSY) if sum(world["slept"]) < 300 else None
    finished = run.main(world["args"])
    assert [i["outcome"] for i in json.loads((finished / "run.json").read_text())["invocations"]] == ["done"]
    assert (finished / "report.json").is_file() and world["slept"][0] == 42


@pytest.mark.parametrize(("gcloud", "fail", "says"), [
    (None, lambda n: None, "gcloud is not installed: install the Google Cloud CLI, then run `gcloud auth login`"),
    ("#!/bin/sh\necho 'ERROR: You do not currently have an active account selected.' >&2\nexit 1\n", lambda n: None,
     "gcloud gave no access token: run `gcloud auth login`"),
    (GCLOUD, lambda n: http_error(400, '{"error": "bad request from ya29.fake-1"}') if n == 1 else None, "HTTP 400"),
], ids=["no gcloud", "signed out", "an error echoes the token"])
def test_door_failure_says_what_to_do(world, capsys, gcloud, fail, says):
    """A missing gcloud or a signed-out account stops the run with one sentence that says what to run. An error
    message that echoes the token is kept without it."""
    if gcloud is None:
        world["gcloud"].unlink()
    else:
        world["gcloud"].write_text(gcloud)
    world["fail"] = fail
    with pytest.raises(SystemExit) as stopped:
        run.main(world["args"])
    assert says in str(stopped.value) and "ya29.fake" not in str(stopped.value)
    out = capsys.readouterr()
    assert leaks(world["data"]) == [] and "ya29.fake" not in out.out + out.err
