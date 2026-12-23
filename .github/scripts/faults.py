"""The job faults of .github/workflows/check.yml: mutmut (pyproject.toml, [tool.mutmut]) plants faults only in the
Python lines that HEAD changed against a base, and the job's log and summary list each one no test caught. A head that
changes no such line is green and says so. After the seconds given, 1200 if none, mutmut is stopped and the list counts
the faults it had not run yet. A mutmut that fails, or leaves a fault unrun otherwise, makes it red and writes no list.

    .venv/bin/python .github/scripts/faults.py <base> [<seconds>]
"""
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tomllib
from pathlib import Path


def changed(base: str) -> dict[str, set[int]]:
    """Each file mutmut plants in that HEAD changed against its merge base with base, and the lines HEAD added or
    changed there."""
    mutmut = tomllib.loads(Path("pyproject.toml").read_text())["tool"]["mutmut"]
    diff = subprocess.run(["git", "diff", "--unified=0", "--no-prefix", "--no-color", "--no-ext-diff", f"{base}...HEAD",
                           "--", *mutmut["source_paths"]], capture_output=True, text=True, check=True).stdout
    lines: dict[str, set[int]] = {}
    path = ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line.removeprefix("+++ ")
        elif hunk := re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line):
            start, count = int(hunk[1]), int(hunk[2] or 1)
            lines.setdefault(path, set()).update(range(start, start + count))
    return {p: n for p, n in sorted(lines.items()) if p.endswith(".py") and n
            and not any(fnmatch.fnmatch(p, glob) for glob in mutmut.get("do_not_mutate", []))}


def plant(lines: dict[str, set[int]], seconds: int) -> list[dict]:
    """Runs mutmut on the given lines alone, through the filter it has for lines a test covers, and returns each
    fault it planted with its status. mutmut runs the faults whose tests take least time first; after the seconds
    given it is stopped as by Ctrl-C, and each fault it had not run is not run in time, or it fails if it had not run
    the tests once yet. The stop waits while mutmut writes a file's .meta, whole after each fault, which a stop in the
    middle would leave cut off. mutmut exits when no test runs any function it planted in, and so may a test that fails
    before one does, which the check then shows: each fault is then in a function no test ran."""
    from mutmut.__main__ import cli
    from mutmut.configuration import get_mutants_dir
    from mutmut.mutation.data import SourceFileMutationData
    from mutmut.mutation.diff_apply import get_diff_for_mutant
    from mutmut.state import state
    from mutmut.stats import status_by_exit_code
    from mutmut.utils.format_utils import orig_function_and_class_names_from_key
    shutil.rmtree(get_mutants_dir(), ignore_errors=True)
    link = get_mutants_dir() / "app"    # the tests and the reader read the app's files, test_quote its tsc
    link.parent.mkdir()
    link.symlink_to(Path("app").resolve())
    state()._covered_lines = {str((get_mutants_dir() / p).resolve()): n for p, n in lines.items()}
    late = []
    write = SourceFileMutationData.save
    writing = deferred = False

    def stop(*_):
        nonlocal deferred
        late.append(seconds)
        if writing:
            deferred = True
        else:
            raise KeyboardInterrupt

    def whole(data: SourceFileMutationData) -> None:
        nonlocal writing, deferred
        writing = True
        try:
            write(data)
        finally:
            writing = False
        if deferred:
            deferred = False
            raise KeyboardInterrupt

    signal.signal(signal.SIGALRM, stop)
    signal.alarm(seconds)
    SourceFileMutationData.save = whole
    try:
        cli.main(["run", "--max-children", str(os.cpu_count())], standalone_mode=False)
    except SystemExit:
        if late or any(state().tests_by_mangled_function_name.values()) or not state().duration_by_test:
            raise
    finally:
        signal.alarm(0)
        SourceFileMutationData.save = write
    tests = state().tests_by_mangled_function_name
    faults = []
    for path in lines:
        meta = get_mutants_dir() / f"{path}.meta"
        record = json.loads(meta.read_text()) if meta.is_file() else {"exit_code_by_key": {}}
        for name, code in record["exit_code_by_key"].items():
            function, cls = orig_function_and_class_names_from_key(name)
            reach = sorted(tests.get(name.partition("__mutmut_")[0], []))
            status = ("no tests" if code is None and not reach else
                      f"not run in {seconds} seconds" if code is None and late else status_by_exit_code[code])
            change = [d for d in get_diff_for_mutant(name, path=path).splitlines()
                      if d.startswith(("-", "+")) and not d.startswith(("---", "+++"))] if status == "survived" else []
            faults.append({"name": name, "path": path, "line": record["source_span_by_key"][name][0],
                           "function": f"{cls}.{function}" if cls else function, "status": status, "change": change,
                           "tests": reach})
    return sorted(faults, key=lambda f: (f["path"], f["line"], f["name"]))


def summary(lines: dict[str, set[int]], faults: list[dict]) -> str:
    if not lines:
        return ("## Planted faults\n\nThis head adds or changes no Python line that mutmut plants in (pyproject.toml, "
                "[tool.mutmut]), so no fault was planted.\n")
    if not faults:
        return ("## Planted faults\n\nmutmut planted no fault in the Python lines this head changed: it plants only "
                "in functions, and none of those lines holds a change it makes.\n")
    counts: dict[str, int] = {}
    for f in faults:
        counts[f["status"]] = counts.get(f["status"], 0) + 1
    survived = [f for f in faults if f["status"] == "survived"]
    unseen: dict[tuple[str, str], list[int]] = {}
    for f in faults:
        if f["status"] == "no tests":
            unseen.setdefault((f["path"], f["function"]), []).append(f["line"])
    out = [f"## Planted faults\n\nmutmut planted {len(faults)} faults in the Python lines this head changed: "
           + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())) + ". Below is each fault that survived the "
           "tests that ran it, and each function no test ran, once for all its faults.\n"]
    for f in survived:
        reach = f["tests"]
        out.append(f"### {f['path']}:{f['line']}, survived ({f['name']})\n\nTests that ran it: "
                   + ", ".join(reach[:3]) + (f" and {len(reach) - 3} more" if len(reach) > 3 else "") + "\n\n"
                   "```diff\n" + "\n".join(f["change"]) + "\n```\n")
    for (path, function), at in sorted(unseen.items()):
        out.append(f"### {path}:{min(at)}, no tests ({function}, {len(at)} faults)\n\nNo test ran this function "
                   "inside pytest's process; mutmut does not see a test that starts its file as a program, "
                   "and skips one that starts a worker.\n")
    return "\n".join(out)


def main(base: str, seconds: int = 1200) -> None:
    lines = changed(base)
    faults = plant(lines, seconds) if lines else []
    unfinished = [f["name"] for f in faults if f["status"] == "not checked"]
    if unfinished:
        raise SystemExit(f"mutmut did not run {len(unfinished)} of the faults it planted, such as {unfinished[0]}")
    said = summary(lines, faults)
    print(said)
    if out := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(out).open("a") as summary_file:
            summary_file.write(said)


if __name__ == "__main__":
    main(sys.argv[1], *map(int, sys.argv[2:3]))
