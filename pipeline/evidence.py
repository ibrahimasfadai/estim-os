"""Numbered page text, checked source references and the response schemas for the integrated reader."""
import math
from copy import deepcopy

from pipeline.check import KINDS, anchored, checked_list, quantity_evidence, unplaced
from pipeline.intake import MASK

CELL_RULES = "I tabeller anges varje cells kolumn med k och värdet med antingen number (tal) eller text (text)."
SOURCE_RULES = """Varje sida har radnummer [1], [2] osv. Använd bara den numrerade texten
eller kopiera en redan kontrollerad källa med samma d, p, line, endLine och q. Ange dokument-id d och sida p.
line är första och endLine sista raden i citatet, samma tal för en rad. q är ett ordagrant sammanhängande
utdrag utan radnumren. Kopiera också alla mellanliggande rader. Ändra aldrig en siffra eller ett läsfel.
Välj det kortaste entydiga citat som visar uppgiften, för ett avtalsvillkor hela meningen. Upprepas texten
på samma rad, ta med mer av texten. Citera varje ställe för sig. Gissa inte en källa.
""" + CELL_RULES


def numbered(text: str) -> str:
    """Number the page's LinesFile entries joined by LF. One printed row can hold several entries."""
    if not text:
        return ""
    # splitlines() would turn a vertical tab inside a box into an extra box.
    return "\n".join(f"[{n}] {t}" for n, t in enumerate(text.replace("\r\n", "\n").split("\n"), 1))


def drawing_source(doc, p, start, end, pages, visible):
    """Only unmasked, exactly placeable whole marks can become internal review links."""
    boxes = pages[p - 1][start - 1:end]
    q = "\n".join(box[4] for box in boxes).strip()
    if MASK in q or len(q.encode()) > 256 or visible[p - 1][start - 1:end] != boxes:
        return None
    ref = {"d": doc, "p": p, "line": start, "endLine": end, "q": q}
    return ref if anchored(ref, pages, keep_mask=True) == (p, q) else None


def _cells(cells) -> dict:
    """Restore Table.rows[].cells without coercing numbers or letting a second value overwrite the first."""
    if isinstance(cells, dict):  # already restored for a later request
        cells = [{"k": k, "text" if isinstance(v, str) else "number": v} for k, v in cells.items()]
    if not isinstance(cells, list):
        raise ValueError("invalid table cells")
    out = {}
    for cell in cells:
        if not isinstance(cell, dict) or not isinstance(k := cell.get("k"), str) or not k or k in out:
            raise ValueError("invalid or duplicate table cell key")
        if set(cell) == {"k", "text"} and isinstance(cell["text"], str):
            out[k] = cell["text"]
        elif (set(cell) == {"k", "number"} and type(cell["number"]) in (int, float)
              and math.isfinite(cell["number"])):
            out[k] = cell["number"]
        else:
            raise ValueError("table cell needs one text or number")
    return out


def _missing(kind, given, checked):
    """Count absent sources separately from the bad ones already reported by the resolver."""
    refs = given.get("refs", [])
    supplied = len(refs) if isinstance(refs, list) else 1
    needed = 0
    if kind in ("krav", "form", "checklist", "flags"):
        needed = 1
        if kind == "flags" and given.get("kind") == "motstrid":
            needed = 2
            kept = checked.get("refs", [])
            supplied -= len(kept) - len({(r["d"], r["p"], r["line"], r["endLine"], r["q"]) for r in kept})
    elif kind == "tallies" and "what" in given and given.get("src") is None:
        needed = 1  # guide alone is not the source of the count
    elif kind in ("posts", "products") and given.get("lvl") in ("B", "R", "SM", "EXT"):
        needed = 0 if kind == "posts" and given.get("qtyRefs") else 1
    elif kind == "tables" and given.get("lvl") in ("B", "R"):
        needed = 1
    return max(0, needed - supplied)


class ChangedCitation(ValueError):
    """Reject the reply while retaining the source failures for its own attempt."""

    def __init__(self, dropped: list[dict]):
        super().__init__("citation differs from the checked source supplied")
        self.dropped = dropped


