"""Opt-in development reader. Checked groups feed the preview and advice while other groups are still reading."""
import json
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from contextlib import nullcontext
from itertools import batched, count, islice

from pipeline import closing, decisions, evidence, load, measurements, preview, routing, step_events, workbook
from pipeline.check import PRICED, workbook_boxes
from pipeline.intake import quality_labels, whole_cells
from pipeline.operations import Operations, Pending, Split, citations, masked, part, planner_refs, require, split_record
from pipeline.read import (
    BATCH,
    CALCULATED,
    EXPERIMENT,
    FAST_MODEL,
    FAST_OUT,
    FORM_KINDS,
    FORM_SCOPE,
    FRAME,
    LIST,
    LIST_PAGES,
    POSTS,
    SOME,
    TALLY,
    TASK,
    WHOLE,
    Batch,
    Page,
    Reader,
    Stop,
    batches,
    named,
    pages_of,
    quoted,
    tender_lines,
)

# An image can reserve a full input window. All generation, including long forms, shares this one pool.
CONCURRENT = 4
FAST_CONCURRENT = 8
RULES = ("Du är en erfaren svensk elkalkylator. Svara på svenska med ett JSON-objekt enligt svarsschemat. "
         "Använd inte kolon i egna id eller postnummer.\n"
         + TASK.split("\n\n", 1)[1].replace(" (inom en rad)", ""))
EXTRACT = (BATCH[1][BATCH[1].index("krav är"):].replace(" (inom en rad)", "") +
           """
Håll olika platser, mängder, ansvar, leveranser och arbeten isär. Bevara alla källställen.
I sidor anges även summary (kort sammanfattning) och form (true om sidan ingår i en blankett att besvara).
docs har ett objekt per dokument här. Ange id, namn, kortnamn, grupp, typ, relevans, ritningsuppgifter för
ritningar och pages med p och summary för varje visad sida, inga andra. Läs bilderna och tabellerna också.
Skriv ritningarnas och tabellernas antal separat i tallies med källorna, vad och hur du räknat, posts tom.
src anger just antalet i text, annars null. guide citerar att ritningen endast vägleder, annars null.""")
FORM = FORM_SCOPE + """Ange section som rubriken över fältet, label som ledtexten och unit som enheten som står
vid fältet eller en tom sträng om enhet saknas. Citera ledtexten i refs. När en tabellrad har flera svarsrutor
är label "radens ledtext – kolumnens ledtext". Ge två separata citat i refs, först radens ledtext och sedan
kolumnens ledtext. Välj rätt förekomst med radnumren även när samma ledtext återkommer.
Varje citat har d, p, line, endLine och q enligt källreglerna. Kopiera q ur den numrerade texten utan radnummer.
Sätt answer till null eller ange value och refs med citat ur underlaget som visar just det svaret.
Om dokumentet inte har några svarsfält, ange form som [] och förklara varför i noForm. Annars utelämna noForm.
Välj kind enligt följande.
""" + FORM_KINDS
WORKBOOK = """
ARBETSBOK visar bladens fysiska layout. Läs hela blanketten. Ange ett fält för varje efterfrågad inmatning,
även villkorade och förifyllda svar, upprepningar och enstaka rutor utanför tabellen. Uteslut beräknade, fasta
och dolda celler. En fristående kryssruta utan cellkoppling är en öppen fråga, inte ett textfält.
På varje blad grupperar editable skrivbara celler efter stil och innehållstyp. I cells skiljs adresserna åt
med mellanslag. Den numrerade sidtexten visar varje textdel på en egen rad, även när flera celler hör till
samma rad i Excel. En tom cell kan därför finnas i layouten utan att stå i sidtexten. Skrivbara celler kan
vara mellanrum eller rubriker. Använd ledtexter och layout för att avgöra vilka som ska besvaras. En kontrolls
läge är ingen svarsruta. Läs alla blad i ordning. Utgå från bladets index, aldrig numret på den utskrivna sidan.
cell är svarsrutans adress, med bladets ordningsnummer från 1 (räkna även dolda blad), ! och Excel-adressen
med versaler, till exempel 2!C7. Ange den en gång. Citera ledtexten eller rad- och kolumnrubriken i refs
från den numrerade texten, även när svarsrutan är tom och ligger i en annan cell."""
OUTLINE = FRAME[1].replace('{"all": [...], "sections": {sektionens k: [...]}}',
                           '{"all": [...], "sections": [{"k": sektionens k, "pages": [...]}]}')
PLAN_RULES = """
RÅD är förslag, aldrig beslut. Bedöm varje åtagande utifrån källorna, även vid oenighet om pris eller dubbletter.
Behåll alla id. Gruppera bara samma åtagande i samma omfattning. Lägg varje id i högst en post eller i aside.
I tabellen shared använder du kolumnnycklarna what, value (tal), unit och basis. För antaganden anger du även lo
och hi som tal. Koppla varje rad till posterna som använder den via posts. Ange ett eget id per rad.
Skriv sektionerna i beräkningsordning. Procentsatser får bara bygga på föregående poster och sektioner.
Ange pages.sections en gång för varje sektion, även när dess lista är tom."""
PLAN = OUTLINE + """
locations i KRAV visar var källorna finns. Hämta ordagranna citat från de numrerade sidorna.""" + PLAN_RULES
COPY_SOURCES = """Kopiera endast kontrollerade källor från KRAV och ANTAL.
Behåll d, p, line, endLine och q exakt."""
SELECT_SOURCES = """Ange i tabellradens refs en lista av heltal och i fill.src ett heltal.
Välj bara cite från källorna i KRAV och ANTAL som styrker just uppgiften. Skriv inte om citaten.
field och rowContext ger bara sammanhang. Använd aldrig radnummer eller ANTAL-index som cite."""
FAST_PLAN = OUTLINE.split(" Under sections står", 1)[0] + f"""
Skriv en kort men fullständig ram. Håll namn och förklaringar korta. Ta med alla arbeten och material.
Skriv bara id som behövs för kopplingen. Upprepa inte oprissatta informationsrader i aside.
Du får inga originalsidor här. {COPY_SOURCES} Sammanfattningarna i SIDOR hjälper dig att välja sidor men är inga citat.
Ange i pages.sections endast de extra sidor varje sektion behöver. Alla sidor som sektionens krav citerar
följer redan med, liksom de som citeras av tabellrader kopplade till dess poster. Ange därför alltid vilka
poster som använder respektive tabellrad. Sätt pages.all till [] om ingen extra sida är nödvändig för precis
varje sektion. Begränsa annars pages.all till just de sidorna. Undvik att upprepa sidnummer.""" + PLAN_RULES
SECTION = (POSTS[1].replace('{{"posts": [...]}}', "posts, products och tallies") + """
Skriv inköpslistan i products för enbart dina poster, en rad per artikel, med antal, enhet, unikt id och postnummer.
Arbete är ingen artikel. Ange enr endast när en citerad rad skriver artikelns E-nummer.
Skriv alltid krav på varje post, exakt samma id som i outline, även [] för en allmän post. Ange pctOf enbart när
unit är %. Ange då q null och t som andel av 1 och utelämna estimate. Använd A för uppskattningar med mängd och
SM med q null vid saknad mängd. Använd inte SP. Ange optioner med outside true. Om en post använder en rad i
shared, skriv enbart radens exakta id i basis och förklara eventuella omräkningar i note. Ge egna antagna mängder
ett intervall och en grund i estimate. Motivera antagna procentsatser i basis och nolltid eller nollmängd i note.
Koppla en gemensam inköpsrad till alla poster den täcker. Skriv antalen i tallies för dina poster. När du använder
ett antal från RAM oförändrat, behåll what, n, src, refs och guide och ange vilka poster som använder det.
""" + TALLY[1].split("bygger på. ", 1)[1].replace(" (inom en rad)", ""))
LEGACY_PURCHASES = (
    "\nAnge i materialIds på varje inköpsrad exakt vilka materialkrav i radens poster som den täcker, annars []."
    "\nHåll isär eget inköp, montage och det som någon annan levererar. "
    "Dela upp på typ när mängder eller ansvar skiljer sig.")
