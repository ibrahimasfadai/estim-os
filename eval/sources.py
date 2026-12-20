"""Check quoted sources, page assignments and form fields against the reading's saved evidence."""
import json
import math
from collections import Counter
from copy import deepcopy
from datetime import datetime
from importlib import import_module

from eval.scorecard import strict_json
from pipeline import check, workbook
from pipeline.check import PRICED
from pipeline.intake import whole_cells

BAD_DATA = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError)


def load(path):
    return strict_json(path.read_text())


def numeric(n) -> bool:
    return type(n) in (float, int) and math.isfinite(n)


def measure_number(value):
    """Only numeric measurements from the input files may be echoed."""
    if not numeric(value) or value < 0:
        raise ValueError("invalid measurement")
    return value


def timestamp(row: dict) -> float:
    at = datetime.fromisoformat(row["at"])
    if at.tzinfo is None:
        raise ValueError("timestamp needs offset")
    return at.timestamp()


def stage(step: str) -> str:
    """Only fixed stage names leave the evaluator."""
    name = step.partition("-")[0]
    known = {"guard", "intake", "list", "advice", "embed", "decision", "form", "frame", "posts", "review",
             "reconcile", "check"}
    return name if name in known else "other"


def encoded(value):
    """JSON identity distinguishes a count of one from a boolean and preserves duplicate occurrences."""
    return json.dumps(value, sort_keys=True, allow_nan=False)


def references(value):
    """Only source slots. Page assignments and picture decisions also have d and p."""
    if isinstance(value, list):
        for item in value:
            yield from references(item)
    elif isinstance(value, dict):
        for key, child in value.items():
            if key in ("refs", "qtyRefs"):
                if child is not None:
                    yield from child if isinstance(child, list) else [child]
            elif key in ("src", "guide", "valueSrc", "columnSrc"):
                if child is not None:
                    yield child
            elif key != "cells":
                yield from references(child)


def checked_ref(ref, boxes, pages=None, *, redacted=(), keep_mask=False, views=None):
    """Return only the printed occurrence within the assigned, numbered lines."""
    if not isinstance(ref, dict) or not isinstance(ref.get("q"), str):
        return None
    d, p, first, last = (ref.get(k) for k in ("d", "p", "line", "endLine"))
    if (type(p) is not int or type(first) is not int or type(last) is not int or not 1 <= p <= len(boxes.get(d, []))
            or not 1 <= first <= last <= len(boxes[d][p - 1]) or (pages is not None and (d, p) not in pages)):
        return None
    place = getattr(check, "place", None)
    if not place:
        return None
    # Workbook answers saw masked lines. A guessed bare amount cannot match them. Both the final
    # source inventory and the field itself contain the occurrence restored at the final check.
    anchored = getattr(check, "anchored", None)
    if d in redacted and anchored and hasattr(check, "WORKBOOK_AMOUNT"):
        located = anchored(ref, boxes[d], keep_mask=keep_mask, redact=True, views=views)
    else:
        located = place(ref, boxes)
    if located and located[0] == p:
        return {"d": d, "p": p, "line": first, "endLine": last, "q": located[1]}
    return None