def resolve(answer: dict, lines: dict, allowed: frozenset[tuple[str, int]], step: str, *,
            reused: frozenset[tuple] = frozenset(), redacted: frozenset[str] = frozenset(),
            selections: dict[int, dict] | None = None,
            quality: bool = False) -> tuple[dict, list[dict]]:
    """Check all new and reused references before another request sees them. Keep the raw answer for replay.
    allowed names only the original pages in this request. Elsewhere only an exact copy of a forwarded source
    is available. A changed copy invalidates the reply for the reader's bounded retry. For redacted documents
    a citation must match the masked text the model saw, even when the quote contains no amount marker.
    """
    dropped = []
    views = {}
    forwarded = {key[:2] for key in reused}
    changed = False

    def source(ref, kind):
        nonlocal changed
        if selections is not None:
            if type(ref) is not int or ref not in selections:
                dropped.append(unplaced(kind, step, ref))
                changed = True
                return None
            ref = selections[ref]
        if isinstance(ref, dict) and isinstance(ref.get("d"), str) and type(ref.get("p")) is int:
            page = (ref["d"], ref["p"])
            if page not in allowed and page in forwarded and (
                    type(ref.get("line")) is not int or type(ref.get("endLine")) is not int
                    or not isinstance(ref.get("q"), str)
                    or (*page, ref["line"], ref["endLine"], ref["q"]) not in reused):
                changed = True
            elif ((page in allowed or page in forwarded)
                  and (found := anchored(ref, lines.get(ref["d"], []), keep_mask=True,
                                         redact=ref["d"] in redacted, views=views))):
                return {"d": ref["d"], "p": ref["p"], "line": ref["line"], "endLine": ref["endLine"], "q": found[1]}
        dropped.append(unplaced(kind, step, ref))
        return None

    def checked(node, kind):
        if isinstance(node, list):
            return [checked(x, kind) for x in node]
        if not isinstance(node, dict):
            return node
        out = {}
        before = len(dropped)
        for key, value in node.items():
            if key in ("refs", "qtyRefs"):
                if not isinstance(value, list):
                    dropped.append(unplaced(kind, step, value))
                    out[key] = []
                else:
                    out[key] = checked_list([source(ref, kind) for ref in value], kind == "form" and "label" in node)
            elif key in ("src", "guide"):
                if value is None:
                    out[key] = None
                elif r := source(value, kind):
                    out[key] = r
            elif key == "cells" and kind == "tables":
                out[key] = _cells(value)
            else:
                out[key] = checked(value, kind)
        if missing := _missing(kind, node, out):
            dropped.extend(unplaced(kind, step, None) for _ in range(missing))
            out.setdefault("refs", [])
        quantity_evidence(kind, node, out)
        if quality and kind == "tallies" and "what" in node and len(dropped) > before:
            # Losing a qualification or a guide cannot strengthen a surviving number.
            out.setdefault("quantityReason", "En källa till antalet kunde inte verifieras.")
        return out

    result = {kind: checked(value, kind) for kind, value in answer.items()}
    if changed:
        raise ChangedCitation(dropped)
    return result, dropped


# Vertex responseSchema supports a fixed set of fields per object. Only ask for the part of ProjectBundle the
# model writes. In particular intake supplies the rest of Doc and check supplies the other Meta and Krav fields.
def _object(*, optional=(), **properties):
    return {"type": "OBJECT", "properties": properties, "required": [k for k in properties if k not in optional]}


def _array(item):
    return {"type": "ARRAY", "items": item}


def _enum(*values):
    return {"type": "STRING", "enum": list(values)}