PURCHASES = """
Bedöm eget montage och egen leverans var för sig (ja, nej eller oklart). Redovisa båda i postens note vid delat
eller oklart ansvar. Ett montagekrav eller antal styrker inte ett inköp. Ta bara med egna inköp i products.
eligibleMaterialIds i RAM visar valbara materialkrav per postnummer. Välj bara id från inköpsradens egna poster
som just artikeln täcker. Ange varje id en gång i materialIds. Kopiera en exakt ref per valt krav till artikelns
refs. Välj en källa som skiljer kravet från andra materialkrav. En gemensam rubrik räcker inte.
Ange materialIds som [] om inget krav styrks. Dela upp artiklarna efter typ, mängd och ansvar."""
REVIEW = """Granska avtalsvillkoren, riskerna, det som saknas och det som går isär mot ramen och de kontrollerade
kraven. Sektionerna räknas parallellt. Skriv flags och checklist. Hänvisa bara till nummer i outline.
Ange två separata källställen vid motstrid. Ange med i checklistan bara när du kan hänvisa till en post."""
CONTEXT = """
field och rowContext ger bara sammanhang. Som källor från dem får du endast kopiera ursprungliga src, refs och guide."""
RECONCILE = """Granska varje post i KONFLIKTER mot KALKYL. Svara med exakt en flagga i flags per konflikt.
Kopiera konfliktens id, hela posts och hela refs oförändrade till flaggan. Skriv en tydlig title och motivera
bedömningen för just denna konflikt i desc. Förklara vad som behöver kontrolleras om du är osäker. Använd notering
vid möjlig dubbelräkning eller osäkerhet, motstrid bara vid två skilda källor som motsäger varandra. Lämna checklist,
products och tallies tomma. Ändra eller slå inte ihop poster."""


def groups(data: dict) -> list[Batch]:
    """Pack only one-page documents across file boundaries. Longer documents keep the original near-equal split."""
    singles = {f["id"] for f in data["files"] if "id" in f and len(f.get("pages") or []) == 1}
    parts = batches(data)
    packed = batched((g[0] for g in parts if g[0][0] in singles), LIST_PAGES)
    return [g for g in parts if g[0][0] not in singles] + list(packed)


def numbered_intake(data: dict, lines: dict, mask: bool, *, quality: bool = False) -> dict:
    """One line number per displayed box, including separate cells on the same spreadsheet row."""
    def page(boxes: list, p: dict) -> dict:
        text = "\n".join(b[4] for b in boxes[p["p"] - 1])
        out = {**p, "text": evidence.numbered(text)}
        if quality and f["kind"] == "pdf" and p.get("labels"):
            out["labels"] = quality_labels(p, boxes[p["p"] - 1], p["labels"])
        out.pop("private_numbers", None)
        out.pop("whole_cells", None)
        # A duplicate is still an input page. Show its text and image, with the original explicitly identified.
        if original := out.pop("duplicate_of", None):
            out["text"] = f"(samma innehåll som {original})\n" + out["text"]
            d, _, n = original.rpartition(" p")
            out["original"] = (d, int(n))
        return out

    files = []
    for f in data["files"]:
        original = workbook.indexed_lines(f, lines.get(f.get("id"), []))
        visible = workbook_boxes(original) if mask or f["kind"] == "xlsx" else original
        files.append({**f, "name": masked(f["name"]), "pages": [page(visible, p) for p in f.get("pages") or []]})
    return {**data, "files": files}


def ids(items, field: str = "id") -> set[str]:
    keys = [x[field] for x in items]
    require(all(k.strip() for k in keys) and len(set(keys)) == len(keys), f"missing or repeated {field}")
    if field in ("nr", "id"):
        # The app encodes source selections as kind:id or row:table:id.
        require(all(":" not in k for k in keys), f"reserved source separator in {field}")
    return set(keys)


def links(values: list, allowed: set) -> None:
    require(len(values) == len(set(values)) and set(values) <= allowed, "repeated or unknown link")


def local_correction(task: str, answer: dict, rows: list) -> dict | None:
    """Identify a single conflict or a stray label. The full validator still decides whether the result is usable."""
    if task == "frame":
        assigned = [k for post in answer["outline"] for k in post["krav"]]
        aside = [row["id"] for row in answer["aside"]]
        conflicts = set(assigned).intersection(aside)
        if len(conflicts) != 1 or len(set(aside)) != len(aside):
            return None
        key, = conflicts
        priced = {r["id"]: r for r in rows if r["cat"] in PRICED}
        if (key in priced and priced[key]["refs"] and priced.keys() <= set(assigned).union(aside)
                and all(a["why"].strip() for a in answer["aside"])
                and all(p["krav"] != [key] and p["krav"].count(key) < 2 for p in answer["outline"])):
            return {"conflict": key}
    elif task == "posts":
        candidates = [p for p in answer["posts"] if p["unit"] != "%" and "pctOf" in p]
        if len(candidates) == 1:
            p = candidates[0]
            if (set(p["pctOf"]) == {"label"} and "%" not in p["unit"] and p["lvl"] in ("B", "R", "A")
                    and not p.get("outside") and (p["q"] or 0) > 0 and p["t"] > 0 and (p["refs"] or p.get("qtyRefs"))):
                return {"unused_pct": p["nr"]}
    return None


