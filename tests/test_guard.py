"""The answer-key guard: a tender folder holding a file whose sha256 is a MANIFEST "estimate" entry is refused before
anything is read, also when the file is renamed or sits in a zip."""
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import run  # noqa: E402
from pipeline.intake import guard  # noqa: E402

DATA = Path.home() / "estim-os-data"
PROJECT = DATA / "projects" / "brf-karolinagarden"
KEY = PROJECT / "estimate" / "Offert nr 198.pdf"


@pytest.fixture
def tender(tmp_path):
    shutil.copytree(PROJECT / "tender", tmp_path / "tender")
    return tmp_path / "tender"


def test_clean_tender_passes(tender):
    guard(tender, DATA / "MANIFEST.json")


def test_refuses_answer_key(tender, tmp_path):
    shutil.copy(KEY, tender / KEY.name)
    with pytest.raises(SystemExit, match="answer key"):
        run.main([str(tender), "brf-karolinagarden", "--runs", str(tmp_path / "runs")])
    assert not (tmp_path / "runs").exists()


def test_refuses_renamed_key_in_zip(tender, tmp_path):
    with zipfile.ZipFile(tender / "bilagor.zip", "w") as z:
        z.writestr("bilaga 3.pdf", KEY.read_bytes())
    with pytest.raises(SystemExit, match="answer key"):
        run.main([str(tender), "brf-karolinagarden", "--runs", str(tmp_path / "runs")])
    assert not (tmp_path / "runs").exists()
