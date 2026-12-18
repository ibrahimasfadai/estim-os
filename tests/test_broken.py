"""A file of a kind intake reads that does not open, and a file of a zip that does not unpack, is listed as unread with
why, and the rest of the tender is read: one damaged attachment does not end the reading. Every file here is made, each
broken the way a file was found to end intake before."""
import errno
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import zipfile
import zlib
from pathlib import Path

import docx
import openpyxl
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.intake import file_check, guard, intake, workers  # noqa: E402

GOOD = b"Artikel;Antal\nKabel;12\n"


def rezipped(raw: bytes, edits: dict) -> bytes:
    """The package with each part that edits names changed, or left out where the edit gives None."""
    src, out = zipfile.ZipFile(io.BytesIO(raw)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            data = edits.get(info.filename, lambda x: x)(src.read(info.filename))
            if data is not None:
                z.writestr(info.filename, data)
    return out.getvalue()


def workbook(edits: dict) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws["A1"] = "Kabel"
    buf = io.BytesIO()
    wb.save(buf)
    return rezipped(buf.getvalue(), edits)


def document(edits: dict) -> bytes:
    d = docx.Document()
    d.add_paragraph("Belysning")
    d.add_table(rows=2, cols=2).cell(0, 0).text = "Armatur"
    buf = io.BytesIO()
    d.save(buf)
    return rezipped(buf.getvalue(), edits)


def mismatched(xml: bytes) -> bytes:
    """The XML with its first closing tag made an opening one, so the parser refuses it."""
    return xml.replace(b"</", b"<", 1)


def merged_from_above(xml: bytes) -> bytes:
    """The table's first cell marked as going on from a cell above it, where there is no row; Word opens it."""
    return xml.replace(b"<w:tcPr>", b'<w:tcPr><w:vMerge w:val="continue"/>', 1)


def span_not_a_number(xml: bytes) -> bytes:
    """The table's first cell spanning a number of columns that is not a number."""
    return xml.replace(b"<w:tcPr>", b'<w:tcPr><w:gridSpan w:val="x"/>', 1)


def span_missing(xml: bytes) -> bytes:
    """The table's first cell spanning columns with no number of them given."""
    return xml.replace(b"<w:tcPr>", b"<w:tcPr><w:gridSpan/>", 1)


def external_entity(xml: bytes) -> bytes:
    """The XML with its cell text taken from a file outside the workbook, which the parser does not fetch."""
    return b'<!DOCTYPE r [<!ENTITY e SYSTEM "file:///nonexistent">]>' + xml.replace(b"Kabel", b"&e;", 1)


def png(ihdr_bytes: int = 13, second_chunk: bytes = b"IDAT") -> bytes:
    """A 40 by 30 white PNG, its header chunk cut to ihdr_bytes and the second of its two picture chunks given the
    type second_chunk."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    pixels = zlib.compress(b"".join(b"\x00" + b"\xff" * 120 for _ in range(30)))
    head = struct.pack(">IIBBBBB", 40, 30, 8, 2, 0, 0, 0)[:ihdr_bytes]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", pixels[:10]) +
            chunk(second_chunk, pixels[10:]) + chunk(b"IEND", b""))


def zipped(files: dict[str, bytes], stored: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    return buf.getvalue()


def changed_after_zipping(files: dict[str, bytes], name: str) -> bytes:
    """A stored zip in which the bytes of the file `name` changed after it was zipped, so they fail its CRC."""
    raw = zipped(files, stored=True)
    assert raw.count(files[name]) == 1
    return raw.replace(files[name], files[name][:-2] + b"9\n")


def offset_past_its_start(files: dict[str, bytes]) -> bytes:
    """A zip whose list of files says it starts 1 MiB further on than it does, so each file's header lies before the
    zip's first byte."""
    raw = bytearray(zipped(files))
    end = raw.rfind(b"PK\x05\x06")
    raw[end + 16:end + 20] = struct.pack("<I", struct.unpack("<I", raw[end + 16:end + 20])[0] + (1 << 20))
    return bytes(raw)


def encrypted(files: dict[str, bytes]) -> bytes:
    """A zip whose every file is marked encrypted, as one made with a password is."""
    raw = bytearray(zipped(files))
    for sig, flag in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        at = raw.find(sig)
        while at >= 0:
            raw[at + flag] |= 1
            at = raw.find(sig, at + 1)
    return bytes(raw)


def lying(name: str, said: int, real: bytes) -> bytes:
    """A zip of one file that states it unpacks to `said` bytes and holds `real` deflated."""
    data = zlib.compressobj(9, zlib.DEFLATED, -15)
    data = data.compress(real) + data.flush()
    crc, n = zlib.crc32(real), name.encode()
    local = struct.pack("<IHHHHHIIIHH", 0x04034b50, 20, 0, 8, 0, 0, crc, len(data), said, len(n), 0) + n + data
    central = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014b50, 20, 20, 0, 8, 0, 0, crc, len(data), said, len(n), 0,
                          0, 0, 0, 0, 0) + n
    return local + central + struct.pack("<IHHHHIIH", 0x06054b50, 0, 0, 1, 1, len(central), len(local), 0)