def apply_correction(answer: dict, correction: dict) -> None:
    """Edit a resolved copy only. Neither side of a disputed disposition has precedence."""
    if key := correction.get("conflict"):
        for post in answer["outline"]:
            if key in post["krav"]:
                post["krav"].remove(key)
        answer["aside"] = [row for row in answer["aside"] if row["id"] != key]
    else:
        for post in answer["posts"]:
            if post["nr"] == correction["unused_pct"]:
                del post["pctOf"]


def align_sections(frame: dict) -> dict:
    """Name each section as its posts are numbered where only leading zeros differ, as 01 beside 1.1."""
    names = {o["sec"]: number for o in frame["outline"]
             if (number := o["nr"].partition(".")[0]) != o["sec"] and number.lstrip("0") == o["sec"].lstrip("0")}
    for rows, field in ((frame["sections"], "k"), (frame["pages"]["sections"], "k"), (frame["outline"], "sec")):
        for row in rows:
            row[field] = names.get(row[field], row[field])
    return names


def drop_links(answer: dict, frame: dict, material_ids: set[str]) -> dict:
    """Take off each link of a purchase that names no sourced material requirement of its own posts."""
    planned = {o["nr"]: o["krav"] for o in frame["outline"]}
    dropped = {}
    for item in answer["products"]:
        allowed = material_ids & {k for nr in item["posts"] for k in planned.get(nr, [])}
        if wrong := [k for k in item["materialIds"] if k not in allowed]:
            item["materialIds"] = [k for k in item["materialIds"] if k in allowed]
            dropped[item["id"]] = wrong
    return dropped


def _correct(task: str, answer: dict, rows: list, **repaired: dict) -> dict | None:
    if change := local_correction(task, answer, rows):
        apply_correction(answer, change)
    return {k: v for k, v in (repaired | (change or {})).items() if v} or None


def check_group(answer: dict, batch: Batch) -> None:
    pages = answer["sidor"]
    require(Counter((s["d"], s["p"]) for s in pages) == Counter(batch), "mismatched page dispositions")
    # The request names each file that could not be read, so the model may list it. The result names it from intake.
    own = {d for d, _ in batch}
    answer["docs"] = [d for d in answer["docs"] if d["id"] in own or d["pages"]]
    require(ids(answer["docs"]) == own, "mismatched documents")
    summaries = [(d["id"], p) for d in answer["docs"] for p in d["pages"]]
    require(Counter((d, p["p"]) for d, p in summaries) == Counter(batch), "mismatched summaries")
    require(all(p["summary"].strip() for _, p in summaries) and all(p["summary"].strip() for p in pages),
            "missing page summary")
    for row in answer["krav"]:
        text = row["text"]
        require(text.strip(), "blank requirement")
        row["text"] = masked(text)
        require(max(len(text.encode()), len(row["text"].encode())) <= decisions.MAX_EMBED_BYTES,
                "demand exceeds the embedding input limit")
        # A single pair must fit even if both rows are this large, including escaped evidence and question.
        context = json.dumps({"text": row["text"], "refs": row["refs"]}, ensure_ascii=False, separators=(",", ":"))
        require(2 * len(json.dumps(context).encode()) + 1024 <= decisions.MAX_BYTES,
                "demand evidence exceeds the decision input limit")
    require(all(not t["posts"] for t in answer["tallies"]), "premature post links")


def check_frame(frame: dict, rows: list, every: frozenset[Page]) -> None:
    sections = ids(frame["sections"], "k")
    require(all(len(k) < 100 and not k.lower().endswith(".incomplete") and masked(k) == k
                and all(c.isascii() and (c.isalnum() or c in ".-_") for c in k)
                for k in sections) and len({k.lower() for k in sections}) == len(sections), "invalid section key")
    outline, pages = frame["outline"], frame["pages"]
    numbers = ids(outline, "nr")
    require(numbers and sections == {o["sec"] for o in outline}, "empty or mismatched outline")
    require(all(o["nr"].startswith(o["sec"] + ".") for o in outline), "wrong post section")
    require(ids(pages["sections"], "k") == sections, "missing or unknown section scope")
    pages["sections"] = {x["k"]: x["pages"] for x in pages["sections"]}
    for scope in (pages["all"], *pages["sections"].values()):
        links([(p["d"], n) for p in scope for n in p["p"]], set(every))
    # A requirement can hold for several posts. closing.finalize tells the estimator that it may be counted twice.
    known, aside = ids(rows), [row["id"] for row in frame["aside"]]
    for o in outline:
        links(o["krav"], known)
    assigned = {key for o in outline for key in o["krav"]}
    links(aside, known - assigned)
    require(all(item["why"].strip() for item in frame["aside"]), "missing disposition")
    require(assigned or not any(row["cat"] in PRICED and row["id"] not in aside for row in rows),
            "outline omitted all priced requirements")
    require("counts" not in ids(frame["tables"]), "reserved table ID")
    for table in frame["tables"]:
        keys = ids(table["cols"], "k")
        ids(table["rows"])
        for row in table["rows"]:
            require(row["cells"].keys() <= keys, "unknown table column")
            links(row["posts"], numbers)
    ids(frame["fill"], "k")


def check_links(answer: dict, numbers: set[str]) -> None:
    for collection, items in answer.items():
        if collection == "posts":
            continue
        if collection != "tallies":
            ids(items)
        for item in items:
            links(item["posts"], numbers)
            if collection == "products" or item.get("state") == "med":
                require(item["posts"], "missing post link")
            if collection in ("products", "tallies"):
                q = item.get("q", item.get("n"))
                require(q is None or q >= 0, "negative quantity")
                if collection == "products":
                    require((q is None) == (item["lvl"] == "SM"), "missing product quantity must be marked SM")