def drawing_trace(answer, boxes, doc, page, positions, context, *, request=None):
    """Trace a manually mapped control in one raw list. Report co-citations, never grade the work from them.

    A position and its supporting legend or note must occur on the same work row. An exact overprint
    names the same position. Pass the original request to decode copied line numbers in raw answers.
    """
    if request is not None:
        from pipeline import fast_extract

        if fast_extract.copied_markers(request):
            answer = deepcopy(answer)
            fast_extract.restore_markers(answer, boxes, {(doc, page)}, ())
    sheet = boxes[doc][page - 1]

    def span(first, last):
        if not 1 <= first <= last <= len(sheet):
            raise ValueError("drawing control outside the sheet")
        return {tuple(box) for box in sheet[first - 1:last]}

    places = [(first, span(first, last)) for first, last in positions]
    required = set().union(*(span(*pair) for pair in context))
    relevant = required.union(*(mark for _, mark in places))
    result = {key: [] for key in ("work", "count", "partial", "rejected", "other")}
    for kind in ("krav", "tallies"):
        for row in answer[kind]:
            seen = set()
            refs = row["refs"]
            if kind == "tallies" and row.get("src"):
                refs = [*refs, row["src"]]
            for ref in refs:
                if (ref["d"], ref["p"]) != (doc, page):
                    continue
                first, last = ref["line"], ref["endLine"]
                if not 1 <= first <= last <= len(sheet) or relevant.isdisjoint(span(first, last)):
                    continue
                if not (checked := checked_ref(ref, boxes)):
                    result["rejected"].append(first)
                    continue
                if checked["q"].split() == " ".join(b[4] for b in sheet[first - 1:last]).split():
                    seen.update(span(first, last))
            if kind == "tallies":
                bucket = "count"
            elif row["cat"] != "arbete":
                bucket = "other"
            else:
                bucket = "work" if required <= seen else "partial"
            result[bucket].extend(first for first, mark in places if mark <= seen)
    return result


def line_boxes(run, bundle):
    boxes = {}
    files = {f["id"]: f for f in load(run / "intake.json")["files"] if "id" in f}
    for doc in bundle["docs"]:
        key = doc["id"]
        if not key.isalnum() or key in boxes:
            raise ValueError("invalid document id")
        boxes[key] = workbook.indexed_lines(files[key], load(run / "b" / "lines" / f"{key}.json"))
        if len(boxes[key]) != len(doc["pages"]):
            raise ValueError("incomplete line inventory")
    return boxes


def missing_slots(kind, value, boxes):
    """Count absent required citations separately from supplied citations which did not resolve."""
    if isinstance(value, list):
        return sum(missing_slots(kind, child, boxes) for child in value)
    if not isinstance(value, dict):
        return 0
    refs = value.get("refs", [])
    needed = 0
    if kind in ("krav", "form", "checklist", "flags"):
        needed = 1
    if kind == "flags" and value.get("kind") == "motstrid":
        kept = [v for ref in refs if (v := checked_ref(ref, boxes))]
        needed = 2 + len(kept) - len({tuple(v.values()) for v in kept})
    if kind == "tallies" and "what" in value and value.get("src") is None:
        needed = 1
    if kind in ("posts", "products") and value.get("lvl") in ("B", "R", "SM", "EXT"):
        needed = 0 if kind == "posts" and value.get("qtyRefs") else 1
    if kind == "tables" and value.get("lvl") in ("B", "R"):
        needed = 1
    return max(0, needed - (len(refs) if isinstance(refs, list) else 1)) + sum(
        missing_slots(kind, child, boxes) for key, child in value.items()
        if key not in ("refs", "qtyRefs", "src", "guide", "cells"))