def read(tmp_path: Path, files: dict[str, bytes]) -> list[tuple]:
    tender = tmp_path / "tender"
    tender.mkdir()
    for name, raw in files.items():
        (tender / name).write_bytes(raw)
    data = intake(tender, tmp_path / "run", False, workers())
    return [(f["name"], f["kind"], f.get("reason")) for f in file_check(data)]


def test_a_tender_with_a_broken_workbook_and_a_zip_with_a_broken_file_is_read_with_the_two_listed_as_unread(tmp_path):
    zip_ = changed_after_zipping({"Lista.csv": b"Artikel;Antal\nRor;4\n", "Plan.csv": GOOD}, "Lista.csv")
    assert read(tmp_path, {"Beskrivning.csv": b"Artikel;Antal\nDosa;3\n", "Bilagor.zip": zip_,
                           "Mängd.xlsx": workbook({"xl/worksheets/sheet1.xml": mismatched})}) == [
        ("Beskrivning.csv", "csv", None), ("Bilagor.zip/Plan.csv", "csv", None),
        ("Bilagor.zip/Lista.csv", "unread", "broken"), ("Mängd.xlsx", "unread", "broken")]
    check = json.loads((tmp_path / "run" / "files.json").read_text())
    assert [f["why"] for f in check if f["kind"] == "unread"] == [
        "the file cannot be unpacked: Bad CRC-32 for file 'Lista.csv'",
        "the file cannot be opened: mismatched tag: line 1, column 515"]


@pytest.mark.parametrize("name, raw, said", [
    ("Mängd.xlsx", workbook({"xl/worksheets/sheet1.xml": mismatched}), "mismatched tag"),
    ("Mängd.xlsx", workbook({"xl/worksheets/sheet1.xml": external_entity}), "undefined entity &e;"),
    ("Mängd.xlsx", workbook({"xl/workbook.xml": lambda x: None}), "There is no item named 'xl/workbook.xml'"),
    ("Mängd.xls", workbook({"xl/worksheets/sheet1.xml": mismatched}), "mismatched tag"),
    ("Beskrivning.docx", document({"word/document.xml": mismatched}), "Opening and ending tag mismatch"),
    ("Beskrivning.docx", document({"word/document.xml": lambda x: None}),
     "There is no item named 'word/document.xml'"),
    ("Beskrivning.docx", document({"word/document.xml": merged_from_above}), "no tr above topmost tr in w:tbl"),
    ("Beskrivning.docx", document({"word/document.xml": span_not_a_number}), "invalid literal for int()"),
    ("Beskrivning.docx", document({"word/document.xml": span_missing}), "required 'w:val' attribute not present"),
    ("Lista.csv", b"Artikel;" + b"x" * 200_000 + b"\n", "field larger than field limit"),
    ("Plan.png", png(ihdr_bytes=8), "Truncated IHDR chunk"),
    ("Plan.png", png(second_chunk=b"\x11\xa1#B"), "broken PNG file"),
    ("Plan.png", b"not a picture", "cannot identify image file 'Plan.png'"),
], ids=["xlsx-xml", "xlsx-entity", "xlsx-no-workbook", "xls-xml", "docx-xml", "docx-no-document",
        "docx-table-merged-from-above", "docx-table-span-not-a-number", "docx-table-span-missing", "csv-long-field",
        "png-short-header", "png-chunk-type", "png-not-a-picture"])