def check_section(answer: dict, frame: dict, key: str, *, material_ids: set[str] | None = None) -> None:
    outline = [o for o in frame["outline"] if o["sec"] == key]
    expected = {o["nr"]: o for o in outline}
    require(ids(answer["posts"], "nr") == expected.keys(), "missing or extra post")
    check_links(answer, set(expected))
    order = [s["k"] for s in frame["sections"]]
    earlier = set(order[:order.index(key)])
    posts = {p["nr"]: p for p in answer["posts"]}
    answer["posts"] = [posts[n] for n in expected]
    # Percentages are worked out last, in the plan's order. One that stands first in a section of only percentages has
    # no base in it, and which posts of a later section are percentages is not known here.
    prior = ({o["nr"] for o in frame["outline"] if o["sec"] in earlier}
             | {n for n in expected if posts[n]["unit"] != "%"})
    for post in answer["posts"]:
        item = expected[post["nr"]]
        require(post["sec"] == key and post["name"] == item["name"], "mismatched post")
        q = post["q"]
        require(post["t"] >= 0 and (q is None or q >= 0) and post["unit"].strip(), "invalid quantity or time")
        if post["unit"] == "%":
            base = post.get("pctOf") or {}
            secs, named_posts = base.get("secs", []), base.get("posts", [])
            require(secs or named_posts, "missing percentage base")
            links(secs, set(order) if prior & expected.keys() else set(order) - {key})
            links(named_posts, prior)
            require(not any(o["sec"] in secs and o["nr"] in named_posts for o in frame["outline"]),
                    "double-counted percentage base")
        else:
            require((q is None) == (post["lvl"] == "SM"), "missing quantity must be marked SM")
        if post.get("option"):
            require(post.get("outside"), "option included in total")
        if estimate := post.get("estimate"):
            require(0 <= estimate["lo"] <= estimate["q"] <= estimate["hi"] and estimate["q"] == q,
                    "invalid estimate range")
        prior.add(post["nr"])
    closing.validate_section(answer, frame, key, material_ids=material_ids)


def extract(ops: Operations, index: int, batch: Batch, settings: dict, branch: str = "", offset: int = 1) -> list:
    step = f"list-{index}{branch}"
    task, instruction = "extract", EXTRACT
    extra, reused, ref = [], frozenset(), None
    table, marks = [], []
    if settings.get("fast"):
        from pipeline import fast_extract
        task = fast_extract.task(batch, ops.reader.intake)
        quality = settings.get("quality") is True
        current = quality
        reader = ops.reader
        if quality and (reader.stored or reader.only not in (None, step)):
            # A stored list, including its split parents, keeps the original instructions and quote rules.
            if step in reader.found:
                current = fast_extract.copied_markers(load(reader.found[step])["request"])
            elif (marker := reader.run / "splits" / f"{step}.json").is_file():
                current = fast_extract.copied_markers(split_record(reader.run, step, load(marker))["request"])
        instruction = fast_extract.instruction(task, EXTRACT, quality=quality)
        if quality and task == "drawing":
            instruction += fast_extract.drawing_hint(batch, ops.reader.intake, ops.lines, current=current, marks=marks)
        elif quality and (table := fast_extract.table_rows(batch, ops.reader.intake, ops.lines)):
            instruction += fast_extract.row_hint(table)
        if quality and (ref := fast_extract.page_break(batch, ops.reader.intake, ops.lines)):
            edge = {"refs": [ref]}
            extra, reused = [part("SIDBYTE", edge)], citations(edge)
            instruction += fast_extract.PAGE_BREAK
        if current:
            instruction += fast_extract.STATE_CHANGES + fast_extract.LINE_MARKERS

    def verify(answer):
        check_group(answer, batch)
        if ref:
            require(reused.isdisjoint(citations(answer["tallies"])), "page break used for a count")
            for row in answer["krav"]:
                if ref in row["refs"]:
                    require(row["refs"].count(ref) == 1, "repeated page break")
                    require(any((r["d"], r["p"]) == batch[0] for r in row["refs"]),
                            "page break lacks a continuation on the first page")

    try:
        answer = ops.generate(16 * index + offset, step, task, RULES + SOME,
                              f"Läs endast {named(batch)}. " + instruction, frozenset(batch), extra, (),
                              verify, reused=reused, table=table, thinking=settings["extract_thinking"],
                              limit=LIST["max_out"], split=len(batch) > 1)
        if marks:
            reviews = fast_extract.drawing_reviews(marks, answer, ops.lines)
            with ops.reader.lock:
                ops.drawing_reviews.update(reviews)
        return [(step, answer)]
    except Split:
        middle = len(batch) // 2
        if (target := ops.reader.only) and target.startswith("list-"):
            if target.startswith(step + "-a"):
                return extract(ops, index, batch[:middle], settings, branch + "-a", offset * 2)
            if target.startswith(step + "-b"):
                return extract(ops, index, batch[middle:], settings, branch + "-b", offset * 2 + 1)
            return []
        return (extract(ops, index, batch[:middle], settings, branch + "-a", offset * 2)
                + extract(ops, index, batch[middle:], settings, branch + "-b", offset * 2 + 1))


def form_layout(ops: Operations, doc: str, step: str) -> dict:
    reader = ops.reader
    if not (file := ops.workbooks.get(doc)):
        return {}
    if reader.stored or ((reader.plan or reader.only not in (None, step)) and step in reader.found):
        if step not in reader.found:
            raise Stop("record", f"{step}: missing workbook record")
        parts = load(reader.found[step])["request"]["contents"][0]["parts"]
        layouts = [p["text"].partition("\n")[2] for p in parts if p.get("text", "").startswith("ARBETSBOK\n")]
        require(len(layouts) == 1, "missing or repeated workbook layout")
        layout = json.loads(layouts[0])
    else:
        try:
            # The helper verifies the hash of the same bytes it reads, before interpreting the workbook.
            layout = workbook.form_layout(file)
        except OSError as error:
            raise Stop("record", f"{step}: cannot read the workbook from intake") from error
    require(isinstance(layout, dict) and layout, "missing workbook layout")
    return layout


def form(ops: Operations, doc: str, index: int, take: tuple, limit: int, layout: dict) -> dict:
    pages = frozenset(p for p in ops.reader.pages if p[0] == doc)

    def verify(answer):
        require(("noForm" not in answer) if answer["form"] else answer.get("noForm", "").strip(),
                "a rejected form needs a reason and no fields")
        cells = [f["cell"] for f in answer["form"] if f.get("cell")]
        require(len(cells) == len(set(cells)), "duplicate form address")
        require(all(f["label"].strip() for f in answer["form"]), "blank form label")
        if layout:
            pages = ops.lines[doc]
            origins = []
            if any("cell" not in f for f in answer["form"]):
                origins = whole_cells(ops.workbooks[doc], pages)
                pages = workbook_boxes(pages)
            fields, questions = workbook.split_fields(layout, answer["form"], doc, pages, origins)
            if questions:
                answer.update(form=fields, questions=questions)

    instruction = FORM + (WORKBOOK if layout else
                          " Läs hela dokumentet i ordning. Ange cell som unik adress med sida eller blad, rad, "
                          "kolumn och förekomst för varje fält, även vid upprepningar.")
    extra = [part("ARBETSBOK", layout)] if layout else []
    response = ops.generate(4_000_000 + index, f"form-{index}", "form", RULES + SOME, instruction, pages, extra,
                            take, verify, limit=limit)
    prior = response.pop("prior_form", None)
    if layout and prior and "noForm" not in prior and not response.get("questions"):
        response["form"], response["recovered"] = workbook.recover_text(
            layout, response["form"], prior["form"], ops.workbooks[doc], ops.lines[doc])
    return response


