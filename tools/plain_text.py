#!/usr/bin/env python3
"""A check of form for a text bound for a GitHub issue: it finds where the text breaks a rule of plain writing. It
does not judge whether the text is true, or whether a reader understands it.

    python3.12 -I tools/plain_text.py [--road] <file> ... each finding as <file>:<line>: <rule> <what>, exit 1 if any
    python3.12 -I tools/plain_text.py --reader             the questions a fresh reader of the road issue answers

tools/check_post.py runs it before a session posts to GitHub, see .claude/settings.json.

Every issue text:
  P1  a sentence of more than 25 words
  P2  a semicolon in a sentence
  P3  a long dash, or a hyphen used as one
  P4  a word from the list of filler and figurative words
  P5  a list item of more than 3 sentences after its bold name, or of more than 50 words
  P6  text in parentheses of more than 12 words

With --road, the road issue (#3) as well:
  R1  the state block, from **Done:** to the next heading, is over 150 words
  R2  a heading is missing: "## The road", "## Weak spots right now"
  R3  the weak spots do not open by saying who ranks them (the lead or the owner)
  R4  a weak spot of more than 2 sentences between its bold name and its closing tag
  R5  a session's name for a slice or a test tender (K4, R6, F3, T2) outside quotes and code
  R6  a weak spot with no bold name, or that does not close with a tag in italics that says where it is handled
  R7  the whole text is over 2,000 words: a line that comes in takes the place of one that goes to a comment
"""
import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

FILLER = ("utilize", "leverage", "additionally", "crucial", "delve", "enhance", "foster", "landscape", "pivotal",
          "showcase", "testament", "underscore", "vibrant", "simply", "seamless", "robust", "substrate", "nexus",
          "scaffolding", "paradigm", "flywheel", "north star", "in order to", "it is important to note")
# The last two are misreadings the owner had on 15 Dec. A new misreading becomes a question here.
READER = ("What is being worked on now?", "What comes next?", "What exactly waits for the owner?",
          "Who ranked the weak spots, and which three come first?",
          "Which lines say something was measured and left out?",
          "Who decided how high \"Nobody is mailed yet when the app is down\" ranks, and what has to happen before the "
          "mail works?",
          "Can Estim read a CAD file today, and is package H done?")
HEADINGS = ("## The road", "## Weak spots right now")
ITEM = re.compile(r"\s*(?:[-*]|\d+\.)\s+(?:\[[ xX]\]\s+)?(.*)")    # a task list's box is no word
BOLD_NAME = re.compile(r"^\*\*[^*]+\*\*\s*")
TAG = re.compile(r"(?<!\*)\*[^*]+\*$")


@dataclass(frozen=True)
class Finding:
    line: int | None    # None for a rule on the whole text
    rule: str
    says: str


def prose(line: str) -> str:
    """The line as a reader hears it: code spans and links count as one word each, marks are dropped."""
    line = re.sub(r"`[^`]*`", "code", line)
    line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
    line = re.sub(r"<[^>]+>", " ", line)
    return re.sub(r"[*_]+", "", line).strip()


