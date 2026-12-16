#!/usr/bin/env python3
"""The hook is a net for a session that forgets the check. It is not a wall against a session that tries to get past it.

The hook before a post or a push to GitHub: a check of form, which does not judge whether a text is true. Claude
Code runs it before each shell command and each T3 tool that posts, see .claude/settings.json, and gives it the call
on stdin.

It finds each text the call sends to GitHub and refuses the call, with exit 2 and each finding on stderr, when
  - tools/plain_text.py finds a rule broken in an issue's body or a comment on an issue, with --road for the road
    issue's body; a comment whose first line starts with **Handover is not held to it yet;
  - the guard $ESTIM_DATA/reviews/tools/github_text_guard.py finds a private value in any text, or is missing;
  - it cannot find the text: the text comes from stdin, the shell would change it, or its file is missing or named
    by another part of the command.
It refuses a git push with force, a git push that does not run under tools/as-agent.sh, which would go out under the
owner's login, and a push of a commit that another than the agent made or committed, which shows on GitHub as that
login's, or of a commit the hook cannot see because it cannot tell the repository or read the refs. A command the
hook cannot read is no push to it.
Any other call passes and prints nothing.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plain_text import check

ROAD = 3    # the issue whose body is the road, held to R1 to R7 as well
GUARD = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser() / "reviews/tools/github_text_guard.py"
Kind = Literal["guard", "issue", "comment", "road"]    # the checks on a text: the guard alone, or the writing check too

TEXT = {"--title": "title", "-t": "title", "--body": "body", "-b": "body", "--body-file": "file", "-F": "file"}
CLOSE = {"--comment": "body", "-c": "body"}
MERGE = {"--subject": "title", "-t": "title", "--body": "body", "-b": "body", "--body-file": "file", "-F": "file"}
# (group, verb) of gh: the kind of its body, the flags that give a text, and whether it posts nothing without one
POSTS: dict[tuple[str, str], tuple[Kind, dict[str, str], bool]] = {
    ("issue", "create"): ("issue", TEXT, True), ("issue", "edit"): ("issue", TEXT, False),
    ("issue", "comment"): ("comment", TEXT, True), ("issue", "close"): ("comment", CLOSE, False),
    ("issue", "reopen"): ("comment", CLOSE, False),
    ("pr", "create"): ("guard", TEXT, True), ("pr", "edit"): ("guard", TEXT, False),
    ("pr", "comment"): ("guard", TEXT, True), ("pr", "review"): ("guard", TEXT, False),
    ("pr", "close"): ("guard", CLOSE, False), ("pr", "reopen"): ("guard", CLOSE, False),
    ("pr", "merge"): ("guard", MERGE, False),
}
API_VALUES = {"-X", "--method", "-H", "--header", "-q", "--jq", "-t", "--template", "--hostname", "-p", "--preview",
              "--cache"}
FIELDS = {"-f": False, "--raw-field": False, "-F": True, "--field": True}    # True: a value @<file> reads the file
TOOLS: dict[str, dict[str, Kind]] = {    # the T3 tools that post, and the kind of each key that holds a text
    "mcp__t3-code__comment_on_issue": {"body": "comment"},
    "mcp__t3-code__create_issue": {"title": "guard", "body": "issue"},
    "mcp__t3-code__pull_request_create": {"title": "guard", "body": "guard"},
    "mcp__t3-code__pull_request_update": {"title": "guard", "body": "guard"},
    "mcp__t3-code__pull_request_respond": {"body": "guard"},
    "mcp__t3-code__pull_request_review": {"body": "guard"},    # its own, and each line comment's
}
OPERATORS = ("&>>", "<<<", "<<-", "&&", "||", "|&", ";;", ">>", "<<", ">&", "<&", "&>", ">|", ";", "&", "|", "(", ")",
             "<", ">", "\n")
SHELLS = {"bash", "sh", "zsh", "dash"}
PIPES = ("|", "|&")
FORCE = {"--force", "-f", "--force-with-lease", "--force-if-includes"}
PUSH_VALUES = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}    # the options of git push with a value
GIT_VALUES = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source"}    # and of git
PLACES = ("GIT_DIR=", "GIT_WORK_TREE=")    # set, they name the repository git reads in place of the folder
MOVES = {"cd", "pushd", "popd"}
AGENT_EMAIL = "368634022+estim-os-agent[bot]@users.noreply.github.com"    # tools/as-agent.sh commits as it


@dataclass(frozen=True)
class Token:
    text: str
    op: bool = False    # an operator: it ends a command, or redirects
    expands: bool = False    # a $ or a backtick outside single quotes: the shell may change the word


@dataclass(frozen=True)
class Text:
    where: str    # how the call gives it
    kind: Kind
    text: str | None    # None when the hook cannot find it, and then why and what to do
    why: str = ""
    fix: str = "Pass the text as a file: --body-file <file>, or -F body=@<file> for gh api."


def line_end(command: str, i: int) -> int:
    end = command.find("\n", i)
    return len(command) if end < 0 else end


def tokens(command: str) -> list[Token]:
    """The command's words and operators as the shell splits them, with quotes taken off, and comments and heredoc
    bodies left out. Raises ValueError on an open quote."""
    out: list[Token] = []
    word: list[str] = []
    started = expands = False
    delimiter: str | None = None    # the op <<, <<- waits for its word
    heredocs: list[tuple[str, bool]] = []    # each delimiter, and whether its op strips tabs
    i = 0

    def end() -> None:
        nonlocal word, started, expands, delimiter
        if started:
            out.append(Token("".join(word), expands=expands))
            if delimiter:
                heredocs.append(("".join(word), delimiter == "<<-"))
                delimiter = None
        word, started, expands = [], False, False

    while i < len(command):
        c = command[i]
        if c == "\\":
            if command[i + 1:i + 2] not in ("\n", ""):
                word.append(command[i + 1])
                started = True
            i += 2
        elif c == "'":
            close = command.find("'", i + 1)
            if close < 0:
                raise ValueError("an open single quote")
            word.append(command[i + 1:close])
            started, i = True, close + 1
        elif c == '"':
            started, i = True, i + 1
            while command[i:i + 1] != '"':
                if i >= len(command):
                    raise ValueError("an open double quote")
                if command[i] == "\\" and command[i + 1:i + 2] in ('"', "\\", "$", "`", "\n"):
                    word.append(command[i + 1].strip("\n"))
                    i += 2
                    continue
                expands = expands or command[i] in "$`"
                word.append(command[i])
                i += 1
            i += 1
        elif c in " \t\r":
            end()
            i += 1
        elif c == "#" and not started:
            i = line_end(command, i)
        elif op := next((o for o in OPERATORS if command.startswith(o, i)), None):
            if op[0] in "<>" and "".join(word).isdigit():    # the 2 of 2>&1 names a file descriptor
                word, started = [], False
            end()
            out.append(Token(op, op=True))
            delimiter = op if op in ("<<", "<<-") else delimiter
            i += len(op)
            for mark, tabs in heredocs if op == "\n" else []:
                while i < len(command):
                    end_at = line_end(command, i)
                    line, i = command[i:end_at], end_at + 1
                    if (line.lstrip("\t") if tabs else line) == mark:
                        break
            heredocs = [] if op == "\n" else heredocs
        else:
            word.append(c)
            started, expands, i = True, expands or c in "$`", i + 1
    end()
    return out


def commands(toks: list[Token]) -> Iterator[tuple[list[Token], list[Token], str, str]]:
    """Each simple command: its words, the word of each redirection, and the operators before and after it."""
    words: list[Token] = []
    targets: list[Token] = []
    before = ""
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.op and ("<" in t.text or ">" in t.text):
            targets.append(toks[i + 1] if i + 1 < len(toks) else Token(""))
            i += 2
            continue
        if t.op:
            yield words, targets, before, t.text
            words, targets, before = [], [], t.text
        else:
            words.append(t)
        i += 1
    yield words, targets, before, ""


def resolve(cwd: Path | None, word: Token) -> Path | None:
    """The path a word names, or None when the shell would change it, the folder is unknown or ~name has no user."""
    try:
        path = Path(word.text).expanduser()
    except RuntimeError:
        return None
    if word.expands or (cwd is None and not path.is_absolute()):
        return None
    return (cwd / path if cwd else path).resolve()


def from_file(where: str, kind: Kind, word: Token, cwd: Path | None, named: set[Path]) -> Text:
    if word.text == "-":
        return Text(where, kind, None, "the text comes from stdin")
    path = resolve(cwd, word)
    if path is None:
        return Text(where, kind, None, "the path holds a $ or a backtick, or a cd before it went to such a folder",
                    "Write the file's path out in full, with no $ or backtick, and write the file in an earlier "
                    "command.")
    if path in named or Path(path.name) in named:
        return Text(where, kind, None, f"another part of this command names {word.text} and may change it",
                    "Write the file in one command and post it in the next.")
    try:
        return Text(where, kind, path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return Text(where, kind, None, f"there is no text file at {path}")


def inline(where: str, kind: Kind, word: Token) -> Text:
    if word.expands:
        return Text(where, kind, None, "the text holds a $ or a backtick, which the shell may change")
    return Text(where, kind, word.text)


def issue_number(word: str) -> int | None:
    found = re.fullmatch(r"#?(\d+)|https://github\.com/[^/]+/[^/]+/issues/(\d+)", word)
    return int(found[1] or found[2]) if found else None


def flags(args: list[Token], valued: set[str]) -> tuple[list[tuple[str, Token]], list[Token]]:
    """The flags among valued with their values, as --flag value, --flag=value, -f value or -fvalue as gh reads
    them, and the other words."""
    given, rest = [], []
    i = 0
    while i < len(args):
        text = args[i].text
        if text.startswith("--"):
            name, eq, value = text.partition("=")
        elif text[:2] in valued and len(text) > 2:
            name, eq, value = text[:2], "=", text[2:].removeprefix("=")
        else:
            name, eq, value = text, "", ""
        if name in valued:
            given.append((name, Token(value, expands=args[i].expands) if eq else
                          args[i + 1] if i + 1 < len(args) else Token("")))
            i += 1 if eq else 2
        else:
            rest.append(args[i])
            i += 1
    return given, rest


def texts_of_gh(args: list[Token], cwd: Path | None, named: set[Path]) -> list[Text]:
    if args and args[0].text == "api":
        return texts_of_api(args[1:], cwd, named)
    if len(args) < 2 or (args[0].text, args[1].text) not in POSTS:
        return []
    kind, valued, needs_text = POSTS[args[0].text, args[1].text]
    given, rest = flags(args[2:], set(valued))
    number = next((n for w in rest if (n := issue_number(w.text)) is not None), None)
    if (args[0].text, args[1].text) == ("issue", "edit") and number == ROAD:
        kind = "road"
    out = []
    for flag, word in given:
        role = valued[flag]
        where = f"{flag} {word.text}" if role == "file" else flag
        own: Kind = "guard" if role == "title" else kind
        out.append(from_file(where, own, word, cwd, named) if role == "file" else inline(where, own, word))
    if needs_text and not any(valued[f] != "title" for f, _ in given):
        out.append(Text(f"gh {args[0].text} {args[1].text}", kind, None, "it names no body"))
    return out


def endpoint_kind(endpoint: str) -> Kind:
    """The kind of a body sent to a REST endpoint of GitHub."""
    parts = endpoint.split("?")[0].strip("/").split("/")
    if "issues" not in parts:
        return "guard"
    rest = parts[parts.index("issues") + 1:]
    if not rest:
        return "issue"
    if rest[0] == "comments" or rest[1:] == ["comments"]:
        return "comment"
    if len(rest) == 1 and rest[0].isdigit():
        return "road" if int(rest[0]) == ROAD else "issue"
    return "guard"


def leaves(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Each string in a JSON value, with its path."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, inner in value.items():
            yield from leaves(inner, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            yield from leaves(inner, f"{path}[{n}]")


def texts_of_api(args: list[Token], cwd: Path | None, named: set[Path]) -> list[Text]:
    given, rest = flags(args, set(FIELDS) | API_VALUES | {"--input"})
    endpoint = next((w.text for w in rest if not w.text.startswith("-")), "")
    kind = endpoint_kind(endpoint)
    out = []
    for flag, word in given:
        if flag == "--input":
            text = from_file(f"--input {word.text}", "guard", word, cwd, named)
            if text.text is None:
                out.append(text)
                continue
            try:
                found = list(leaves(json.loads(text.text)))
            except ValueError:
                found = [("", text.text)]
            out += [Text(f"{text.where} {key}".strip(), kind if key == "body" else "guard", value)
                    for key, value in found]
        elif flag in FIELDS:
            key, _, value = word.text.partition("=")
            own: Kind = kind if key == "body" else "guard"
            if FIELDS[flag] and value.startswith("@"):
                out.append(from_file(f"field {key}", own, Token(value[1:], expands=word.expands), cwd, named))
            else:
                out.append(inline(f"field {key}", own, Token(value, expands=word.expands)))
    return out


def texts_of_command(command: str, cwd: Path | None) -> list[Text]:
    """Each text that a shell command sends to GitHub through gh: run alone, after a runner such as
    tools/as-agent.sh, env or timeout, or in a script of bash -c or eval."""
    try:
        parsed = list(commands(tokens(command)))
    except ValueError as error:
        if re.search(r"\bgh\b[\s\S]*\b(issue|pr|api)\b", command):
            return [Text("the command", "guard", None, f"the hook cannot read it, with {error}")]
        return []
    named: set[Path] = set()    # each path another part of the command names, which it may change; a $ path by its name
    posts: list[tuple[list[Token], Path | None]] = []
    out: list[Text] = []
    folders: list[Path | None] = []    # the folder outside each subshell open here
    for words, targets, before, after in parsed:
        at = next((n for n, w in enumerate(words) if w.text == "gh" or w.text.endswith("/gh")), None)
        group = words[at + 1].text if at is not None and at + 1 < len(words) else ""
        if at is not None and group in ("issue", "pr", "api"):
            if any(w.text == "xargs" for w in words[:at]):
                out.append(Text("xargs gh", "guard", None, "xargs adds words to the gh call that the hook cannot see"))
            posts.append((words[at + 1:], cwd))
            words = words[:at]
        script = next((words[n + 1] for n, w in enumerate(words[:-1]) if w.text == "-c"
                       and any(v.text in SHELLS for v in words[:n])), None)
        if script:
            out += texts_of_command(script.text, cwd)
        elif words and words[0].text == "eval":
            out += texts_of_command(" ".join(w.text for w in words[1:]), cwd)
        named |= {p for w in words + targets if (p := resolve(cwd, w))}
        named |= {Path(Path(w.text).name) for w in words + targets if w.expands}
        if words and words[0].text == "cd" and before not in PIPES and after not in PIPES:
            cwd = resolve(cwd, words[1] if len(words) > 1 else Token("~"))
        if after == "(":
            folders.append(cwd)
        elif after == ")" and folders:
            cwd = folders.pop()
    return out + [text for args, at in posts for text in texts_of_gh(args, at, named)]


def setting(cwd: Path, key: str) -> str:
    """The value of a key of git config in the repository at cwd, each on its own line, or "" when it is not set."""
    return subprocess.run(["git", "config", "--get-all", key], cwd=cwd, capture_output=True, text=True,
                          check=False).stdout.strip()


def strangers(cwd: Path, args: list[str]) -> list[str] | None:
    """Each commit a push sends that another than the agent made or committed, as its short hash, author and subject.
    args are the words after push, of a push without force or delete, run in the folder cwd. The commits sent are those
    its refs reach and no fetched branch of the remote it pushes to holds, as git finds that remote. Empty for a push
    that sends no commit, or whose folder is no repository; None when it names the remote by other than its name, git
    is set to push more than it names, or git cannot read its refs."""
    plain, skip = [], False
    for a in args:
        if not skip and not a.startswith("-"):
            plain.append(a)
        skip = not skip and a in PUSH_VALUES
    sources, specs = [], iter(plain[1:])
    for spec in specs:    # git reads "tag <name>" as the tag's refspec
        sources.append(f"refs/tags/{next(specs, '')}" if spec == "tag" else spec.partition(":")[0])
    if "--mirror" in args:
        refs = ["--all"]
    elif {"--all", "--branches"} & set(args):
        refs = ["--branches"]
    elif sources or "--tags" in args:
        refs = [s for s in sources if s]
    else:
        refs = ["HEAD"]
    refs += ["--tags"] if "--tags" in args else []
    names = subprocess.run(["git", "remote"], cwd=cwd, capture_output=True, text=True, check=False)
    if names.returncode:
        return []    # no repository, where git push fails too
    repo = next((b for a, b in pairwise(args) if a == "--repo"), None)    # git reads it when no remote is named
    repo = repo or next((a.removeprefix("--repo=") for a in args if a.startswith("--repo=")), None)
    if not (remote := plain[0] if plain else repo):    # the branch's push remote, else origin, as git push takes it
        heads = subprocess.run(["git", "for-each-ref", "--format=%(HEAD)%(push:remotename)", "refs/heads"], cwd=cwd,
                               capture_output=True, text=True, check=False).stdout.splitlines()
        remote = next((h[1:] for h in heads if h.startswith("*")), "") or "origin"
    if remote not in names.stdout.split():
        return None
    wide = setting(cwd, "push.default") == "matching" or setting(cwd, f"remote.{remote}.push")
    if ":" in plain[1:] or (refs == ["HEAD"] and not sources and wide):
        return None    # git pushes each branch the remote has as well, or what the remote's push setting names
    if not refs:
        return []
    run = subprocess.run(["git", "log", "--no-show-signature", "--format=%h%x00%ae%x00%ce%x00%an%x00%s", *refs, "--not",
                          f"--remotes={remote}", "--"], cwd=cwd, capture_output=True, text=True, errors="replace",
                         check=False)
    if run.returncode:
        return None
    out = []
    for line in run.stdout.splitlines():
        sha, author, committer, name, subject = line.split("\0")
        if author != AGENT_EMAIL or committer != AGENT_EMAIL:
            out.append(f"{sha} by {name}: {subject}")
    return out


def pushes(command: str, cwd: Path | None = None, agent: bool = False, placed: bool = False) -> list[str]:
    """What is wrong with each git push in a shell command: run alone, after a runner such as tools/as-agent.sh, with
    git -C, or in a script of bash -c or eval. cwd: the folder the command starts in, None when unknown. agent: the
    command runs under tools/as-agent.sh. placed: GIT_DIR or GIT_WORK_TREE is set for it."""
    try:
        parsed = list(commands(tokens(command)))
    except ValueError:
        return []
    out = []
    folders: list[Path | None] = []    # the folder outside each subshell open here
    for words, _, before, after in parsed:
        texts = [w.text for w in words]
        if before == "(":
            folders.append(cwd)
        elif before == ")" and folders:
            cwd = folders.pop()
        placed = placed or any(t.startswith(PLACES) for t in texts)
        runner = next((n for n, t in enumerate(texts) if Path(t).name == "as-agent.sh"), len(texts))
        shell = next((n for n, t in enumerate(texts[:-1]) if t == "-c" and any(v in SHELLS for v in texts[:n])), None)
        if shell is not None:
            out += pushes(texts[shell + 1], cwd, agent or runner < shell, placed)
        elif texts[:1] == ["eval"]:
            out += pushes(" ".join(texts[1:]), cwd, agent, placed)
        if texts[:1] == ["cd"] and before not in PIPES and after not in (*PIPES, "&"):
            cwd = resolve(cwd, words[1] if len(words) > 1 else Token("~"))
        elif MOVES & set(texts) or (texts[:1] == ["eval"] and MOVES & set(" ".join(texts[1:]).split())):
            cwd = None    # pushd, popd, a cd behind another word, in a pipe, with & or in eval: not followed
        at = next((n for n, t in enumerate(texts) if t == "git"), None)
        if at is None:
            continue
        verb, folder = at + 1, cwd
        elsewhere = placed or any(t in ("-C", "--chdir") or t.startswith("--chdir=") for t in texts[:at])    # env -C
        while verb < len(texts) and texts[verb].startswith("-"):
            elsewhere = elsewhere or texts[verb].partition("=")[0] in ("--git-dir", "--work-tree")
            if texts[verb] == "-C" and verb + 1 < len(words):
                folder = resolve(folder, words[verb + 1])
            verb += 2 if texts[verb] in GIT_VALUES else 1
        if texts[verb:verb + 1] != ["push"]:
            continue
        args = texts[verb + 1:]
        push = " ".join(["git push", *args])
        forced = any(a in FORCE or a.startswith(("--force-with-lease=", "+")) for a in args)
        if forced:
            out.append(f"{push}: a push with force rewrites a branch on GitHub. Never force-push: fix forward with a "
                       "new commit.")
        if not (agent or runner < at):
            out.append(f"{push}: the push does not run under tools/as-agent.sh, so it goes out under the owner's "
                       f"GitHub login. Push as the agent: tools/as-agent.sh {push}")
        elif forced or {"-d", "--delete"} & set(args):
            continue
        elif elsewhere or folder is None or not folder.is_dir():
            out.append(f"{push}: the hook cannot tell which repository it pushes from, so it cannot tell who made the "
                       "commits it sends. Name the repository by its folder, as a plain path after cd or git -C.")
        elif (made := strangers(folder, args)) is None:
            out.append(f"{push}: the hook cannot read which commits it sends, so it cannot tell who made them. Name "
                       "the remote by its name, as origin, and what it pushes by a branch, a tag or HEAD.")
        elif made:
            out.append(f"{push}: {len(made)} of the commits it sends were not made by the agent, so GitHub shows them "
                       "under another login: " + "; ".join(made) + ". They are not on GitHub yet, so make them again "
                       "as the agent and push: tools/as-agent.sh git rebase --exec 'git commit --amend --no-edit "
                       "--reset-author' <the commit before the first of them>. If GitHub has them already, git fetch "
                       "and push again.")
    return out


def texts_of_tool(name: str, given: dict) -> list[Text]:
    keys = TOOLS[name]
    return [Text(path, keys[last], value) for path, value in leaves(given) if (last := path.split(".")[-1]) in keys]


def private(texts: list[Text], guard: Path) -> list[str]:
    """The guard's findings, each named by where its text is and its line, without the guard's pattern."""
    if not guard.is_file():
        return [f"the guard {guard} is missing, so nothing goes to GitHub from this machine until it is back"]
    with tempfile.TemporaryDirectory() as folder:
        paths = [str(Path(folder) / str(n)) for n in range(len(texts))]
        for path, text in zip(paths, texts, strict=True):
            Path(path).write_text(text.text or "", encoding="utf-8")
        run = subprocess.run([sys.executable, "-I", str(guard), *paths], capture_output=True, text=True, check=False)
    out = []
    for line in run.stdout.splitlines():
        path, _, rest = line.partition(":")
        if path in paths:
            out.append(f"{texts[paths.index(path)].where}: line {rest.split(':')[0]}: a private value")
    if run.returncode and not out:
        out.append(f"the guard {guard} failed with exit {run.returncode}: {run.stderr.strip()[-200:]}")
    return out


def findings(texts: list[Text], guard: Path) -> list[str]:
    out = [f"{t.where}: the hook cannot find the text, as {t.why}. {t.fix}" for t in texts if t.text is None]
    found = [t for t in texts if t.text is not None]
    for t in found:
        if t.text is None or t.kind == "guard" or (t.kind == "comment" and t.text.startswith("**Handover")):
            continue
        out += [f"{t.where}: line {f.line}: {f.rule} {f.says}" if f.line else f"{t.where}: {f.rule} {f.says}"
                for f in check(t.text, road=t.kind == "road")]
    return out + (private(found, guard) if found else [])


def main() -> int:
    call = json.load(sys.stdin)
    name, given = call.get("tool_name", ""), call.get("tool_input") or {}
    pushed: list[str] = []
    if name == "Bash":
        command = given.get("command", "")
        texts = texts_of_command(command, Path(call["cwd"]) if call.get("cwd") else None) if "gh" in command else []
        pushed = pushes(command, Path(call["cwd"]) if call.get("cwd") else None) if "push" in command else []
    else:
        texts = texts_of_tool(name, given) if name in TOOLS else []
    found = findings(texts, GUARD) if texts else []
    if found:
        print("Not posted. Fix each line below and post again. The writing rules are in tools/plain_text.py.",
              *found, sep="\n", file=sys.stderr)
    if pushed:
        print("Not pushed. Fix each line below and push again.", *pushed, sep="\n", file=sys.stderr)
    return 2 if found or pushed else 0


if __name__ == "__main__":
    sys.exit(main())
