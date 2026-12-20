"""Reconcile two native drawing layouts before both the request and the final geometric count."""
from copy import deepcopy

import pytest
from test_labels import A1, LEGEND, PLAN, WALLS, pdf, read

from pipeline import intake, integrated
from pipeline.read import tender_lines

PAGE = {"p": 1, "w": 2000, "h": 1000}
A = [10.1, 10.1, 1, 1, "F1"]
B = [20.1, 10.1, 1, 1, "F1 "]
OTHER = [40, 35, 1, 1, "F1"]


def test_recover_one_occurrence_per_pair_of_identical_native_boxes():
    raw = {"F1F1": [[10.1, 10.1], [10.1, 10.1], [70, 50]], "F1": [[40, 35]]}
    lines = [A, B, OTHER, [70, 50, 2, 1, "F1F1"], A, B]
    data = {"files": [{"id": "D1", "kind": "pdf", "name": "Plan", "pages": [dict(PAGE, labels=raw)]}]}
    saved = deepcopy(data)
    updated = integrated.numbered_intake(data, {"D1": [lines]}, False, quality=True)
    assert updated["files"][0]["pages"][0]["labels"] == {
        "F1": [[40, 35], [10.1, 10.1], [20.1, 10.1]], "F1F1": [[70, 50]]}
    assert integrated.numbered_intake(data, {"D1": [lines]}, False)["files"][0]["pages"][0]["labels"] == raw
    assert data == saved


@pytest.mark.parametrize("lines", [[A, A], [A, A, A, OTHER], [A, [10.11, 10.1, 1, 1, "F1"], OTHER],
                                   [A, A, [10.1, 10.1, 1, 1, "F2"], OTHER], [A, A, [10.1, 10.1, 2, 1, "F1F1"], OTHER]])
def test_leave_close_or_ambiguous_boxes_alone(lines):
    raw = {"F1F1": [[10.1, 10.1]] * 2, "F1": [[40, 35]]}
    assert intake.quality_labels(PAGE, lines, raw) == raw


def legend():
    for i in range(3):
        yield [85, 10 + i * 5, 1, 1, f"F{i}"]
        yield [87.6, 9.5 + i * 5, 8, 1.4, "Beskrivning i förklaring"]


@pytest.mark.parametrize("case", ["offset", "lone", "same", "gap", "short", "interrupted", "ocr", "small"])
def test_only_exclude_a_column_of_distinct_labels_with_adjacent_explanations(case):
    lines = list(legend())
    page = PAGE.copy()
    if case == "lone":
        lines = lines[:2]
    if case == "same":
        for line in lines[::2]:
            line[4] = "F0"
    if case == "gap":
        lines[3][0] += 5
    if case == "short":
        lines[1][4] = "kort"
    if case == "interrupted":
        lines.append([86.2, 15, 1, 1, "F8"])
    if case == "ocr":
        page["ocr"] = True
    if case == "small":
        page["w"] = 800
    raw = {f"F{i}": [[30, 30], [85, 10 + i * 5]] for i in range(3)}
    assert intake.quality_labels(page, lines, raw) == ({k: [[30, 30]] for k in raw} if case == "offset" else raw)


def test_a_plan_label_repeated_above_and_below_another_is_not_a_legend():
    lines = list(legend())
    for line, label in zip(lines[::2], ("A1", "A2", "A1"), strict=True):
        line[0], line[1], line[4] = 85.12, line[1] + 0.13, label
    raw = {"A1": [[85.1, 10.1], [85.1, 20.1]], "A2": [[85.1, 15.1]]}
    assert intake.quality_labels(PAGE, lines, raw) == raw


def test_native_overprints_survive_request_and_post_check_once(tmp_path):
    duplicate = [(500, 300, 11, "G9"), (750, 300, 11, "G9")]
    sheet = pdf(A1, LEGEND + PLAN + duplicate + [(500, 800, 11, "G9")] + duplicate, WALLS)
    data = read(tmp_path, {"Plan.pdf": sheet})
    lines = tender_lines(tmp_path / "run", data)
    numbered = integrated.numbered_intake(data, lines, False, quality=True)
    result = intake.labels(data, quality_lines=lines)["D1"]["1"]
    assert len(result["G9"]) == 3 and "G9G9" not in result
    assert numbered["files"][0]["pages"][0]["labels"]["G9"] == result["G9"]


def test_coarse_marker_collision_cannot_remove_a_different_plan_label():
    lines = [*legend(), [85.01, 10.02, 1, 1, "F0"]]
    raw = {"F0": [[85, 10], [85, 10]]}
    assert intake.quality_labels(PAGE, lines, raw) == raw


def test_a_repeated_print_in_a_legend_cannot_add_a_mark():
    lines = [*legend(), *legend(), OTHER]
    raw = {"F1F1": [[85, 15]] * 2, "F1": [[40, 35]]}
    assert intake.quality_labels(PAGE, lines, raw) == {"F1": [[40, 35]]}