def checkbox_flag(question: dict) -> dict:
    return {"id": question["flag"], "kind": "notering", "internal": True, "posts": [], "refs": question["refs"],
            "title": f"Ska rutan ”{question['label']}” markeras?",
            "desc": f"Blad {question['sheet']}. Kryssrutan saknar cellkoppling."}


def form_review_flag(review: dict) -> dict:
    place = f"Blad {review['sheet']}, {review['anchor']}."
    label = review.get("label")
    if review["kind"] == "checkbox":
        title = f"Ska rutan ”{label}” markeras?" if label else "Kontrollera kryssrutan i arbetsboken"
        detail = "Kryssrutan saknar cellkoppling."
    else:
        title = f"Ska det dolda fältet vid ”{label}” fyllas i?" if label else "Kontrollera den dolda cellen"
        detail = "Cellen är olåst och har samma format som synliga svarsfält. Kontrollera om den ska användas."
    if not label:
        detail += " Ledtexten kunde inte fastställas."
    return {"id": review["flag"], "kind": "notering", "internal": True, "posts": [], "refs": review["refs"],
            "title": title, "desc": f"{place} {detail}"}


def uncounted(post: dict) -> dict:
    """A post estim could not count. It stands outside the total, and it alone has no unit, which is its mark."""
    out = {"refs": [], **post, "q": None, "unit": "", "t": 0, "lvl": "EXT"}
    out.pop("pctOf", None)
    out.pop("basis", None)
    return out


def without_low_rates(posts: list) -> list:
    """A percentage of a post estim could not count would be too low, so it is not counted either. An option gives no
    hours to a percentage."""
    out, lost = {p["nr"]: p for p in posts}, []
    for post in sorted(posts, key=lambda p: p["unit"] == "%"):
        base = post.get("pctOf") or {}
        if post["lvl"] != "EXT" and any(
                p["nr"] in base.get("posts", []) or p["sec"] in base.get("secs", []) for p in lost):
            post = uncounted(post)
        if not post["unit"] and not post.get("outside"):
            lost.append(post)
        out[post["nr"]] = post
    return list(out.values())


def sections(ops: Operations, pool: ThreadPoolExecutor, frame: dict, rows: list, lists: tuple, tallies: list,
             routes: dict | None = None) -> dict:
    if not frame["outline"]:
        return {"krav": rows, **frame, **{k: [] for k in ("posts", "tallies", "products", "flags", "checklist")}}
    pages = frame["pages"]
    originals = {(f["id"], p["p"]): p["original"] for f in ops.reader.intake["files"] for p in f["pages"]
                 if "original" in p}
    common = pages_of(pages["all"])
    table_rows = [row for table in frame["tables"] for row in table["rows"]]
    takes = (*lists, "frame")
    numbers = ids(frame["outline"], "nr")
    context = {"krav": rows, **frame}

    def review():
        def verify(answer):
            check_links({k: v for k, v in answer.items() if k != "tallyReview"}, numbers)
            closing.validate_contradictions(answer["flags"], ops.lines)

        shown, instruction = context, REVIEW
        if routes is not None:
            instruction += CONTEXT
        if routes is not None and (pending := measurements.review_inputs(routes, tallies)):
            shown = dict(context, unassigned=pending)
            instruction += """
Pröva varje index i unassigned mot omfattning, krav och enheter. Ange use i tallyReview som price för prisgrund,
option för tillval, other för annans del, background för rena bakgrundsmått eller open. Gruppera bara när samma skäl
gäller varje index i indices. Ange i why hur måttet påverkar arbetet, även indirekt, eller varför det saknar
betydelse för kalkylen. Endast för rena bakgrundsmått utan påverkan på arbete eller inköp, kopiera hela
första raden i field.q till referenceOnly. Vid minsta tvekan, alternativ eller delat ansvar, sätt den till ""."""
        return ops.generate(6_000_000, "review", "review", RULES + CALCULATED, instruction, frozenset(),
                            [part("KALKYL", shown, ops.workbooks)], takes, verify, reused=citations(shown))

    def posts(i: int, section: dict) -> dict:
        k, name = section["k"], masked(section["name"])
        outline = [o for o in frame["outline"] if o["sec"] == k]
        mine = {r for o in outline for r in o["krav"]}
        selected = [r for r in rows if r["id"] in mine]
        # All checked table rows still travel in RAM. Only their original pages are scoped by post links.
        own = {o["nr"] for o in outline}
        tables = [r for r in table_rows if not ops.reader.fast or not r["posts"] or not own.isdisjoint(r["posts"])]
        shown = pages_of(pages["sections"][k]) | common | quoted(selected) | quoted(tables)
        shown |= {originals[p] for p in shown if p in originals}
        scoped = (routing.for_section(routes, tallies, k, own, shown) if routes is not None
                  else [t for t in tallies if any(r[:2] in shown for r in citations(t))])
        ram = {"krav": selected, **frame, "tallies": scoped}
        material_ids = None
        instruction = SECTION.replace("{k}", k).replace("{name}", name)
        if ops.quality:
            material_ids = {r["id"] for r in selected if r["cat"] == "material" and r["refs"]}
            instruction += CONTEXT + """
I RAM visar targets föreslagna poster för varje antal. Tom lista betyder endast sammanhang.
Pröva förslagen mot källorna. För en summa, behåll varje ingående antal och kontrollantal i tallies.
Ange part på var och en med index från RAM och role add för en egen del på en avgränsad plats, check för en
kontrollsumma över exakt samma platser, other för annans del, open vid osäkerhet. Addera bara add, aldrig en total.
Kopiera arbetsmoment (action), vara (item), utförande (spec), enhet (unit) och plats (location) ur samma src.
Använd tom sträng om uppgift saknas. Kontrollera ansvar och överlapp. Dra inte av en leverans från montageantalet.
För säker summa av angivna antal, använd R och kopiera alla delarnas och kontrollernas src till postens qtyRefs."""
            estimates = """
Ange grund och ett motiverat intervall med olika gränser vid antagen mängd, även om en osäker räkning ligger bakom.
Ange även estimate på varje antagen inköpsrad med samma q som på raden, lo, hi och en konkret grund i basis.
Ange bara intervall som går att motivera. Hitta inte på gränser.
Om du saknar underlag för en bedömning, använd SM med q null och förklara vad som behöver kontrolleras."""
            if any("rowContext" in r for r in selected):
                estimates += """
Stäm av varje variant i rowContext mot originalet. Ange artikel, prestanda och tillbehör per typ i products
där inköpet ingår. Citera rätt celler ur originalet. Kontrollera antal och leveransansvar separat."""
            # Rebuild both old parts independently. Never reuse saved instructions or relax section validation.
            legacy = False
            if ops.reader.stored and (path := ops.reader.found.get("posts-" + k)):
                prior = load(path)["request"]["contents"][0]["parts"]
                legacy = prior[-2:] == [part("RAM", ram, ops.workbooks),
                                        {"text": instruction + LEGACY_PURCHASES + estimates}]
            if not legacy:
                ram["eligibleMaterialIds"] = {o["nr"]: [rid for rid in o["krav"] if rid in material_ids]
                                              for o in outline}
            instruction += (LEGACY_PURCHASES if legacy else PURCHASES) + estimates
        return ops.generate(6_000_001 + i, "posts-" + k, "posts", RULES + SOME,
                            instruction, shown, [part("RAM", ram, ops.workbooks)], takes,
                            lambda a: check_section(a, frame, k, material_ids=material_ids),
                            section=name, reused=citations(ram),
                            correct=lambda a: _correct("posts", a, [],
                                                       links=drop_links(a, frame, material_ids or set())))

    if ops.reader.only == "review":
        review()
    if ops.reader.only and ops.reader.only.startswith("posts-"):
        for i, section in enumerate(frame["sections"]):
            if ops.reader.only == "posts-" + section["k"]:
                posts(i, section)
        raise Stop("only", f"no section for {ops.reader.only}")
    reviewed = pool.submit(review)
    order = list(range(len(frame["sections"])))
    if ops.reader.fast and not (ops.reader.only or ops.reader.plan or ops.reader.stored):
        sizes = Counter(o["sec"] for o in frame["outline"])
        order.sort(key=lambda i: -sizes[frame["sections"][i]["k"]])
    jobs = {i: pool.submit(posts, i, frame["sections"][i]) for i in order}
    replies = [jobs[i].result() for i in range(len(jobs))]
    draft = {**context, **reviewed.result()}
    for section, reply in zip(frame["sections"], replies, strict=True):
        if not reply:
            reply.update(products=[], tallies=[],
                         posts=[uncounted(o) for o in frame["outline"] if o["sec"] == section["k"]])
    for key in ("posts", "tallies", "products"):
        draft[key] = [entry for reply in replies for entry in reply[key]]
    draft["posts"] = without_low_rates(draft["posts"])
    # No section or review still reads the plan, so it can change. A requirement only such posts have is open.
    lost = {p["nr"] for p in draft["posts"] if not p["unit"]}
    for o in frame["outline"]:
        if o["nr"] in lost:
            o["krav"] = []
    for section, reply in zip(frame["sections"], replies, strict=True):
        for product in reply["products"]:
            product["id"] = section["k"] + "/" + product["id"]
    return draft