def sources(run, answers, bundle, report, out, boxes=None, incomplete=(), proof=None):
    if not hasattr(check, "place"):
        out["gaps"].append("anchored source checker unavailable")
    if boxes is None:
        boxes = line_boxes(run, bundle)
    # Count missing slots before filtering. A row left empty by a rejected quote is counted once.
    counts, missing, invalid, dropped = Counter(), Counter(), Counter(), Counter()
    groups = {"krav": "list", "posts": "calculation", "tables": "calculation", "fill": "calculation"}

    inferred, reported = Counter(), Counter()
    verified = 0
    # Each retained input from a rejected form contributes exactly one checked row quote.
    # The failed source remains in that attempt's separate inventory below.
    if recovered := out.get("form", {}).get("recovered"):
        counts["closing"] += recovered
        verified += recovered
    for step, answer in answers.items() if isinstance(answers, dict) else enumerate(answers):
        for kind, value in answer.items():
            group = groups.get(kind, "closing")
            for ref in references(value):
                counts[group] += 1
                # List tallies are planning inputs. Only the section and reconciliation counts
                # reach the final checker, which verifies src and refs before merging them.
                if not (kind == "tallies" and isinstance(step, str) and stage(step) == "list"):
                    verified += 1
                if not checked_ref(ref, boxes):
                    invalid[group, step, kind, json.dumps(ref, sort_keys=True)] += 1
            inferred[step, kind] += missing_slots(kind, value, boxes)
    for item in report["dropped"]:
        kind, step, ref = item["kind"], item.get("item", 0), item["ref"]
        if ref is None:
            reported[step, kind] += 1
        else:
            dropped[groups.get(kind, "closing"), step, kind, json.dumps(ref, sort_keys=True)] += 1
            if not (kind == "tallies" and isinstance(step, str) and stage(step) == "list"):
                verified -= 1
    for (_, kind), count in (inferred | reported).items():
        missing[groups.get(kind, "closing")] += count
    result = out["sources"] = {}
    failures = invalid | dropped
    for name in ("list", "calculation", "closing"):
        failed = sum(n for (g, *_), n in failures.items() if g == name) + missing[name]
        n = counts[name] + missing[name]
        result[name] = {"raw": counts[name], "missing": missing[name], "failed_including_missing": failed,
                        "within_1_in_200": failed * 200 <= n if n else None,
                        "dropped": sum(n for (g, *_), n in dropped.items() if g == name)
                        + sum(n for (_, k), n in reported.items() if groups.get(k, "closing") == name)}
    total, failed = counts.total() + missing.total(), failures.total() + missing.total()
    final = list(references(bundle))
    unplaced = sum(not checked_ref(r, boxes) for r in final)
    without = [{"kind": kind, "item": it.get("nr") or it.get("id"),
                "name": it.get("name") or it.get("title") or it.get("label")}
               for kind in ("posts", "flags", "krav", "checklist", "products") for it in bundle[kind]
               if not (it.get("refs") or it.get("qtyRefs"))]
    # Count each failed slot once, separately from the retained answers. A refreshed report cannot
    # conceal a deleted drop, since the rejected answer itself has been checked against the same inputs.
    proof = proof or {}
    replayed = proof.get("retry_sources", {})
    rejected = [{k: c[k] for k in ("step", "attempt_ids", "dropped")} for c in incomplete if c.get("dropped")]
    consistent = rejected == report.get("integrated", {}).get("failed_dropped", [])
    discarded, unknown, attempts = [], 0, 0
    for call in incomplete:
        stored = call.get("dropped", [])
        drops = [] if call.get("split") else replayed.get(call["step"], stored)
        if drops is None or ("retry_sources" not in proof and call.get("finish") == "STOP"
                             and out["checks"].get("producer_replay") is not True):
            unknown += 1
            drops = stored
        consistent &= drops == stored
        discarded.extend(drops)
        attempts += bool(drops)
    out["checks"]["failed_source_inventory"] = False if not consistent else None if unknown else True
    if not consistent:
        out["gaps"].append("inconsistent failed answer source inventory")
    if unknown:
        out["gaps"].append("unverified rejected answer sources")
        result["unverified_attempts"] = unknown
    result["failed_answers"] = {"attempts": attempts, "dropped": len(discarded),
                                "missing": sum(d["ref"] is None for d in discarded)}
    total += len(discarded)
    failed += len(discarded)
    if unknown:
        result.update(known_total=total, known_failed=failed)
    result.update(total=None if unknown else total, failed=None if unknown else failed,
                  final=len(final), final_unplaced=unplaced,
                  final_without_source=len(without), moved=measure_number(report["quotes"]["moved"]))
    # Include early closing and workbook review flags. A checkbox question reuses a raw form citation.
    if "closing_flags" in proof:
        supplied = sum(len(a.get("flags", [])) for a in answers.values())
        verified += sum(len(f["refs"]) for f in proof["checked"]["flags"][supplied:proof["closing_flags"]])
        verified -= proof.get("checkbox_refs", 0)
        # Derived register rows are checked before placement, like closing flags. They are
        # never additional model evidence in the raw denominator above.
        verified += proof.get("observation_refs", 0)
    out["checks"]["verified_sources"] = (verified == report["quotes"].get("verified") and not result["moved"])
    if (len(report["dropped"]) != report["quotes"]["dropped"] or failures.total() > counts.total()
            or report["without_source"] != without):
        out["gaps"].append("inconsistent source totals")
    out["checks"]["sources_within_1_in_200"] = None if unknown else consistent and total > 0 and failed * 200 <= total
    out["checks"]["final_locations"] = bool(final) and not unplaced and not result["moved"]


