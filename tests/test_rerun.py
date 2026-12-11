"""A run asks for the list of what the tender asks first, and builds the calculation from it; rerunning a finished run
makes no model request and writes a byte-identical bundle.json. Gemini is replaced by canned answers, so the test
spends nothing. The tender is invented: a DOCX and a PDF product sheet. ESTIM_DATA points at a scratch folder without
a manifest, so the run also shows the defaults: runs/ and .env come from there."""
import json
import sys
from pathlib import Path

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
ANSWERS = {'{"krav": [...]}': {"krav": KRAV},
           "nycklarna: meta": {"meta": {"name": "Test"}, "docs": [], "sections": [{"k": "1", "name": "Laddboxar"}],
                               "tables": [], "fill": [],
                               "outline": [{"nr": "1.1", "sec": "1", "name": "Laddbox Witty Pro", "krav": ["K1"]}],
                               "aside": [{"id": "K3", "why": "Beställaren skyltar."}]},
           '{"posts": [...]}': {"posts": [POST]},
           "nyckeln: flags": {"flags": []},
           "nycklarna: checklist": {"checklist": [], "products": []}}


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


def fake(calls):
    def post(key, model, body):
        assert key == "from-env-file"
        label = body["contents"][0]["parts"][-1]["text"]
        calls.append(body["contents"][0]["parts"][-2]["text"] if "nycklarna: meta" in label else label)
        answer = next(v for k, v in ANSWERS.items() if k in label)
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100, "totalTokenCount": 1100}}
    return post


def test_rerun_makes_no_request(tmp_path, monkeypatch, capsys):
    calls = []
    data = tmp_path / "data"
    data.mkdir()
    (data / ".env").write_text("GEMINI_API_KEY=from-env-file\n")
    monkeypatch.setenv("ESTIM_DATA", str(data))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(read, "post", fake(calls))
    tender = tmp_path / "tender"
    tender.mkdir()
    doc = Document()
    doc.add_paragraph("Arbetet omfattar komplett installation av 14 st Hager Witty Pro laddboxar (11 kW, 3-fas) "
                      "till ett pris av 12 500 kr per plats. Entreprenören ska även installera lastbalansering. "
                      "Laddplatserna skyltas.")
    doc.save(tender / "Beskrivning.docx")
    (tender / "Witty Pro.pdf").write_bytes(pdf(["Produktblad Witty Pro", "Laddbox 11 kW, 3-fas"]))
    args = [str(tender), "brf-test", "--mask-amounts"]
    first = run.main(args)
    assert first.parent == data / "runs" / "brf-test"
    assert "guard: nothing to check" in capsys.readouterr().out
    assert len(calls) == 5                    # the list, the frame, one section, two review requests
    assert calls[1].startswith("KRAV\n") and '"id": "K4"' in calls[1]      # the frame is asked with the numbered list
    bundle = (first / "bundle.json").read_bytes()
    b = json.loads(bundle)
    assert [r["q"] for r in b["posts"][0]["refs"]] == ["14 st Hager Witty Pro laddboxar"]
    assert "krav" not in b["posts"][0]
    assert [(k["id"], k["status"], k["posts"], k.get("why")) for k in b["krav"]] == [
        ("K1", "kalkyl", ["1.1"], None), ("K2", "fraga", [], None), ("K3", "ej", [], "Beställaren skyltar."),
        ("K4", "info", [], None)]
    report = json.loads((first / "report.json").read_text())
    assert {k: report["requirements"][k] for k in ("entries", "taken", "set_aside", "open")} == {
        "entries": 4, "taken": 1, "set_aside": 1, "open": 1}
    second = run.main([*args, "--run-id", first.name])
    assert second == first and len(calls) == 5
    assert (second / "bundle.json").read_bytes() == bundle