def reconcile(ops: Operations, draft: dict, issues: list) -> None:
    numbers = ids(draft["posts"], "nr")
    keys = ("flags", "checklist", "products", "tallies")
    conflicts = part("KONFLIKTER", issues, ops.workbooks)
    # Validate against exactly what was sent, including masked currency in a PDF quote.
    forwarded = json.loads(conflicts["text"].partition("\n")[2])

    def verify(answer):
        check_links(answer, numbers)
        require(not any(d["ref"] is not None for d in ops.dropped["reconcile"]), "unverified conflict evidence")
        closing.validate_resolutions(forwarded, answer, ops.lines)
        for key in ("flags", "checklist", "products"):
            ids(draft[key] + answer[key])

    steps = ("frame", "review", *("posts-" + s["k"] for s in draft["sections"] if "posts-" + s["k"] not in ops.missing))
    context = {k: draft[k] for k in ("posts", "tables", *keys)}
    result = ops.generate(7_000_000, "reconcile", "reconcile", RULES + CALCULATED, RECONCILE, frozenset(),
                          [part("KALKYL", context, ops.workbooks), conflicts], steps, verify,
                          reused=citations([context, issues]))
    for key in keys:
        draft[key].extend(result[key])


def list_results(ops: Operations, settings: dict, pool: ThreadPoolExecutor, parts: list[Batch]):
    reader = ops.reader
    if not reader.fast or reader.stored or reader.plan or reader.only:
        jobs = {pool.submit(extract, ops, i, batch, settings): i for i, batch in enumerate(parts, 1)}
        for job in as_completed(jobs):
            yield jobs[job], job.result()
        return

    # A drawing can have little text and still require a detailed count. Budget it like a dense page.
    pages = {(f["id"], p["p"]): p for f in reader.intake["files"] for p in f["pages"]}
    dense = max(len(p["text"]) for p in pages.values())
    weight = {key: dense if page.get("drawing") else len(page["text"]) for key, page in pages.items()}
    order = iter(sorted(enumerate(parts, 1), key=lambda item: -sum(weight[p] for p in item[1])))
    active = {}
    while True:
        # Don't queue the entire upload ahead of a newly confirmed form in this same pool.
        for i, batch in islice(order, FAST_CONCURRENT - len(active)):
            active[pool.submit(extract, ops, i, batch, settings)] = i
        if not active:
            return
        done, _ = wait(active, return_when=FIRST_COMPLETED)
        for job in done:
            yield active.pop(job), job.result()


