"""A zip in a tender, which anyone who reaches the API can upload: no file of it is written outside its own folder, the
zips of a tender unpack to at most what an upload may hold, a file of a zip is never held whole in memory, and a zip
that is not unpacked is listed in the file check with why. Every zip here is invented."""
import hashlib
import json
import sys
import tracemalloc
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from api import reading  # noqa: E402
from pipeline import intake as intake_module  # noqa: E402
from pipeline.intake import file_check, guard, intake, workers  # noqa: E402


def zipped(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in files.items():
            z.writestr(name, raw)


def checked(tender: Path, run: Path) -> list[tuple]:
    return [(f["name"], f["kind"], f.get("reason")) for f in file_check(intake(tender, run, False, workers()))]


def test_no_file_of_a_zip_lands_outside_its_folder_whatever_its_name(tmp_path):
    tender, run = tmp_path / "tender", tmp_path / "run"
    tender.mkdir()
    folder = hashlib.sha256(b"Bilagor.zip").hexdigest()[:12]           # where intake unpacks the zip
    zipped(tender / "Bilagor.zip", {"Plan.dwg": b"inne", f"../{folder}x/Plan.dwg": b"granne", "../Ute.dwg": b"ute",
                                    "a/../../Ute 2.dwg": b"ute", str(tmp_path / "Rot.dwg"): b"rot"})
    assert checked(tender, run) == [("Bilagor.zip/Plan.dwg", "unread", "dwg")]
    assert [p.relative_to(tmp_path) for p in tmp_path.rglob("*.dwg")] == [Path("run/unzipped", folder, "Plan.dwg")]


def test_the_zips_of_a_tender_unpack_to_at_most_what_an_upload_may_hold(tmp_path, monkeypatch):
    """A zip that would unpack past what the zips before it left is listed as not read, and nothing of it is written."""
    room = getattr(intake_module, "ZIP_ROOM", None)
    monkeypatch.setattr(intake_module, "ZIP_ROOM", 1 << 20, raising=False)
    tender, run = tmp_path / "tender", tmp_path / "run"
    tender.mkdir()
    zipped(tender / "A.zip", {"Plan A.dwg": bytes(600 << 10)})
    zipped(tender / "B.zip", {"Plan B.dwg": bytes(600 << 10)})
    assert checked(tender, run) == [("A.zip/Plan A.dwg", "unread", "dwg"), ("B.zip", "unread", "zip-large")]
    assert [p.name for p in (run / "unzipped").rglob("*") if p.is_file()] == ["Plan A.dwg"]
    assert room == reading.MAX_UPLOAD


def test_a_zip_with_no_file_is_listed_as_not_read(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    with zipfile.ZipFile(tender / "Tom.zip", "w") as z:
        z.mkdir("Ritningar")
    assert checked(tender, tmp_path / "run") == [("Tom.zip", "unread", "zip-empty")]


def test_the_guard_and_intake_hold_no_file_of_a_zip_whole_in_memory(tmp_path):
    big = 64 << 20
    tender, manifest = tmp_path / "tender", tmp_path / "MANIFEST.json"
    tender.mkdir()
    zipped(tender / "Bilagor.zip", {"Plan.dwg": bytes(big)})
    key = {"path": "Offert.pdf", "role": "estimate", "sha256": hashlib.sha256(b"offert").hexdigest()}
    manifest.write_text(json.dumps({"projects": {"brf-test": {"files": [key]}}}))
    tracemalloc.start()
    try:
        guard(tender, manifest)
        intake(tender, tmp_path / "run", False, workers())
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < big // 8


def test_the_guard_goes_on_past_a_zip_that_cannot_be_unpacked(tmp_path):
    tender, manifest = tmp_path / "tender", tmp_path / "MANIFEST.json"
    tender.mkdir()
    (tender / "Ritningar.zip").write_bytes(b"PK not a zip")
    key = {"path": "Offert.pdf", "role": "estimate", "sha256": hashlib.sha256(b"offert").hexdigest()}
    manifest.write_text(json.dumps({"projects": {"brf-test": {"files": [key]}}}))
    guard(tender, manifest)