def list_order(steps):
    """IDs follow the original group number, then left and right split leaves, regardless of completion order."""
    return sorted((s for s in steps if stage(s) == "list"), key=lambda s: (int(s.split("-")[1]), s))


def page_breaks(calls, answers, intake, boxes):
    """A continuation can reuse just the supplied excerpt, tied to evidence on the next page of the same PDF."""
    from pipeline import fast_extract, operations

    pages = {(f["id"], p["p"]) for f in intake["files"] for p in f.get("pages", [])}
    workbooks = {f["id"] for f in intake["files"] if f["kind"] == "xlsx"}
    extras = {}
    for step in list_order(answers):
        answer = answers[step]
        batch = tuple(sorted((p["d"], p["p"]) for p in answer["sidor"]))
        if not batch or not set(batch) <= pages:
            raise ValueError("invalid extraction pages")
        if fast_extract.copied_markers(calls[step]["request"]):
            # Work on the expanded copy. The raw record and every failed citation stay intact.
            fast_extract.restore_markers(answer, boxes, batch, workbooks)
        ref = fast_extract.page_break(batch, intake, boxes)
        parts = calls[step]["request"]["contents"][0]["parts"]
        actual = [p for p in parts if p.get("text", "").startswith("SIDBYTE\n")]
        if actual != ([operations.part("SIDBYTE", {"refs": [ref]})] if ref else []):
            raise ValueError("unexpected page context")
        if not ref:
            continue
        previous = ref["d"], ref["p"]
        if ((ref["d"], ref["p"] + 1) != batch[0] or not checked_ref(ref, boxes)
                or any((r["d"], r["p"]) == previous for r in references(answer["tallies"]))):
            raise ValueError("invalid page context")
        for row in answer["krav"]:
            prior = [r for r in row["refs"] if (r["d"], r["p"]) == previous]
            if prior and (prior != [ref] or not any(checked_ref(r, boxes, {batch[0]}) for r in row["refs"])):
                raise ValueError("unverified continuation")
        extras[step] = ref
    return extras


def origins(bundle, answers, report, boxes, out, redacted, *, fast=False, extras=None):
    """Rebuild the row, including its exact checked sources, from its original answer and position."""
    audit = report["integrated"]
    raw, rejected = {}, Counter()
    try:
        # New readers mask amounts in requirement text before assigning row IDs.
        mask = getattr(import_module("pipeline.operations"), "masked", None)
    except ImportError:
        mask = None
    for step, a in answers.items():
        if stage(step) != "list":
            continue
        pages = {(p["d"], p["p"]) for p in a["sidor"]}
        continuation = (extras or {}).get(step)
        for i, row in enumerate(a["krav"], 1):
            refs = []
            for ref in row["refs"] or [None]:
                scope = pages
                if continuation and ref == continuation:
                    scope = pages | {(continuation["d"], continuation["p"])}
                if src := checked_ref(ref, boxes, scope, redacted=redacted):
                    refs.append(src)
                else:
                    rejected[step, json.dumps(ref, sort_keys=True)] += 1
            raw[step, i] = (mask(row["text"]) if mask else row["text"], row["cat"], refs)
    dropped = Counter((r["item"], json.dumps(r["ref"], sort_keys=True)) for r in report["dropped"]
                      if r["kind"] == "krav")
    index = {k: (v["step"], v["position"]) for k, v in audit["origins"].items()}
    rows = bundle["krav"]
    out["checks"]["row_origins"] = (
        len(raw) == len(rows) == len(index) and set(raw) == set(index.values())
        and set(index) == {r["id"] for r in rows} and rejected == dropped
        and [r["id"] for r in rows if not r["refs"]] == audit["unsourced"]
        and all(r["text"].strip() and raw[index[r["id"]]] == (r["text"], r["cat"], r["refs"]) for r in rows))
    if fast:
        expected = [(step, i) for step in list_order(answers) for i in range(1, len(answers[step]["krav"]) + 1)]
        out["checks"]["row_origins"] &= (
            [r["id"] for r in rows] == [f"K{i}" for i in range(1, len(expected) + 1)]
            and all(type(pos) is int for _, pos in index.values()) and [index[r["id"]] for r in rows] == expected)


