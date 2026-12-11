"""Rerunning a finished run makes no model request and writes a byte-identical bundle.json. Gemini is replaced by
canned answers, so the test spends nothing."""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import run  # noqa: E402
from pipeline import read  # noqa: E402

TENDER = Path.home() / "estim-os-data" / "projects" / "brf-karolinagarden" / "tender"
POST = {"nr": "1.1", "sec": "1", "name": "Laddbox Witty Pro", "q": 14, "unit": "st", "t": 2.5, "lvl": "B",
        "refs": [{"d": "D1", "p": 1, "q": "14 st Hager Witty Pro laddboxar"}, {"d": "D1", "p": 1, "q": "står inte där"}]}
ANSWERS = {"nycklarna: meta": {"meta": {"name": "Test"}, "docs": [], "sections": [{"k": "1", "name": "Laddboxar"}],
                               "tables": [], "fill": []},
           '{"posts": [...]}': {"posts": [POST]},
           "nycklarna: flags": {"flags": [], "krav": []},
           "nycklarna: checklist": {"checklist": [], "products": []}}


def fake(calls):
    def post(key, model, body):
        label = body["contents"][0]["parts"][-1]["text"]
        calls.append(label)
        answer = next(v for k, v in ANSWERS.items() if k in label)
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100, "totalTokenCount": 1100}}
    return post


def test_rerun_makes_no_request(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(read, "post", fake(calls))
    tender = tmp_path / "tender"
    shutil.copytree(TENDER, tender)
    args = [str(tender), "brf-karolinagarden", "--runs", str(tmp_path / "runs"), "--mask-amounts"]
    first = run.main(args)
    assert len(calls) == 4                                  # frame, one section, two review requests
    bundle = (first / "bundle.json").read_bytes()
    assert [r["q"] for r in json.loads(bundle)["posts"][0]["refs"]] == ["14 st Hager Witty Pro laddboxar"]
    second = run.main(args + ["--run-id", first.name])
    assert second == first and len(calls) == 4
    assert (second / "bundle.json").read_bytes() == bundle
