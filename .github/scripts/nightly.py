"""The plain steps of .github/workflows/nightly.yml, around Claude's reading of the faults no test caught. Each writes
into nightly/.

last: the standing issue as it stood (issue.md), refused unless the owner or the agents' app opened it, as anyone can
edit an issue they opened; and tonight's part, the one covered longest ago, in the order of PARTS.
mutate: plants faults in tonight's part with mutmut (pyproject.toml, [tool.mutmut]) and lists each one no test caught
(survivors.md, counts.json).
probe: asks the web address from outside what was seen there on 14 Dec 2026 and writes the result (probe.md). It
prints status codes and nothing else the server says, and never the address, as the run's log is public.
issue: the standing issue's new text, as the step's output body: the probe, the counts, Claude's section on tonight's
part (nightly.md), and every other part as it stood. Red when mutmut ran and Claude wrote nothing."""
import datetime
import http.client
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

OUT = Path("nightly")
# Each night's files, in the owner's order: the reading first, then eval/, api/ and ai_gateway/. A part is as big as
# its cost allows, by mutmut's stats of 14 Dec 2026: pipeline/check.py, the costliest, took 70 minutes on a runner.
PARTS = {
    "pipeline/check.py": ["pipeline/check.py"],
    "pipeline/intake.py": ["pipeline/intake.py"],
    "pipeline/, the rest": ["pipeline/__init__.py", "pipeline/calculations.py", "pipeline/closing.py",
                            "pipeline/decisions.py", "pipeline/drawings.py", "pipeline/evidence.py",
                            "pipeline/fast_extract.py",
                            "pipeline/integrated.py", "pipeline/measurements.py", "pipeline/operations.py",
                            "pipeline/preview.py", "pipeline/read.py", "pipeline/routing.py", "pipeline/run.py",
                            "pipeline/workbook.py"],
    "eval/": ["eval/agree.py", "eval/compare.py", "eval/label.py", "eval/quantities.py", "eval/replay.py",
              "eval/scorecard.py", "eval/sources.py", "eval/typecheck.py", "eval/whole.py"],
    "api/serve.py": ["api/serve.py"],
    "api/, the rest": ["api/__init__.py", "api/backup.py", "api/identity.py", "api/objects.py",
                       "api/postgres.py", "api/private.py", "api/reading.py", "api/recovery.py",
                       "api/review.py", "api/staging.py",
                       "api/store.py", "api/uploads.py", "api/wake.py", "api/worker.py"],
    "ai_gateway/": ["ai_gateway/serve.py"],
}
TRUSTED = "estim-os-agent[bot]"    # the app tools/as-agent.sh acts as, besides the owner
NOT_CAUGHT = ("survived", "no tests")
DAYS = 10    # Google renews a managed certificate when about a third of it is left, so fewer days means renewals fail
STATE = re.compile(r"<!-- nightly-state (\{.*?\}) -->", re.S)
HOLDS = 8000    # characters of Claude's section, so seven parts stay under the 65536 an issue holds


def section(body: str, part: str) -> str | None:
    found = re.search(rf"<!-- part:{re.escape(part)} -->\n(.*?)<!-- /part:{re.escape(part)} -->\n", body, re.S)
    return found[1] if found else None


def state(body: str) -> dict[str, dict]:
    found = STATE.search(body)
    return {p: v for p, v in json.loads(found[1]).items() if p in PARTS} if found else {}


def tonight(body: str) -> str:
    """The part covered longest ago; one never covered comes first, and PARTS breaks a tie."""
    last = state(body)
    return min(PARTS, key=lambda p: (last.get(p, {}).get("date", ""), list(PARTS).index(p)))


def issue_text(issue: dict, owner: str) -> str:
    if issue["user"]["login"] not in (owner, TRUSTED) or "pull_request" in issue:
        raise SystemExit("the standing issue was not opened by the owner or the agents' app, so its text is not read")
    return issue.get("body") or ""