def workbook_cell(value):
    sheet, _, address = value.partition("!")
    column = address.rstrip("0123456789")
    row = address[len(column):]
    return (sheet.isascii() and sheet.isdecimal() and not sheet.startswith("0") and column.isascii()
            and column.isalpha() and column.isupper() and row.isdecimal() and not row.startswith("0"))


def questions_delivered(questions, reported, flags, boxes, doc, views):
    """Prove each exception from the raw row and its original numbered line, including the internal-only flag."""
    if len(questions) != len(reported):
        return False
    for question, entry in zip(questions, reported, strict=True):
        [ref] = question["refs"]
        source = checked_ref(ref, boxes, redacted={doc}, views=views)
        key = entry["flag"]
        expected = {**question, "flag": key, "refs": [source]}
        if not source or not key.startswith("checkbox-") or encoded(expected) != encoded(entry):
            return False
        flag = import_module("pipeline.integrated").checkbox_flag(expected)
        if encoded([f for f in flags if f["id"] == key]) != encoded([flag]):
            return False
    return True


def reviews_delivered(reviews, form, flags, boxes, views):
    """Every automatic flag must keep its sheet, anchor and complete verified label without a new field."""
    reported, doc = form.get("review", []), form["doc"]
    if len(reported) != len(reviews):
        return False
    for i, (review, entry) in enumerate(zip(reviews, reported, strict=True), 1):
        key = entry["flag"]
        if key.rstrip("-") != f"form-review-{form['step'].removeprefix('form-')}-{i}":
            return False
        if encoded(entry) != encoded(dict(review, flag=key)) or not review["refs"]:
            return False
        [ref] = review["refs"]
        if ref["d"] != doc or checked_ref(ref, boxes, redacted={doc}, views=views) != ref:
            return False
        expected = import_module("pipeline.integrated").form_review_flag(entry)
        if encoded([f for f in flags if f["id"] == key]) != encoded([expected]):
            return False
    return True


