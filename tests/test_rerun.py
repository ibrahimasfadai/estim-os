"""A run end to end on an invented tender: a DOCX and a PDF product sheet. Vertex AI and gcloud are faked at their
edges, so the tests spend nothing: urlopen answers with canned JSON, and gcloud is a script on PATH that prints a new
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
                 {"d": "D1", "p": 1, "q": "står inte där"}]}
ANSWERS = {"frame": ("nycklarna: meta", {"meta": {"name": "Test"}, "docs": [], "sections": [{"k": "1", "name":
                                         "Laddboxar"}], "tables": [], "fill": []}),
           "posts": ('{"posts": [...]}', {"posts": [POST]}),
           "review-a": ("nycklarna: flags", {"flags": [], "krav": []}),
           "review-b": ("nycklarna: checklist", {"checklist": [], "products": []})}
URL = ("https://aiplatform.eu.rep.googleapis.com/v1/projects/project-from-env-file/locations/eu/publishers/google/"
       "models/gemini-4-neon:generateContent")
# sha256 of each request's bytes on the wire, as main built them for this tender and CONTRACT_TS when the door was
# the Gemini API. Moving the door must not change one byte of the body.
WIRE = {"frame": "7d26dd34d8926402bfa9603648f9c14382dd2f4f47a9bffd16de961a92cae37a",
        "posts": "58ec43c003192b394aa13f0f3890174e0471e6aa75638b77c09fe14a154b35d5",
        "review-a": "cb3c42c2bed1aec605db2e9e6b8a26255f1425f19688bb5d77e1662806783981",
        "review-b": "ae09bacc045a512ceb8f18e741c95055c30dfb8189e9cbaea39211d8fa090a79"}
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
    each request as (step, token, sha256 of the wire bytes). `fail` takes a request's number (1, 2 ...) and gives
    the HTTPError it gets instead of an answer, or None. A wait is recorded in `slept` instead of slept."""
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
                      "till ett pris av 12 500 kr per plats.")
    doc.save(tender / "Beskrivning.docx")
    (tender / "Witty Pro.pdf").write_bytes(pdf(["Produktblad Witty Pro", "Laddbox 11 kW, 3-fas"]))
    w: dict[str, Any] = {"data": data, "gcloud": bin_ / "gcloud", "args": [str(tender), "brf-test", "--mask-amounts"],
                         "sent": [], "slept": [], "fail": lambda n: None}

    def urlopen(req, timeout):
        assert req.full_url == URL
        label = json.loads(req.data)["contents"][0]["parts"][-1]["text"]
        step, answer = next((s, a) for s, (k, a) in ANSWERS.items() if k in label)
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


def test_rerun_makes_no_request(world, capsys):
    """Rerunning a finished run makes no model request and writes a byte-identical bundle.json."""
    first = run.main(world["args"])
    assert first.parent == world["data"] / "runs" / "brf-test"
    assert "guard: nothing to check" in capsys.readouterr().out
    assert len(world["sent"]) == 4                          # frame, one section, two review requests
    bundle = (first / "bundle.json").read_bytes()
    assert [r["q"] for r in json.loads(bundle)["posts"][0]["refs"]] == ["14 st Hager Witty Pro laddboxar"]
    assert {json.loads(p.read_text())["version"] for p in (first / "calls").glob("*.json")} == {"gemini-4-neon"}
    second = run.main([*world["args"], "--run-id", first.name])
    assert second == first and len(world["sent"]) == 4
    assert (second / "bundle.json").read_bytes() == bundle


def test_body_is_mains_and_no_token_is_kept(world, monkeypatch, tmp_path, capsys):
    """The body on the wire is byte for byte the one main built. One token serves the run; a 401 fetches a new one.
    No token lands in a file of the run, the ledger or the output."""
    (tmp_path / "contract.ts").write_text(CONTRACT_TS)
    monkeypatch.setattr(read, "CONTRACT", tmp_path / "contract.ts")
    world["fail"] = lambda n: http_error(401, '{"error": {"code": 401}}') if n == 1 else None
    run.main(world["args"])
    sent = world["sent"]
    assert {step: wire for step, _, wire in sent} == WIRE, "the request body is no longer the one main built"
    assert [token for _, token, _ in sent] == ["ya29.fake-1"] + ["ya29.fake-2"] * 4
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
