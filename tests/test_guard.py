"""The answer-key guard: a tender folder holding a file whose sha256 is a MANIFEST "estimate" entry is refused before
anything in it is read, also when the file is renamed or sits in a zip. Without a manifest it has nothing to check,
says so in one line, and the run goes on. Every file here is invented."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import run  # noqa: E402
from pipeline.intake import guard  # noqa: E402

KEY = b"%PDF-1.4\nOffert nr 1: 14 laddboxar, 182 000 kr\n"
TEXT = b"Arbetet omfattar 14 laddboxar."


@pytest.fixture
def tender(tmp_path):
    (tmp_path / "tender" / "bilagor").mkdir(parents=True)
    (tmp_path / "tender" / "beskrivning.txt").write_bytes(TEXT)
    (tmp_path / "tender" / "bilagor" / "plan.dwg").write_bytes(b"\x00dwg")
    return tmp_path / "tender"


@pytest.fixture
def manifest(tmp_path):
    files = [{"path": "Offert nr 1.pdf", "role": "estimate", "sha256": hashlib.sha256(KEY).hexdigest()},
             {"path": "beskrivning.txt", "role": "tender", "sha256": hashlib.sha256(TEXT).hexdigest()}]
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"projects": {"brf-test": {"files": files}}}))
    return tmp_path / "MANIFEST.json"


def assert_refused(tender, manifest, runs):
    """Nothing in the folder is read: the run folder holds only its lock and its events, which end with the refusal."""
    with pytest.raises(SystemExit, match="answer key"):
        run.main([str(tender), "brf-test", "--keys", str(manifest), "--runs", str(runs)])
    [folder] = (runs / "brf-test").iterdir()
    assert sorted(p.name for p in folder.iterdir()) == ["events.jsonl", "lock"]
    end = json.loads((folder / "events.jsonl").read_text().splitlines()[-1])
    assert (end["step"], end["event"], end["outcome"]) == ("run", "end", "refused") and "answer key" in end["why"]


def test_clean_tender_passes(tender, manifest):
    guard(tender, manifest)


def test_refuses_answer_key(tender, manifest, tmp_path):
    (tender / "Offert nr 1.pdf").write_bytes(KEY)
    assert_refused(tender, manifest, tmp_path / "runs")


def test_refuses_renamed_key_in_zip(tender, manifest, tmp_path):
    with zipfile.ZipFile(tender / "bilagor.zip", "w") as z:
        z.writestr("bilaga 3.pdf", KEY)
    assert_refused(tender, manifest, tmp_path / "runs")


def test_without_a_manifest_it_says_so_in_one_line(tender, tmp_path, capsys):
    (tender / "Offert nr 1.pdf").write_bytes(KEY)
    guard(tender, tmp_path / "no-data" / "MANIFEST.json")
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and "nothing to check" in out