def fields(bundle, report, answers, out, boxes, intake, calls, *, quality=False, incomplete=()):
    """Replay the checker on the retained field order. Never infer identity from label counts alone."""
    labels, cells, destinations = Counter(), Counter(), set()
    positions, views = [], {}
    audit = report["integrated"]
    candidates = Counter((p["d"], p["p"]) for p in audit["pages"] if p["form"])
    inventory = audit["forms"]
    accounted = Counter((f["doc"], p) for f in inventory for p in f["pages"])
    files = {f["id"]: f for f in intake["files"] if f.get("id")}
    valid = (candidates == accounted and len({f["doc"] for f in inventory}) == len(inventory)
             and Counter(f["step"] for f in inventory) == Counter(s for s in answers if stage(s) == "form"))
    items, valid_cells, excluded, internal, unresolved = [], True, 0, 0, 0
    recovered_count = 0
    for form in inventory:
        d, step = form["doc"], form["step"]
        raw = answers[step]["form"]
        sheet = files[d]["kind"] == "xlsx"
        retained, questions, reviews = raw, [], []
        recovered = []
        if sheet:
            parts = calls[step]["request"]["contents"][0]["parts"]
            layouts = [strict_json(p["text"].partition("\n")[2]) for p in parts
                       if p.get("text", "").startswith("ARBETSBOK\n")]
            same = bool(form["layout"]) and encoded(layouts) == encoded([form["layout"]])
            valid_cells &= same
            valid &= same
            # Like the reader, compare the label with the checked, still masked excerpt.
            # Raw quotations can have different spacing from the printed occurrence.
            candidates_in_order = list(raw)
            for i, field in enumerate(raw):
                if "cell" not in field:
                    [ref] = field["refs"]
                    source = checked_ref(ref, boxes, redacted={d}, keep_mask=True, views=views)
                    if not source or source["d"] != d:
                        raise ValueError("unverified checkbox source")
                    candidates_in_order[i] = {**field, "refs": [source]}
            visible = views[d][0] if d in views else boxes[d]
            origins = whole_cells(files[d], boxes[d]) if any("cell" not in f for f in raw) else []
            retained, questions = workbook.split_fields(layouts[0], candidates_in_order, d, visible, origins)
            if quality and "prior_form" in calls[step] and not questions:
                previous = import_module("pipeline.operations").prior_form(calls[step], incomplete)
                if "noForm" not in previous:
                    # Check the retry's row quote against the masked view before testing agreement.
                    checked_rows = [{**f, "refs": [checked_ref(r, boxes, redacted={d}, keep_mask=True, views=views)
                                                   for r in f["refs"]]} for f in retained]
                    merged, recovered = workbook.recover_text(layouts[0], checked_rows, previous["form"],
                                                              files[d], boxes[d])
                    raw_by_cell = {f["cell"]: f for f in retained}
                    retained = [raw_by_cell.get(f["cell"], f) for f in merged]
                    recovered_count += len(recovered)
            if quality:
                reviews = workbook.form_reviews(layouts[0], retained, questions, files[d], boxes[d])
        valid &= recovered == form.get("recovered", [])
        valid &= questions_delivered(questions, form.get("questions", []), bundle["flags"], boxes, d, views)
        valid &= reviews_delivered(reviews, form, bundle["flags"], boxes, views)
        internal += len(questions) + len(reviews)
        unresolved += sum(not r["refs"] for r in reviews)
        checked = []
        for field in retained:
            redacted = {d} if sheet else set()
            refs = [checked_ref(r, boxes, redacted=redacted, views=views) for r in field["refs"]]
            # With positional row/column evidence a column must never replace a missing label.
            if sheet or hasattr(check, "checked_list"):
                valid &= bool(refs) and all(bool(r) and r["d"] == d for r in refs)
            kept = [r for r in refs if r]
            answer = field.get("answer") or {}
            items.append({**field, "refs": kept, "answer": {**answer, "refs": [
                v for r in answer.get("refs", [])
                if (v := checked_ref(r, boxes, redacted=redacted, keep_mask=True, views=views))]}})
            checked.append(kept)
            if not kept or kept[0]["d"] != d:
                valid = False
                continue
            label = (d, kept[0]["p"], field["label"].strip())
            labels[label] += 1
            cell = field.get("cell")
            if isinstance(cell, str) and cell.strip():
                valid_cells &= (d, cell) not in destinations and (not sheet or workbook_cell(cell))
                destinations.add((d, cell))
                title = (field.get("section") or "").strip() or "Anbudsformulär"
                positions.append(((*label, title, field["kind"], (field.get("unit") or "").strip(), cell,
                                   json.dumps(kept, sort_keys=True)), (d, cell)))
        if not raw:
            excluded += 1
            why = answers[step].get("noForm")
            valid &= isinstance(why, str) and bool(why.strip()) and form.get("noForm") == why
        elif "noForm" in form:
            valid = False
        valid &= (form["fields"] == len(retained) and form["cells"] == [a.get("cell") for a in retained]
                  and form["sources"] == checked)
    # Check values in the same context the reader saw. Only the supporting occurrence selected
    # by the checker belongs in a locked field, even when it came after another citation.
    visible = {**boxes, **{d: pages for d, (pages, _) in views.items()}}
    expected, info = check.form(items, visible)
    filled = {}
    for section in expected["sections"]:
        for field in section["fields"]:
            if source := field.get("valueSrc"):
                if source["d"] in views:
                    field["valueSrc"] = checked_ref(source, boxes, redacted=views, views=views)
                filled[field["src"]["d"], field.get("cell")] = (field["value"], json.dumps(
                    field["valueSrc"], sort_keys=True))
    for identity, address in positions:
        cells[(*identity, filled.get(address))] += 1
    actual = bundle["anbud"]["sections"]
    count = sum(len(s["fields"]) for s in actual)
    out["form"] = {"fields": count, "distinct_labels_by_page": len(labels), "cells": cells.total(),
                   "candidates_excluded": excluded, "questions": internal,
                   "dropped": measure_number(info["dropped"]), "unmatched_raw": max(0, len(items) - count)}
    if quality:
        out["form"]["unverified_reviews"] = unresolved
    if recovered_count:
        out["form"]["recovered"] = recovered_count
    out["checks"]["form_candidates"] = valid
    out["checks"]["form_delivered"] = (valid and not info["dropped"] and info == report["form"]
                                       and expected["sections"] == actual)
    out["checks"]["form_retained"] = out["checks"]["form_delivered"] and count > 0
    out["checks"]["cell_addresses"] = valid_cells if count == cells.total() > 0 else None
    return labels, cells