def test_a_file_that_does_not_open_is_listed_as_unread_and_the_rest_is_read(tmp_path, name, raw, said):
    listed = read(tmp_path, {"Bra.csv": GOOD, name: raw})
    assert listed == sorted([("Bra.csv", "csv", None), (name, "unread", "broken")])
    why = next(f["why"] for f in json.loads((tmp_path / "run" / "files.json").read_text()) if f["name"] == name)
    assert why.startswith("the file cannot be opened: ") and said in why and str(tmp_path) not in why


@pytest.mark.parametrize("zip_, listed, said", [
    (changed_after_zipping({"Lista.csv": b"Artikel;Antal\nRor;4\n", "Bilagor/El/Plan.csv": GOOD}, "Lista.csv"),
     [("B.zip/Bilagor/El/Plan.csv", "csv", None), ("B.zip/Lista.csv", "unread", "broken")],
     "Bad CRC-32 for file 'Lista.csv'"),
    (lying("Lista.csv", 10, b"0" * (1 << 20)), [("B.zip/Lista.csv", "unread", "broken")],
     "Bad CRC-32 for file 'Lista.csv'"),
    (encrypted({"Lista.csv": b"Artikel;Antal\nRor;4\n", "Plan.csv": GOOD}),
     [("B.zip/Lista.csv", "unread", "broken"), ("B.zip/Plan.csv", "unread", "broken")],
     "is encrypted, password required for extraction"),
    (zipped({"Ritningar": b"x", "Ritningar/Plan.csv": GOOD, "Lista.csv": GOOD}),
     [("B.zip/Lista.csv", "csv", None), ("B.zip/Ritningar", "unread", "type"),
      ("B.zip/Ritningar/Plan.csv", "unread", "broken")],
     "File exists"),
    (zipped({"n" * 300 + ".csv": GOOD, "Lista.csv": GOOD}),
     [("B.zip/Lista.csv", "csv", None), ("B.zip/" + "n" * 300 + ".csv", "unread", "broken")],
     "File name too long"),
    (zipped({"Inre.zip": changed_after_zipping({"Lista.csv": b"Artikel;Antal\nRor;4\n", "Plan.csv": GOOD},
                                               "Lista.csv")}),
     [("B.zip/Inre.zip/Plan.csv", "csv", None), ("B.zip/Inre.zip/Lista.csv", "unread", "broken")],
     "Bad CRC-32 for file 'Lista.csv'"),
    (changed_after_zipping({"Inre.zip": zipped({"Plan.csv": GOOD}), "Lista.csv": GOOD}, "Inre.zip"),
     [("B.zip/Lista.csv", "csv", None), ("B.zip/Inre.zip", "unread", "broken")],
     "Bad CRC-32 for file 'Inre.zip'"),
    (offset_past_its_start({"Lista.csv": GOOD}), [("B.zip/Lista.csv", "unread", "broken")], "Invalid argument"),
], ids=["crc", "states-less-than-it-holds", "encrypted", "file-and-folder-of-one-name", "name-too-long",
        "zip-in-zip", "zip-in-zip-fails-its-crc", "offset-past-its-start"])
def test_a_file_of_a_zip_that_does_not_unpack_is_listed_as_unread_and_the_others_are_read(tmp_path, zip_, listed,
                                                                                         said):
    assert read(tmp_path, {"B.zip": zip_}) == listed
    for f in json.loads((tmp_path / "run" / "files.json").read_text()):
        if f.get("reason") == "broken":
            assert f["why"].startswith("the file cannot be unpacked: ") and said in f["why"]
            assert str(tmp_path) not in f["why"]


def test_intake_again_in_the_same_run_folder_as_fresh_does_lists_the_same_files(tmp_path):
    tender, run = tmp_path / "tender", tmp_path / "run"
    tender.mkdir()
    (tender / "B.zip").write_bytes(changed_after_zipping({"Lista.csv": b"Artikel;Antal\nRor;4\n", "Plan.csv": GOOD},
                                                         "Lista.csv"))
    first = file_check(intake(tender, run, False, workers()))
    assert file_check(intake(tender, run, False, workers())) == first
    assert [(f["name"], f["kind"]) for f in first] == [("B.zip/Plan.csv", "csv"), ("B.zip/Lista.csv", "unread")]


def fails(error: BaseException):
    def call(*args, **kwargs):
        raise error
    return call