_TEXT = {"type": "STRING"}
_NUM = {"type": "NUMBER"}
_INT = {"type": "INTEGER"}
_USE = _enum("background", "price", "option", "other", "open")
_BOOL = {"type": "BOOLEAN"}
_QUANTITY = {**_NUM, "nullable": True}
_STRINGS = _array(_TEXT)
_REF = _object(d=_TEXT, p=_INT, line=_INT, endLine=_INT, q=_TEXT)
_REFS = _array(_REF)
_SOURCE = {**_REF, "nullable": True}
_LEVEL = _enum("B", "R", "A", "SM", "SP", "EXT")
_TALLIES = _array(_object(what=_TEXT, n=_QUANTITY, how=_TEXT, src=_SOURCE, refs=_REFS, posts=_STRINGS, guide=_SOURCE))
_CATEGORY = _enum("arbete", "material", "villkor", "huvudentreprenör", "annans", "produktdata", "ritningsnot")
_DOC = _object(id=_TEXT, name=_TEXT, short=_TEXT, group=_TEXT, type=_TEXT, relevant=_BOOL,
               pages=_array(_object(p=_INT, summary=_TEXT)), optional=("sheet",),
               sheet=_object(code=_TEXT, title=_TEXT, scale=_TEXT, size=_TEXT, optional=("scale", "size")))
_EXTRACT = _object(krav=_array(_object(text=_TEXT, cat=_CATEGORY, refs=_REFS)),
                   sidor=_array(_object(d=_TEXT, p=_INT, bild=_BOOL, summary=_TEXT, form=_BOOL)),
                   docs=_array(_DOC), tallies=_TALLIES)


def _fast_extract(*, drawing: bool) -> dict:
    # One direct set of quotes can support several distinct obligations. A drawing asks for a decision
    # about guidance on every count. Keep the full source schema even for a single line or a short label.
    return _object(
        krav=_array(_object(refs=_REFS, text=_TEXT, cat=_CATEGORY, optional=("also",),
                            also=_array(_object(text=_TEXT, cat=_CATEGORY)))),
        sidor=_EXTRACT["properties"]["sidor"],
        docs=_array(_object(optional=("sheet",), **{k: v for k, v in _DOC["properties"].items() if k != "pages"})),
        tallies=_array(_object(what=_TEXT, n=_QUANTITY, how=_TEXT, src=_SOURCE, refs=_REFS, guide=_SOURCE,
                               optional=() if drawing else ("guide",))),
    )


_FIELD = _object(section=_TEXT, label=_TEXT, kind=_enum(*KINDS), unit=_TEXT, refs=_REFS,
                 answer={**_object(value=_TEXT, refs=_REFS), "nullable": True}, cell=_TEXT, optional=("cell",))

# Dynamic maps are expressed as lists. resolve restores the cells. The reader indexes the pages by section.
_CELL = _object(k=_TEXT, text=_TEXT, number=_NUM, optional=("text", "number"))
_TABLE = _object(id=_TEXT, title=_TEXT, note=_TEXT, optional=("note",),
                 cols=_array(_object(k=_TEXT, label=_TEXT, num=_BOOL, w=_NUM, optional=("num", "w"))),
                 rows=_array(_object(id=_TEXT, cells=_array(_CELL), lvl=_LEVEL, refs=_REFS, posts=_STRINGS)))
_PAGES = _array(_object(d=_TEXT, p=_array(_INT)))
_FRAME = _object(
    meta=_object(name=_TEXT, client=_TEXT, kind=_TEXT, place=_TEXT, deadline=_TEXT, contract=_TEXT, role=_TEXT,
                 kpi=_object(label=_TEXT, count=_NUM), optional=("place",)),
    overview=_object(scopeIn=_STRINGS, scopeOut=_STRINGS, lead=_TEXT),
    sections=_array(_object(k=_TEXT, name=_TEXT, scope=_TEXT, group=_TEXT, optional=("scope", "group"))),
    tables=_array(_TABLE), crew=_object(mont=_NUM, hoursPerWeek=_NUM),
    fill=_array(_object(k=_TEXT, label=_TEXT, value=_TEXT, src=_REF, srcLabel=_TEXT, optional=("src", "srcLabel"))),
    outline=_array(_object(nr=_TEXT, sec=_TEXT, name=_TEXT, krav=_STRINGS)),
    aside=_array(_object(id=_TEXT, why=_TEXT)),
    pages=_object(all=_PAGES, sections=_array(_object(k=_TEXT, pages=_PAGES))),
)