def corrected_answers(answers, bundle, report):
    """Derive the two permitted local edits from the original replies, never from their declared corrections."""
    audit = report["integrated"]
    expected, result = {}, dict(answers)
    frame = answers["frame"]
    assigned = Counter(k for p in frame["outline"] for k in p["krav"])
    aside = Counter(r["id"] for r in frame["aside"])
    if assigned & aside:
        key, = assigned & aside
        due = {r["id"]: r for r in bundle["krav"] if r["cat"] in PRICED}
        if (max(assigned.values()) != 1 or max(aside.values()) != 1 or not due.keys() <= (assigned | aside).keys()
                or not due[key]["refs"] or due[key]["status"] != "fraga" or due[key]["posts"]
                or key not in audit["unresolved"] or key not in audit["unmapped"]
                or any(not r["why"].strip() for r in frame["aside"])):
            raise ValueError("unverified conflict")
        result["frame"] = fixed = deepcopy(frame)
        for item in fixed["outline"]:
            if key in item["krav"]:
                item["krav"].remove(key)
                if not item["krav"]:
                    raise ValueError("correction emptied a post")
        fixed["aside"] = [r for r in fixed["aside"] if r["id"] != key]
        expected["frame"] = {"conflict": key}

    for step, answer in answers.items():
        if stage(step) != "posts":
            continue
        for i, p in enumerate(answer["posts"]):
            if "pctOf" not in p or p["unit"] == "%":
                continue
            if (step in expected or p["pctOf"].keys() != {"label"} or "%" in p["unit"] or p.get("outside")
                    or p["lvl"] not in ("A", "B", "R") or not (p["refs"] or p.get("qtyRefs"))
                    or not numeric(p["q"]) or p["q"] <= 0 or p["t"] <= 0):
                raise ValueError("unsafe percentage correction")
            expected[step] = {"unused_pct": p["nr"]}
            result[step] = deepcopy(answer)
            del result[step]["posts"][i]["pctOf"]
    if audit["corrections"] != expected or any(d["item"] in expected for d in report["dropped"]):
        raise ValueError("correction or source inventory mismatch")
    return result