@pytest.mark.parametrize("name, raw, target, error", [
    ("B.zip", zipped({"Lista.csv": GOOD}), (shutil, "copyfileobj"), OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))),
    ("B.zip", zipped({"Lista.csv": GOOD}), (shutil, "copyfileobj"), OSError(errno.EDQUOT, os.strerror(errno.EDQUOT))),
    ("B.zip", zipped({"Lista.csv": GOOD}), (shutil, "copyfileobj"), OSError(errno.EACCES, os.strerror(errno.EACCES))),
    ("B.zip", zipped({"Lista.csv": GOOD}), (zipfile, "ZipFile"), OSError(errno.EACCES, os.strerror(errno.EACCES))),
    ("Plan.png", png(), (Image, "open"), MemoryError()),
    ("Mängd.xlsx", workbook({}), (openpyxl, "load_workbook"), MemoryError()),
    ("Beskrivning.docx", document({}), (docx, "Document"), MemoryError()),
], ids=["copy-disk-full", "copy-quota", "copy-refused", "open-zip-refused", "picture-out-of-memory",
        "workbook-out-of-memory", "document-out-of-memory"])
def test_a_fault_of_this_machine_while_a_file_is_unpacked_or_opened_ends_the_reading(tmp_path, monkeypatch, name,
                                                                                     raw, target, error):
    tender = tmp_path / "tender"
    tender.mkdir()
    (tender / name).write_bytes(raw)
    monkeypatch.setattr(*target, fails(error))
    with pytest.raises(type(error)) as ended:
        intake(tender, tmp_path / "run", False, workers())
    assert ended.value is error


def test_an_error_in_intakes_own_code_as_it_reads_a_word_file_ends_the_reading(tmp_path, monkeypatch):
    from pipeline.docx_render import glue
    tender = tmp_path / "tender"
    tender.mkdir()
    (tender / "Beskrivning.docx").write_bytes(document({}))
    error = AttributeError("'Document' object has no attribute 'iter_inner_content'")
    monkeypatch.setattr(glue, "word_pages", fails(error))
    with pytest.raises(AttributeError) as ended:
        intake(tender, tmp_path / "run", False, workers())
    assert ended.value is error


def test_a_pdf_in_a_zip_that_fails_its_crc_is_not_read_though_its_bytes_open(tmp_path):
    from test_rerun import pdf
    raw = pdf(["Arbetet omfattar 14 laddboxar."])
    zip_ = changed_after_zipping({"Beskrivning.pdf": raw}, "Beskrivning.pdf")
    assert read(tmp_path, {"B.zip": zip_}) == [("B.zip/Beskrivning.pdf", "unread", "broken")]


def test_two_files_of_a_zip_that_do_not_unpack_to_the_same_bytes_are_each_listed_and_not_as_copies(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    (tender / "A.csv").write_bytes(GOOD)
    (tender / "B.zip").write_bytes(encrypted({"Lista 1.csv": GOOD, "Lista 2.csv": GOOD}))
    (tender / "C.csv").write_bytes(GOOD)
    data = intake(tender, tmp_path / "run", False, workers())
    assert [(f["name"], f.get("id"), f["kind"], f.get("duplicate_of")) for f in data["files"]] == [
        ("A.csv", "D1", "csv", None), ("B.zip/Lista 1.csv", "D2", "unread", None),
        ("B.zip/Lista 2.csv", "D3", "unread", None), ("C.csv", None, "duplicate", "D1")]


def test_a_zip_whose_list_of_files_is_broken_is_listed_as_not_unpacked(tmp_path):
    raw = zipped({"Lista.csv": GOOD})
    assert zipfile.is_zipfile(io.BytesIO(raw.replace(b"PK\x01\x02", b"PK\x01\x09")))
    assert read(tmp_path, {"B.zip": raw.replace(b"PK\x01\x02", b"PK\x01\x09")}) == [("B.zip", "unread", "zip")]


def test_the_guard_goes_on_past_a_file_of_a_zip_that_does_not_unpack(tmp_path):
    tender, manifest = tmp_path / "tender", tmp_path / "MANIFEST.json"
    tender.mkdir()
    (tender / "B.zip").write_bytes(encrypted({"Lista.csv": GOOD}))
    key = {"path": "Offert.pdf", "role": "estimate", "sha256": hashlib.sha256(b"offert").hexdigest()}
    manifest.write_text(json.dumps({"projects": {"brf-test": {"files": [key]}}}))
    guard(tender, manifest)
