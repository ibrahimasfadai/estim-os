#!/usr/bin/env python3
"""A check of form for a text bound for a GitHub issue: it finds where the text breaks a rule of plain writing. It
does not judge whether the text is true, or whether a reader understands it.

    python3.12 -I tools/plain_text.py <file> ... each finding as <file>:<line>: <rule> <what>, exit 1 if any

tools/check_post.py runs it before a session posts to GitHub, see .claude/settings.json.

Every issue text:
  P1  a sentence of more than 25 words
  P2  a semicolon in a sentence
  P3  a long dash, or a hyphen used as one
  P4  a word from the list of filler and figurative words
  P5  a list item of more than 3 sentences after its bold name, or of more than 50 words
  P6  text in parentheses of more than 12 words
"""
import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

FILLER = ("utilize", "leverage", "additionally", "crucial", "delve", "enhance", "foster", "landscape", "pivotal",
          "showcase", "testament", "underscore", "vibrant", "simply", "seamless", "robust", "substrate", "nexus",
          "scaffolding", "paradigm", "flywheel", "north star", "in order to", "it is important to note")
ITEM = re.compile(r"\s*(?:[-*]|\d+\.)\s+(?:\[[ xX]\]\s+)?(.*)")    # a task list's box is no word
BOLD_NAME = re.compile(r"^\*\*[^*]+\*\*\s*")


@dataclass(frozen=True)
class Finding:
    line: int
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


def check(text: str) -> list[Finding]:
    """Each finding in the text: P1 to P6."""
    out: list[Finding] = []
    fence = False
    for n, line in enumerate(text.split("\n"), 1):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if fence or not line.strip() or line.lstrip().startswith("|") or line.startswith("#"):
            continue
        match = ITEM.match(line)
        item = match[1] if match else None
        body = prose(item if item is not None else line)
        if body:
            out += [Finding(n, rule, says) for rule, says in general(body, item)]
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="A check of form for a text bound for a GitHub issue.")
    parser.add_argument("files", nargs="*")
    args = parser.parse_intermixed_args(argv)
    found = [f"{path}:{f.line}: {f.rule} {f.says}"
             for path in args.files for f in check(Path(path).read_text(encoding="utf-8"))]
    if found:
        print("\n".join(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