def survivors(part: str, mutants: Path = Path("mutants")) -> tuple[dict, str]:
    """The counts of tonight's part and its entries, from mutmut's own record of the run: each fault that tests ran
    and none caught, and each function no test ran inside pytest's process. mutmut does not see a test that starts a
    file as a program, so such a function is one entry, not a fault for each of its lines."""
    from mutmut.mutation.diff_apply import get_diff_for_mutant
    from mutmut.stats import status_by_exit_code
    from mutmut.utils.format_utils import orig_function_and_class_names_from_key
    counts: dict[str, int] = {}
    tests = json.loads((mutants / "mutmut-stats.json").read_text())["tests_by_mangled_function_name"]
    survived, unseen = [], {}
    for path in map(Path, PARTS[part]):
        meta = mutants / f"{path}.meta"
        record = json.loads(meta.read_text())
        for name, code in record["exit_code_by_key"].items():
            status = status_by_exit_code[code]
            counts[status] = counts.get(status, 0) + 1
            line = record["source_span_by_key"][name][0]
            if status == "no tests":
                function, cls = orig_function_and_class_names_from_key(name)
                unseen.setdefault((str(path), f"{cls}.{function}" if cls else function), []).append(line)
            elif status == "survived":
                change = [d for d in get_diff_for_mutant(name, path=path).splitlines()
                          if d.startswith(("-", "+")) and not d.startswith(("---", "+++"))]
                reach = sorted(tests.get(name.partition("__mutmut_")[0], []))
                survived.append((str(path), line, name, change, reach))
    entries = [(path, line, f"## {path}:{line} (survived; {name})\n\nTests that ran it: "
                + (", ".join(reach[:3]) + (f" and {len(reach) - 3} more" if len(reach) > 3 else "")) + "\n\n"
                + "```diff\n" + "\n".join(change) + "\n```\n")
               for path, line, name, change, reach in survived]
    entries += [(path, min(lines), f"## {path}:{min(lines)} (no tests; {function}, {len(lines)} faults)\n\n"
                 "No test ran this function inside pytest's process.\n")
                for (path, function), lines in unseen.items()]
    entries.sort(key=lambda e: e[:2])
    head = (f"# {part}: {sum(counts.values())} faults planted. {counts.get('survived', 0)} survived the tests that "
            f"ran them, and {counts.get('no tests', 0)} are in functions no test ran ({len(unseen)}). "
            f"{len(entries)} entries.\n")
    return counts, "\n".join([head, *(e[2] for e in entries)])


def names(path: str) -> str:
    """The pattern of the names mutmut gives the faults in a file: pipeline/read.py's are pipeline.read.x_<function>__
    mutmut_<n>, and a package's __init__.py's pipeline.x_<function>__mutmut_<n>."""
    module = path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
    return f"{module}.x*"


def probe(host: str, https_port: int = 443, http_port: int = 80, timeout: float = 20) -> list[tuple[str, bool]]:
    """Each check as one line and whether it holds. A line holds a status code, a count of days or the name of an
    error, never the host or anything else the server sent."""
    context = ssl.create_default_context()

    def get(path: str, tls: bool) -> tuple[int, str, dict]:
        conn = (http.client.HTTPSConnection(host, https_port, timeout=timeout, context=context) if tls
                else http.client.HTTPConnection(host, http_port, timeout=timeout))
        try:
            conn.connect()
            cert = conn.sock.getpeercert() if tls else {}    # pyright: ignore[reportAttributeAccessIssue]
            conn.request("GET", path, headers={"User-Agent": "estim-nightly-probe"})
            answer = conn.getresponse()
            answer.read()
            return answer.status, answer.getheader("Location") or "", cert or {}
        finally:
            conn.close()

    def ask(name: str, path: str, tls: bool, check) -> tuple[str, bool]:
        try:
            status, location, cert = get(path, tls)
        except Exception as e:    # its text can hold the host, as a certificate's names do
            return f"{name}: no answer ({type(e).__name__})", False
        return check(status, location, cert)

    def front(status, _, cert):
        days = int((ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) // 86400) if cert else -1
        return [(f"front page: {status} (want 200)", status == 200),
                (f"certificate: {days} days left (want at least {DAYS})", days >= DAYS)]

    def https_of(location: str) -> bool:
        to = location.partition("://")
        return to[0] == "https" and to[2].split("/")[0].split(":")[0] == host

    checks = ask("front page", "/", True, front)
    lines = checks if isinstance(checks, list) else [checks, ("certificate: not read, as the front page did not "
                                                              "answer", False)]
    lines.append(ask("without a session", "/api/projects", True,
                     lambda s, _, __: (f"without a session: {s} (want 401)", s == 401)))
    lines.append(ask("plain http", "/", False,
                     lambda s, loc, _: (f"plain http: {s}{' to https' if https_of(loc) else ''} (want 308 to https)",
                                        s == 308 and https_of(loc))))
    return lines


def cut(wrote: str) -> str:
    wrote = wrote.strip()
    if len(wrote) <= HOLDS:
        return wrote
    end = wrote.rfind("\n", 0, HOLDS)    # at the last whole line, or mid-line when the first HOLDS hold none
    return wrote[:end if end > 0 else HOLDS] + "\n\n(Cut here: the issue holds no more.)"


def body(old: str, part: str, wrote: str, counts: dict | None, probed: str, run: str, today: datetime.date) -> str:
    """The issue's new text. Tonight's part takes Claude's section; every other part keeps its section as it stood, and
    so does tonight's when mutmut did not run to the end (counts None)."""
    last = state(old)
    day = f"{today.day} {today:%b %Y}"
    wrote = wrote.replace("<!--", "&lt;!--")    # Claude reads the issue and may quote a marker; only this writes one
    if counts is None:
        said = (f"Tonight mutmut did not run to the end in `{part}`, so its section is as it stood; the run's log "
                "says why.")
    else:
        real = re.match(r"Real gaps: (\d+)", wrote)
        last[part] = {"date": today.isoformat(), "mutants": sum(counts.values()),
                      "not_caught": sum(counts.get(s, 0) for s in NOT_CAUGHT), "real": int(real[1]) if real else None}
        said = (f"Tonight it planted faults in `{part}` with mutmut and kept the ones no test caught; Claude read "
                "each and says whether it is a real gap. The user picks what is fixed.")
    rows = ["| Part | Last covered | Faults planted | Not caught | Real gaps |", "|---|---|---|---|---|"]
    for p in PARTS:
        s = last.get(p)
        rows.append(f"| `{p}` | {s['date']} | {s['mutants']} | {s['not_caught']} | "
                    f"{'?' if s['real'] is None else s['real']} |" if s else f"| `{p}` | never | | | |")
    sections = []
    for p in PARTS:
        text = f"### `{p}`, {day}\n\n{cut(wrote)}\n" if p == part and counts is not None else section(old, p)
        if text is not None:
            sections.append(f"<!-- part:{p} -->\n{text}<!-- /part:{p} -->\n")
    return "\n".join([
        "<!-- The nightly check (.github/workflows/nightly.yml) rewrites this issue each night; an edit is lost. -->",
        f"**The nightly check, {day}** ([its run]({run})). {said}", "", "**The web address from outside:**",
        probed.strip(), "", *rows, "", *sections, f"<!-- nightly-state {json.dumps(last, sort_keys=True)} -->", ""])


def gh(path: str) -> dict:
    return json.loads(subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True).stdout)