_POST = _object(
    nr=_TEXT, sec=_TEXT, name=_TEXT, q=_QUANTITY, unit=_TEXT, t=_NUM, lvl=_LEVEL, refs=_REFS, qtyRefs=_REFS,
    norm=_object(code=_TEXT, label=_TEXT, h=_NUM), add=_object(h=_NUM, label=_TEXT), basis=_TEXT, ingar=_TEXT,
    note=_TEXT, estimate=_object(q=_NUM, lo=_NUM, hi=_NUM, basis=_TEXT),
    pctOf=_object(secs=_STRINGS, posts=_STRINGS, label=_TEXT, optional=("secs", "posts")),
    editableRate=_BOOL, outside=_BOOL, option=_TEXT, noDrawing=_BOOL, krav=_STRINGS,
    optional=("qtyRefs", "norm", "add", "basis", "ingar", "note", "estimate", "pctOf", "editableRate",
              "outside", "option", "noDrawing"),
)
_PRODUCTS = _array(_object(id=_TEXT, code=_TEXT, name=_TEXT, maker=_TEXT, data=_TEXT, enr=_TEXT, q=_QUANTITY,
                           unit=_TEXT, lvl=_enum("B", "R", "A", "SM"), refs=_REFS, posts=_STRINGS,
                           optional=("maker", "data", "enr")))
_FLAGS = _array(_object(id=_TEXT, kind=_enum("saknas", "motstrid", "notering"), title=_TEXT, desc=_TEXT,
                        refs=_REFS, posts=_STRINGS))
_CHECKLIST = _array(_object(id=_TEXT, label=_TEXT, state=_enum("med", "saknas", "ingarej", "utanfor"),
                            posts=_STRINGS, note=_TEXT, refs=_REFS, optional=("note",)))
_SCHEMAS = {
    "extract": _EXTRACT,
    "extract_fast": _fast_extract(drawing=False),
    "drawing": _fast_extract(drawing=True),
    "form": _object(form=_array(_FIELD), noForm=_TEXT, optional=("noForm",)),
    "frame": _FRAME,
    "posts": _object(posts=_array(_POST), products=_PRODUCTS, tallies=_TALLIES),
    "review": _object(flags=_FLAGS, checklist=_CHECKLIST),
    "reconcile": _object(flags=_FLAGS, checklist=_CHECKLIST, products=_PRODUCTS, tallies=_TALLIES),
}


def schema(key: str, *, quality: bool = False, legacy_frame: bool = False) -> dict:
    """Fresh generationConfig.responseSchema for one kind of integrated request."""
    spec = deepcopy(_SCHEMAS[key])
    if quality and key in ("extract_fast", "drawing"):
        # A nearby obligation can need a different occurrence even if the parent quote resolves.
        del spec["properties"]["krav"]["items"]["properties"]["also"]
    if quality and key == "frame":
        spec["properties"]["tallyPlan"] = _array(_object(
            indices=_array(_INT), posts=_STRINGS, why=_TEXT, referenceOnly=_TEXT, use=_USE,
            optional=("referenceOnly", "use")))
        if not legacy_frame:
            table = spec["properties"]["tables"]["items"]["properties"]
            table["rows"]["items"]["properties"]["refs"] = _array(_INT)
            spec["properties"]["fill"]["items"]["properties"]["src"] = _INT
    if quality and key == "review":
        spec["properties"]["tallyReview"] = _array(_object(indices=_array(_INT), referenceOnly=_TEXT, why=_TEXT,
                                                           use=_USE, optional=("use",)))
    if quality and key == "posts":
        spec["properties"]["tallies"]["items"]["properties"]["part"] = _object(
            index=_INT, role=_enum("add", "check", "other", "open"), action=_TEXT, item=_TEXT,
            spec=_TEXT, unit=_TEXT, location=_TEXT)
        product = spec["properties"]["products"]["items"]
        product["properties"]["materialIds"] = _array(_TEXT)
        product["required"].append("materialIds")
        product["properties"]["estimate"] = deepcopy(_POST["properties"]["estimate"])
    return spec