def plan_frame(ops: Operations, rows: list, advice: dict, tallies: list, pages: list, every: frozenset[Page]):
    selections = None
    rules = RULES
    if ops.reader.fast:
        compact = [{k: r[k] for k in ("id", "cat", "text", "refs")} for r in rows]
        summaries = [{k: p[k] for k in ("d", "p", "bild", "summary", "form")} for p in pages]
        head = "Nedan finns kontrollerade krav, råd, antal och sidsammanfattningar."
        instruction, shown, reused = FAST_PLAN, frozenset(), citations([compact, tallies])
        if ops.quality:
            tallies = [{**t, "index": i} for i, t in enumerate(tallies, 1)]
            for entry, row in zip(compact, rows, strict=True):
                if "rowContext" in row:
                    entry["rowContext"] = row["rowContext"]
            r = ops.reader
            frozen = r.stored or r.only not in (None, "frame")
            prior = load(r.found["frame"])["request"]["generationConfig"] if frozen and "frame" in r.found else {}
            if prior.get("responseSchema") != evidence.schema("frame", quality=True, legacy_frame=True):
                selections = planner_refs(compact, tallies, ops.workbooks)
                rules = RULES[:RULES.index("- Varje post,")] + RULES[RULES.index("- Mängder:"):]
                instruction = instruction.replace(COPY_SOURCES, SELECT_SOURCES)
                instruction = instruction.replace("aside, pages.", "aside, pages, tallyPlan.")
        given = [part("KRAV", compact, ops.workbooks), part("RÅD", advice), part("ANTAL", tallies, ops.workbooks),
                 part("SIDOR", summaries)]
        if ops.quality and any("rowContext" in r for r in compact):
            instruction += """
rowContext visar omgivande tabelltext för att hålla isär varianter. Citera bara refs.
Räkna inte tabellrader som antal och anta inte vem som levererar."""
        if ops.quality:
            instruction += (CONTEXT if selections is None else "") + """
Ange i tallyPlan hur ANTAL bör fördelas. Samla index med samma användning i indices, varje index högst en gång.
Ange antingen berörda postnummer i posts och tom why eller tomma posts och ett kort källgrundat skäl i why.
Ange use som price för prisgrund, option för tillval, other för annans del, background för rena bakgrundsmått
eller open för oklar användning.
Om field visar ett rent bakgrundsmått utan direkt eller indirekt betydelse för arbete eller inköp, kopiera
hela första raden i field.q till referenceOnly och motivera i why. Utelämna referenceOnly för alla andra antal,
även vid tvekan, alternativ eller annans leverans. Håll isär uppgift om mått och vad som styr mängd eller pris.
Utelämna osäkra kopplingar. Gissa inte. Skilj leverans från montage och delmängder från totaler.
För summerade mängder, namnge posten med arbetsmoment, vara och utförande i den ordningen, ordagrant ur källan."""
    else:
        # The original frame sees the originals. Pass locations instead of a second copy of long quotes.
        compact = [{**{k: r[k] for k in ("id", "cat", "text")},
                    "locations": [{k: ref[k] for k in ("d", "p", "line", "endLine")} for ref in r["refs"]]}
                   for r in rows]
        given = [part("KRAV", compact), part("RÅD", advice), part("ANTAL", tallies, ops.workbooks)]
        head, instruction, shown, reused = WHOLE, PLAN, every, frozenset()
    return ops.generate(5_000_000, "frame", "frame", rules + head, instruction, shown, given,
                        (*ops.lists, *sorted(ops.decisions)), lambda a: check_frame(a, rows, every), reused=reused,
                        selections=selections,
                        correct=lambda a: _correct("frame", a, rows, sections=align_sections(a)))


def run_groups(ops: Operations, settings: dict, pool: ThreadPoolExecutor,
               advisor: decisions.Advisor | None) -> dict:
    reader = ops.reader
    parts = groups(reader.intake)
    every = frozenset(reader.pages)
    if not every or len(reader.pages) != len(every):
        raise Stop("incomplete", "expected distinct readable pages")
    if reader.only and reader.only.startswith("list-"):
        # A failed sibling cannot prevent targeting one exact split leaf. Never ask an implied child.
        for i, batch in enumerate(parts, 1):
            if reader.only == f"list-{i}" or reader.only.startswith(f"list-{i}-"):
                extract(ops, i, batch, settings)
        return {}
    completed, forms = {}, {}
    names = {f["id"]: f["name"] for f in reader.intake["files"] if "id" in f}
    documents = deque(dict.fromkeys(d for d, _ in reader.pages))
    form_numbers = count(1)
    by_doc: dict[str, list[int]] = {d: [] for d in documents}
    for i, batch in enumerate(parts, 1):
        for d in dict.fromkeys(d for d, _ in batch):
            by_doc[d].append(i)

    def ready_forms():
        # Preserve the ordinal even when a later form is detected first. Wait for every leaf of the
        # document and every preceding document, then use only the positive leaves as dependencies.
        while documents and all(i in completed for i in by_doc[documents[0]]):
            d = documents.popleft()
            takes = tuple(step for i in by_doc[d] for step, a in completed[i]
                          if any(p["d"] == d and p["form"] for p in a["sidor"]))
            if not takes:
                continue
            index = next(form_numbers)
            step = f"form-{index}"
            if reader.only and reader.only != step:
                continue
            layout = form_layout(ops, d, step)
            if reader.only:
                form(ops, d, index, takes, settings["form_limit"], layout)
                return
            forms[d] = pool.submit(form, ops, d, index, takes, settings["form_limit"], layout), layout

    processed = 0
    for i, result in list_results(ops, settings, pool, parts):
        completed[i] = result
        if reader.fast and not (reader.direct or reader.plan or reader.stored or reader.only):
            ready_forms()
        if advisor:
            # Advisor starts embeddings only through the last contiguous group. Keep the same first source on replay.
            for step, answer in result:
                for row in answer["krav"]:
                    ops.source(i, row["text"], step)
            advisor.submit(i, [row for _, answer in result for row in answer["krav"]])
        processed += len(parts[i - 1])
        if not (reader.plan or reader.stored or reader.only):
            # A managed checkpoint contains just this checked group. The durable run may already
            # have other groups, completed in a different order by an earlier worker.
            order = [i] if reader.direct else sorted(completed)
            ordered = [a for j in order for _, a in completed[j]]
            visible = [r for a in ordered for r in a["krav"] if r["refs"]]
            counts = [t for a in ordered for t in a["tallies"]]
            if not reader.direct:
                preview.publish(reader.run, visible, processed, len(every), counts)
            else:
                read = dict(Counter(names[d] for d, _ in parts[i - 1]))
                snapshot = preview.publish(reader.run, visible, len(parts[i - 1]), len(every), counts, group=(i, read))
                if not snapshot:
                    raise Stop("record", "could not save checked sources")
                # Only wait for cited groups. In single-worker mode PDFium must not overlap a PDF cut.
                with reader.lock:
                    for row in snapshot["rows"] + snapshot["tallies"]:
                        for ref in row["refs"]:
                            if draw := reader.draw.pop((ref["d"], ref["p"]), None):
                                draw()
                reader.direct.checkpoint()
                ready_forms()

    answers = {step: answer for i in sorted(completed) for step, answer in completed[i]}
    lists = tuple(answers)
    ops.lists = lists
    pages = [{**s, "step": step} for step, a in answers.items() for s in a["sidor"]]
    docs = [doc for a in answers.values() for doc in a["docs"]]
    tallies = [t for a in answers.values() for t in a["tallies"]]
    ready_forms()

    rows, origins = [], {}
    for step, answer in answers.items():
        for position, row in enumerate(answer["krav"], 1):
            key = f"K{len(rows) + 1}"
            rows.append({**row, "id": key})
            origins[key] = {"step": step, "position": position}
    show = not (reader.plan or reader.stored or reader.only) and reader.live
    with step_events(reader.run, "advice") if show else nullcontext():
        if reader.fast:
            advice = decisions.advise_fast(rows, ops.ask)
        elif advisor:
            advice = advisor.finish(rows)
        else:
            for i, (step, answer) in enumerate(answers.items(), 1):
                for row in answer["krav"]:
                    ops.source(i, row["text"], step)
            advice = decisions.advise(rows, ops.ask)

    if ops.quality:
        tallies = measurements.fields(tallies, reader.intake, ops.lines)
    # Without a plan nothing is counted, and the requirements still have their sources.
    frame = pool.submit(plan_frame, ops, rows, advice, tallies, pages, every).result() or {
        "meta": {**dict.fromkeys(("name", "client", "kind", "deadline", "contract", "role"), ""),
                 "kpi": {"label": "", "count": 0}},
        **{k: [] for k in ("sections", "tables", "fill", "outline", "aside")}}
    routes = routing.plan(frame, tallies) if ops.quality else None
    frame.pop("tallyPlan", None)
    draft = sections(ops, pool, frame, rows, lists, tallies, routes)
    issues = closing.conflicts(draft, advice, ops.lines)
    if issues:
        reconcile(ops, draft, issues)
    trace = routing.audit(routes, tallies, draft["tallies"]) if routes is not None else None
    if trace is not None:
        measurements.assess(trace["observations"], tallies, draft, draft.pop("tallyReview", []))
    resolved = closing.finalize(draft, advice, issues, tallies, quality=ops.quality, tally_trace=trace,
                                corrections=ops.corrections,
                                drawing_reviews=sorted(ops.drawing_reviews.items()))
    mapped = {k for o in frame["outline"] for k in o["krav"]} | {a["id"] for a in frame["aside"]}
    open_rows = [r["id"] for r in rows if r["cat"] in PRICED and r["id"] not in mapped]
    inventory, fields = [], []
    used = {f["id"] for f in draft["flags"]}
    for i, (doc, (job, layout)) in enumerate(forms.items(), 1):
        response = job.result()
        items = response["form"]
        fields.extend(items)
        questions = response.get("questions", [])
        for question in questions:
            key = f"checkbox-{i}-{question['position']}"
            while key in used:
                key += "-"
            used.add(key)
            question["flag"] = key
            draft["flags"].append(checkbox_flag(question))
        reviews = (workbook.form_reviews(layout, items, questions, ops.workbooks[doc], ops.lines[doc])
                   if ops.quality and layout else [])
        for j, review in enumerate(reviews, 1):
            key = f"form-review-{i}-{j}"
            while key in used:
                key += "-"
            used.add(key)
            review["flag"] = key
            draft["flags"].append(form_review_flag(review))
        inventory.append({"doc": doc, "step": f"form-{i}", "pages": [p["p"] for p in pages if p["d"] == doc
                                                                    and p["form"]],
                          "fields": len(items), "cells": [item.get("cell") for item in items],
                          "sources": [item["refs"] for item in items],
                          **({"recovered": response["recovered"]} if response.get("recovered") else {}),
                          **({"questions": questions} if questions else {}),
                          **({"review": reviews} if reviews else {}),
                          **({"noForm": response["noForm"]} if "noForm" in response else {}),
                          **({"layout": layout} if layout else {})})
    audit = {**ops.provenance(), "closing": resolved,
             "pages": pages, "origins": origins, "forms": inventory, "advice": advice, "unmapped": open_rows,
             "unsourced": [r["id"] for r in rows if not r["refs"]], "conflicts": len(issues)}
    if trace is not None:
        audit["tally_plan"] = trace
    return {**draft, "form": fields, "docs": docs, "_audit": audit,
            "dropped": [d for step in sorted(ops.dropped) for d in ops.dropped[step]]}