def sentences(text: str) -> list[str]:
    text = re.sub(r"\b(\d+)\.(\d)", r"\1,\2", text)    # 1.5 is one number
    return [s.strip() for s in re.split(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]*[A-ZÅÄÖ0-9#`])", text) if s.strip()]


def words(text: str) -> int:
    return len(re.findall(r"[^\s·|]+", text))


def said(item: str) -> list[str]:
    """The sentences of a list item after its bold name, which is no sentence."""
    return sentences(prose(BOLD_NAME.sub("", item)))


def general(body: str, item: str | None) -> list[tuple[str, str]]:
    """P1 to P6 on one line: body is the line as prose, item the text of a list item after its mark."""
    plain = re.sub(r'"[^"]*"', "quote", body)
    out = [("P1", f"a sentence of {words(s)} words: {s[:60]}...") for s in sentences(body) if words(s) > 25]
    if ";" in plain:
        out.append(("P2", "a semicolon"))
    if re.search(r"[—–]| - | -- ", plain):
        out.append(("P3", "a dash"))
    out += [("P4", f"the word {w!r}") for w in FILLER if re.search(rf"\b{re.escape(w)}\b", plain, re.IGNORECASE)]
    if item is not None and (len(said(item)) > 3 or words(body) > 50):
        out.append(("P5", f"a list item of {len(said(item))} sentences and {words(body)} words"))
    out += [("P6", f"{words(inside)} words in parentheses: ({inside[:40]}...")
            for inside in re.findall(r"\(([^()]*)\)", body) if words(inside) > 12]
    return out


def weak_spot(item: str) -> list[tuple[str, str]]:
    """R4 and R6 on one item under the weak spots."""
    tag = TAG.search(item.strip())
    out = []
    if not tag:
        out.append(("R6", "a weak spot with no closing tag that says where it is handled"))
    if not item.startswith("**"):
        out.append(("R6", "a weak spot with no bold name"))
    between = said(item.strip()[:tag.start()] if tag else item)
    if len(between) > 2:
        out.append(("R4", f"a weak spot of {len(between)} sentences after its name"))
    return out


def opens_with_ranker(body: str, item: str | None) -> bool:
    """R3: the first line under the weak spots says who ranks them."""
    return item is None and bool(re.search(r"\branks?\b|\branked\b", body)) \
        and bool(re.search(r"the lead|the owner", body, re.IGNORECASE))


def whole(text: str, lines: list[str]) -> list[Finding]:
    """R1, R2 and R7, on the road issue as a whole."""
    out = [Finding(None, "R2", f"the heading {h!r} is missing") for h in HEADINGS if h not in lines]
    if "**Done:**" in text:
        start = text.index("**Done:**")
        end = text.find("\n## ", start)
        block = len(text[start:end if end != -1 else len(text)].split())
        if block > 150:
            out.append(Finding(None, "R1", f"the state block is {block} words"))
    if len(text.split()) > 2000:
        out.append(Finding(None, "R7", f"the text is {len(text.split())} words"))
    return out


def check(text: str, road: bool = False) -> list[Finding]:
    """Each finding in the text: P1 to P6, and with road R1 to R7."""
    out: list[Finding] = []
    lines = text.split("\n")
    fence, section, opened = False, "", False
    for n, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if line.strip().startswith("<details"):    # a folded block ends the section above it
            section = ""
        if fence or not line.strip() or line.lstrip().startswith("|"):
            continue
        if line.startswith("#"):
            if not line.startswith("###"):
                section, opened = line.strip(), False
            continue
        match = ITEM.match(line)
        item = match[1] if match else None
        body = prose(item if item is not None else line)
        if not body:
            continue
        found = general(body, item)
        if road:
            if section == HEADINGS[1] and not opened:
                opened = True
                if not opens_with_ranker(body, item):
                    found.append(("R3", "the weak spots do not open by saying who ranks them"))
            elif section == HEADINGS[1] and item is not None:
                found += weak_spot(item)
            plain = re.sub(r'"[^"]*"', "quote", body)
            found += [("R5", f"a session's name {m[0]!r}") for m in re.finditer(r"\b[A-Z]\d{1,2}\b", plain)
                      if not re.fullmatch(r"A[0-5]", m[0])]    # a paper size
        out += [Finding(n, rule, says) for rule, says in found]
    return out + whole(text, lines) if road else out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="A check of form for a text bound for a GitHub issue.")
    parser.add_argument("--road", action="store_true", help="the road issue: R1 to R7 as well")
    parser.add_argument("--reader", action="store_true", help="print the questions a fresh reader answers")
    parser.add_argument("files", nargs="*")
    args = parser.parse_intermixed_args(argv)
    if args.reader:
        print("\n".join(READER))
        return 0
    found = [f"{path}:{f.line}: {f.rule} {f.says}" if f.line else f"{path}: {f.rule} {f.says}"
             for path in args.files for f in check(Path(path).read_text(encoding="utf-8"), args.road)]
    if found:
        print("\n".join(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