def main(step: str) -> None:
    OUT.mkdir(exist_ok=True)
    env = os.environ
    if step == "last":
        if not env.get("ISSUE", "").isdigit():
            raise SystemExit("the repository variable NIGHTLY_ISSUE names no issue")
        text = issue_text(gh(f"repos/{env['GITHUB_REPOSITORY']}/issues/{env['ISSUE']}"), env["OWNER"])
        (OUT / "issue.md").write_text(text)
        with Path(env["GITHUB_OUTPUT"]).open("a") as out:
            out.write(f"part={tonight(text)}\n")
    elif step == "mutate":
        part = env["PART"]
        assert part in PARTS, part
        link = Path("mutants") / "app"    # the tests and the reader read the app's files, test_quote its tsc
        link.parent.mkdir(exist_ok=True)
        if not link.is_symlink():
            link.symlink_to(Path("app").resolve())
        subprocess.run([sys.executable, "-m", "mutmut", "run", "--max-children", str(os.cpu_count()),
                        *map(names, PARTS[part])], check=True)
        counts, listed = survivors(part)
        (OUT / "counts.json").write_text(json.dumps(counts))
        (OUT / "survivors.md").write_text(listed)
        print(f"{part}: {sum(counts.values())} faults planted, " +
              ", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    elif step == "probe":
        socket.setdefaulttimeout(30)
        lines = probe(env["PROBE_HOST"])
        if not all(ok for _, ok in lines):
            time.sleep(60)    # once more, so one lost packet does not make the night red
            lines = probe(env["PROBE_HOST"])
        said = "\n".join(f"- {line}{'' if ok else ' FAILED'}" for line, ok in lines)
        print(said)
        (OUT / "probe.md").write_text(said + "\n")
        if not all(ok for _, ok in lines):
            raise SystemExit("the web address does not answer from outside as it did on 14 Dec 2026")
    elif step == "issue":
        counts = json.loads((OUT / "counts.json").read_text()) if (OUT / "counts.json").is_file() else None
        wrote = (OUT / "nightly.md").read_text() if (OUT / "nightly.md").is_file() else ""
        if counts is not None and not wrote.strip():
            raise SystemExit("Claude wrote nothing to nightly/nightly.md, so the issue stays as it stood")
        probed = (OUT / "probe.md").read_text() if (OUT / "probe.md").is_file() else "- the probe did not run FAILED"
        run = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
        text = body((OUT / "issue.md").read_text(), env["PART"], wrote, counts, probed, run,
                    datetime.datetime.now(datetime.UTC).date())
        end = secrets.token_hex(16)    # the delimiter of a value of many lines, which the text cannot hold
        with Path(env["GITHUB_OUTPUT"]).open("a") as out:
            out.write(f"body<<{end}\n{text}\n{end}\n")
    else:
        raise SystemExit(f"no step {step}")


if __name__ == "__main__":
    main(sys.argv[1])