def dispositions(bundle: dict, *, quality: bool = False) -> dict:
    """A post link alone does not establish a quantity. Keep the original status and report both facts."""
    posts = bundle["posts"]
    missing = [p["nr"] for p in posts if p["lvl"] == "SM" or (p["q"] is None and p["unit"] != "%")]
    quantified = {p["nr"] for p in posts} - closing.unavailable(bundle, quality=quality).keys()
    due = [r for r in bundle["krav"] if r["cat"] in PRICED]
    return {"missing_quantities": missing, "set_aside": [r["id"] for r in due if r["status"] == "ej"],
            "quantified": [r["id"] for r in due if quantified.intersection(r["posts"])],
            "unresolved": [r["id"] for r in due if r["status"] != "ej" and not quantified.intersection(r["posts"])]}


def whole(reader: Reader, settings: dict) -> dict:
    if settings.get("mask_amounts") or reader.intake.get("masked"):
        raise Stop("setting", "the integrated reader cannot use --mask-amounts")
    expected = reader.direct.experiment if reader.direct else EXPERIMENT
    if reader.stored:
        from ai_gateway.serve import MANAGED

        if settings["experiment"] == MANAGED:
            expected = MANAGED
    if settings["experiment"] != expected:
        raise Stop("setting", "unknown reading experiment")
    if "quality" in settings and (settings["quality"] is not True or not reader.fast):
        raise Stop("setting", "quality changes require the fast reader")
    if reader.fast and (settings.get("fast") is not True or reader.model != FAST_MODEL or reader.thinking != "low"
                        or settings["extract_thinking"] != "low" or type(settings["form_limit"]) is not int
                        or not 1 <= settings["form_limit"] <= FAST_OUT):
        raise Stop("setting", "invalid fast reading settings")
    if not reader.stored and not workbook.current_intake(reader.intake):
        raise Stop("record", "older workbook intake needs --fresh before a live reading")
    identity = f"{reader.run.parent.name}/{reader.run.name}"
    if masked(identity) != identity:
        raise Stop("setting", "currency in run identifiers is not allowed")
    lines = tender_lines(reader.run, reader.intake)
    # Keep the original sheet headings for the workbook's sheet-to-page mapping.
    ops = Operations(reader, lines)
    reader.intake = numbered_intake(reader.intake, lines, settings["mask_amounts"], quality=ops.quality)
    pool = ThreadPoolExecutor(FAST_CONCURRENT if reader.fast else CONCURRENT)
    advisor = None if reader.fast or reader.stored or reader.plan or reader.only else decisions.Advisor(ops.ask)
    try:
        return run_groups(ops, settings, pool, advisor)
    except Pending:
        reader.planned.append((9_000_000, "remaining steps depend on answers not yet stored"))
        return {}
    except BaseException as error:
        ops.stop(error)
        if not isinstance(error, (Stop, ValueError)):
            raise
    finally:
        if advisor:
            advisor.close()
        pool.shutdown(wait=True, cancel_futures=True)
        if reader.gateway and (not reader.direct or reader.gateway.holds):
            try:
                reader.gateway.budget("after")
            except Stop:
                if not ops.failed:
                    raise
    # A worker can observe cancellation while the one that refused is still reading the error body.
    # After shutdown all workers have reported and the first actual failure is available.
    assert ops.failed is not None
    if isinstance(ops.failed, ValueError):
        raise Stop("incomplete", str(ops.failed)) from ops.failed
    raise ops.failed
