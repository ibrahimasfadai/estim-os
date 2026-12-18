"""tools/check_post.py, the hook before a post or a push to GitHub, on the input Claude Code gives it: a table of calls
it must refuse and a table it must pass. The table runs main() in this process, so that the faults job sees which test
reaches which line, and one test runs the command .claude/settings.json gives. The guard is a stand-in that knows one
made-up private value: the real guard, with the real values, stays outside the repository. The last test runs the
other hook there, which tells a session after a compaction to hand over from the plan file."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import check_post  # noqa: E402

SECRET = "standin-private-value"
STANDIN = f"""import sys
bad = 0
for path in sys.argv[1:]:
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        if {SECRET!r} in line:
            print(f"{{path}}:{{n}}: private value, pattern {SECRET!r}")
            bad = 1
sys.exit(bad)
"""
BAD = "One part; another part.\n"
FILES = {"good.md": "The hook checks each post.\n", "bad.md": BAD, "secret.md": f"It runs on {SECRET}.\n",
         "pr.md": BAD, "bad.json": json.dumps({"body": BAD}), "sub/note.md": "A note.\n",
         "empty.md": "", "blank.md": " \n\n"}


def bash(command: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command, "description": "a post"}}


def tool(name: str, **given) -> dict:
    return {"tool_name": f"mcp__t3-code__{name}", "tool_input": given}


REFUSED = [    # the call, and a part of what the hook says
    (bash("gh issue comment 5 --body-file bad.md"), "--body-file bad.md: line 1: P2 a semicolon"),
    (bash('gh issue comment 5 --body "One; two."'), "--body: line 1: P2"),
    (bash("gh issue create --title T --body-file bad.md"), "P2"),
    (bash("gh issue edit 5 -F bad.md"), "-F bad.md: line 1: P2"),
    (bash("gh issue edit https://github.com/o/r/issues/3 --body-file=bad.md"), "--body-file bad.md: line 1: P2"),
    (bash("tools/as-agent.sh gh issue comment 5 --body-file bad.md"), "P2"),
    (bash("GH_TOKEN=abc env gh issue comment 5 --body-file bad.md"), "P2"),
    (bash("cd sub && ../tools/as-agent.sh gh issue comment 5 --body-file ../bad.md 2>&1 | tail -1"), "P2"),
    (bash("GH_TOKEN=$(gh auth token --user x) gh api repos/o/r/issues/5/comments -F body=@bad.md"),
     "field body: line 1: P2"),
    (bash("gh api -X PATCH repos/{owner}/{repo}/issues/comments/9 -f body='One; two.'"), "P2"),
    (bash("gh api repos/o/r/issues/3 -X PATCH -F body=@bad.md"), "field body: line 1: P2"),
    (bash("gh api repos/o/r/issues -f title=T -f body='One; two.'"), "P2"),
    (bash("gh api repos/o/r/issues/5/comments --input bad.json"), "--input bad.json body: line 1: P2"),
    (bash("echo start # it's a comment\ngh issue comment 5 --body-file bad.md"), "P2"),
    (bash("echo issue#3; gh issue comment 5 --body-file bad.md"), "P2"),
    (bash('gh issue close 5 --comment "One; two."'), "P2"),
    (bash("gh pr create --title 'feat(x): y' --body-file secret.md"), "--body-file secret.md: line 1: a private value"),
    (bash(f'gh pr edit 7 --title "Runs on {SECRET}"'), "--title: line 1: a private value"),
    (bash("gh pr comment 7 --body-file secret.md"), "a private value"),
    (bash(f'gh pr review 7 --comment -b "Runs on {SECRET}."'), "a private value"),
    (bash("gh pr merge 7 --body-file secret.md"), "a private value"),
    (bash(f"gh api repos/o/r/pulls/7/comments/1/replies -f body={SECRET}"), "field body: line 1: a private value"),
    (bash(f"gh api graphql -f query='mutation {{ addComment(input: {{body: \"{SECRET}\"}}) {{ clientMutationId }} }}'"),
     "field query: line 1: a private value"),
    (bash("gh issue comment 5 --body-file -"), "the text comes from stdin. Pass the text as a file"),
    (bash("gh issue comment 5 --body-file - <<'EOF'\nOne; two.\nEOF"), "stdin"),
    (bash('gh issue comment 5 --body "$(cat bad.md)"'), "a $ or a backtick"),
    (bash("gh issue comment 5 --body-file missing.md"), "there is no text file at"),
    # 18 Dec: gh issue view > file failed outside the repository, and the empty file wiped an issue's body
    (bash("tools/as-agent.sh gh issue edit 198 --body-file empty.md"),
     "--body-file empty.md: the hook cannot find the text, as the body is empty, and the post would leave it empty on "
     "GitHub. A failed step probably left the file empty, as gh issue view > file does when gh fails. Write the body "
     "again and post.\n"),
    (bash("gh pr edit 7 -F blank.md"), "-F blank.md: the hook cannot find the text, as the body is empty"),
    (bash("gh issue comment 5 --body '  '"),
     "--body: the hook cannot find the text, as the body is empty, and the post would leave it empty on GitHub. Give "
     "the body's text and post.\n"),
    (bash("cat > new.md <<'EOF'\nIt's new.\nEOF\ngh issue comment 5 --body-file new.md"),
     "names new.md and may change it. Write the file in one command and post it in the next.\n"),
    (bash("echo hi | tee sub/note.md && gh issue comment 5 --body-file sub/note.md"), "names sub/note.md"),
    (bash("cp bad.md body.md && gh issue comment 5 --body-file body.md"), "names body.md"),
    (bash("sed -i '' s/part/bit/ good.md && gh issue comment 5 --body-file good.md"), "names good.md"),
    (bash("cat good.md && gh issue comment 5 --body-file good.md"), "names good.md"),
    (bash('cp bad.md "$D/good.md" && gh issue comment 5 --body-file good.md'), "names good.md and may"),
    (bash("gh release download v1 -p notes.md -O good.md && gh issue comment 5 --body-file good.md"), "names good.md"),
    (bash("(cd sub && ls); gh issue comment 5 --body-file note.md"), "there is no text file at"),
    (bash("cd sub | cat; gh issue comment 5 --body-file note.md"), "there is no text file at"),
    (bash('gh issue edit 5 -b"One; two."'), "-b: line 1: P2"),
    (bash(f"gh pr edit 7 -b={SECRET}"), "-b: line 1: a private value"),
    (bash("gh api repos/o/r/issues/5/comments -Fbody=@bad.md"), "field body: line 1: P2"),
    (bash("bash -c 'gh issue comment 5 --body-file bad.md'"), "P2"),
    (bash('eval "gh issue comment 5 --body-file bad.md"'), "P2"),
    (bash("timeout 30 gh issue comment 5 --body-file bad.md"), "P2"),
    (bash("sudo gh pr comment 7 --body-file secret.md"), "a private value"),
    (bash("echo 5 | xargs gh issue comment --body-file good.md"), "xargs adds words"),
    (bash("gh issue create --title T"), "gh issue create: the hook cannot find the text, as it names no body"),
    (bash("tools/as-agent.sh gh pr create --title T --fill"), "it names no body"),
    (bash("gh api repos/o/r/issues/5/comments --input -"), "stdin"),
    (bash("gh api repos/o/r/issues/5/comments -F body=@-"), "stdin"),
    (bash('gh issue comment 5 --body-file "$F"'), "a $ or a backtick"),
    (bash("gh pr edit 26 --body-file $S/pr.md"),
     "--body-file $S/pr.md: the hook cannot find the text, as the path holds a $ or a backtick, or a cd before it "
     "went to such a folder. Write the file's path out in full, with no $ or backtick, and write the file in an "
     "earlier command.\n"),
    (bash('cd "$DIR" && gh issue comment 5 --body-file bad.md'), "a cd before it"),
    (bash("gh issue comment 5 --body 'One; two."), "the hook cannot read it, with an open single quote"),
    (tool("comment_on_issue", body=BAD, key="5"), "body: line 1: P2"),
    (tool("create_issue", title=f"About {SECRET}", body="Fine."), "title: line 1: a private value"),
    (tool("create_issue", title="T", body=BAD), "body: line 1: P2"),
    (tool("pull_request_create", title="feat(x): y", body=SECRET), "body: line 1: a private value"),
    (tool("pull_request_update", title=SECRET), "title: line 1: a private value"),
    (tool("pull_request_respond", body=SECRET), "a private value"),
    (tool("pull_request_review", verdict="comment", comments=[{"path": "a.py", "line": 1, "body": SECRET}]),
     "comments[0].body: line 1: a private value"),
    (bash("echo ~nosuchuser && gh issue comment 5 --body 'One; two.'"), "--body: line 1: P2"),
    # the three real pushes of 15 Dec: a worker's force push, and two workers' pushes under the owner's login
    (bash("tools/as-agent.sh git commit -q --amend --reset-author -F $S/commit.txt && git log -1 --format='%h %an | %s'"
          " && tools/as-agent.sh git push --force-with-lease=p1-document-name-for-its-code:a430e15 origin HEAD 2>&1 | "
          "tail -2"),
     "Not pushed. Fix each line below and push again.\n"
     "git push --force-with-lease=p1-document-name-for-its-code:a430e15 origin HEAD: a push with force rewrites a "
     "branch on GitHub. Never force-push: fix forward with a new commit.\n"),
    (bash("git commit -q -F $S/commit.txt && git log --oneline -1 && git push -u origin p1-document-name-for-its-code "
          "2>&1 | tail -3"),
     "git push -u origin p1-document-name-for-its-code: the push does not run under tools/as-agent.sh, so it goes out "
     "under the owner's GitHub login. Push as the agent: tools/as-agent.sh git push -u origin "
     "p1-document-name-for-its-code\n"),
    (bash("tools/as-agent.sh git fetch -q origin && git log --oneline HEAD..origin/main | head; "
          "git push -u origin HEAD 2>&1 | tail -2"),
     "git push -u origin HEAD: the push does not run under tools/as-agent.sh"),
    (bash("tools/as-agent.sh git push -f origin HEAD"), "git push -f origin HEAD: a push with force"),
    (bash("tools/as-agent.sh git push --force"), "a push with force"),
    (bash("tools/as-agent.sh git push --force-if-includes origin HEAD"), "a push with force"),
    (bash("tools/as-agent.sh git push origin +HEAD:b"), "git push origin +HEAD:b: a push with force"),
    (bash("tools/as-agent.sh git -C sub push --force-with-lease origin HEAD"), "a push with force"),
    (bash("tools/as-agent.sh git -c color.ui=never --git-dir .git push --force"), "a push with force"),
    (bash("bash -c 'tools/as-agent.sh git push --force'"), "a push with force"),
    (bash("tools/as-agent.sh bash -c 'git push -f'"), "a push with force"),
    (bash("git -C sub push origin HEAD"), "does not run under tools/as-agent.sh"),
    (bash("GH_TOKEN=$(gh auth token --user x) git push -q origin --delete b"), "does not run under tools/as-agent.sh"),
    (bash("git branch -r | xargs -n1 git push -q origin --delete"), "does not run under tools/as-agent.sh"),
    (bash('eval "git push"'), "does not run under tools/as-agent.sh"),
    (bash("eval git push origin x"), "git push origin x: the push does not run under tools/as-agent.sh"),
    (bash("git --no-pager push origin x"), "git push origin x: the push does not run under tools/as-agent.sh"),
    (bash('git push origin x; bash -c "echo hi"'), "git push origin x: the push does not run under tools/as-agent.sh"),
    (bash("git push origin a; eval tools/as-agent.sh git push origin b"),
     "git push origin a: the push does not run under tools/as-agent.sh"),
]
PASSED = [
    bash("echo ~nosuchuser && gh issue view 5"),
    bash("ls -la"),
    bash("git status && git log --oneline -3"),
    bash('echo "through high ground"'),
    bash("gh issue view 3 --json body"),
    bash("which gh && brew list gh"),
    bash("bash -c 'gh issue comment 5 --body-file good.md'"),
    bash("gh pr view 7 --comments"),
    bash("gh api repos/o/r/issues/3"),
    bash("gh api repos/o/r/pulls/7/comments --paginate --jq '.[].body'"),
    bash("gh issue comment 5 --body-file good.md"),
    bash("gh issue comment 5 --body 'It costs $5 and no more.'"),
    bash("tools/as-agent.sh gh issue edit 3 --body-file good.md"),
    bash("tools/as-agent.sh gh pr create --title 'feat(x): y' --body-file pr.md"),
    bash("gh pr edit 7 --add-label bug"),
    bash("gh pr review 7 --approve"),
    bash("gh issue edit 5 --add-label bug"),
    bash("gh issue close 5"),
    bash('git commit -m "gh issue comment refuses a bad body"'),
    bash("gh api graphql -f query='query { viewer { login } }'"),
    bash("gh api repos/o/r/issues/5/comments -F body=@good.md"),
    bash("cat > new.md <<'EOF'\ngh issue comment 5 --body \"One; two.\"\nEOF"),
    tool("comment_on_issue", body="Fine.", key="5"),
    tool("pull_request_create", title="feat(x): y", body=BAD),
    tool("read_issue", key="5"),
    bash("tools/as-agent.sh git push -q -u origin HEAD 2>&1 | tail -1"),
    bash("$W/tools/as-agent.sh git push -q origin --delete scratch"),
    bash("/work/estim-os/tools/as-agent.sh git push"),
    bash("$S/as-agent.sh git push -q -u origin HEAD"),
    bash("cd sub && ../tools/as-agent.sh git push origin --delete scratch"),
    bash("tools/as-agent.sh bash -c 'git push -q origin HEAD'"),
    bash('git commit -m "git push --force is refused"'),
    bash("cat > notes.md <<'EOF'\ngit push --force\nEOF"),
    bash("git --version && git stash push -m wip"),
    bash("grep -c 'git push' notes.md"),
    bash('tools/as-agent.sh eval "git push origin x"'),
    bash("echo 'git push --force"),
]


@pytest.fixture
def hook(tmp_path, monkeypatch, capsys):
    """Runs the hook on a call, in a folder that holds FILES, with the stand-in guard unless guard is False, and
    gives back its exit code, stdout and stderr."""
    for name, text in FILES.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    standin = tmp_path / "data/reviews/tools/github_text_guard.py"
    standin.parent.mkdir(parents=True)
    monkeypatch.setattr(check_post, "GUARD", standin)
    monkeypatch.setenv("HOME", str(tmp_path))

    def run(call: dict, guard: bool = True) -> tuple[int, str, str]:
        standin.write_text(STANDIN) if guard else standin.unlink(missing_ok=True)
        given = {"session_id": "abc123", "transcript_path": str(tmp_path / "t.jsonl"), "cwd": str(tmp_path),
                 "permission_mode": "bypassPermissions", "hook_event_name": "PreToolUse", "tool_use_id": "toolu_01",
                 **call}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(given)))
        code = check_post.main()
        out, err = capsys.readouterr()
        return code, out, err
    return run


@pytest.mark.parametrize(("call", "says"), REFUSED, ids=[f"refused-{n}" for n in range(len(REFUSED))])
def test_the_hook_refuses_a_call_that_fails_a_check(hook, call, says):
    code, out, err = hook(call)
    assert (code, out) == (2, "")
    assert says in err
    assert "pattern" not in err


@pytest.mark.parametrize("call", PASSED, ids=[f"passed-{n}" for n in range(len(PASSED))])
def test_the_hook_passes_in_silence_what_posts_nothing_wrong(hook, call):
    assert hook(call) == (0, "", "")


def test_without_the_guard_a_post_is_refused_and_the_file_named(hook, tmp_path):
    code, _, err = hook(bash("gh issue comment 5 --body-file good.md"), guard=False)
    assert code == 2
    assert f"the guard {tmp_path}/data/reviews/tools/github_text_guard.py is missing" in err
    assert hook(bash("git status"), guard=False)[0] == 0


def test_settings_run_the_hook_before_the_shell_and_each_t3_tool_that_posts(tmp_path):
    settings = json.loads((ROOT / ".claude/settings.json").read_text())
    [entry] = settings["hooks"]["PreToolUse"]
    assert entry["matcher"].split("|") == ["Bash", *check_post.TOOLS]
    [handler] = entry["hooks"]
    assert handler["onFailure"] == "block"
    (tmp_path / ".discussion").mkdir()
    (tmp_path / ".discussion/answer.md").write_text("One part; another part.\n")
    given = {"cwd": str(tmp_path), **bash("gh issue comment 87 --body-file .discussion/answer.md")}    # discuss.yml's
    env = {"CLAUDE_PROJECT_DIR": str(ROOT), "PATH": os.environ["PATH"], "ESTIM_DATA": str(tmp_path)}
    run = subprocess.run(["sh", "-c", handler["command"]], input=json.dumps(given), capture_output=True, text=True,
                         env=env, check=False)
    assert run.returncode == 2
    assert "--body-file .discussion/answer.md: line 1: P2 a semicolon" in run.stderr
    assert f"the guard {tmp_path}/reviews/tools/github_text_guard.py is missing" in run.stderr
    runner = subprocess.run(["/bin/sh", "-c", handler["command"]], input=json.dumps(given), capture_output=True,
                            text=True, env={**env, "GITHUB_ACTIONS": "true", "PATH": "/nonexistent"}, check=False)
    assert (runner.returncode, runner.stdout, runner.stderr) == (0, "", "")    # a runner has no guard, nor python3.12


AGENT = ("estim-os-agent[bot]", check_post.AGENT_EMAIL)
SOMEONE = ("Someone Else", "someone@example.invalid")


def git(where: Path, *args: str, author: tuple[str, str] = AGENT, committer: tuple[str, str] | None = None) -> None:
    by = committer or author
    env = {**os.environ, "GIT_AUTHOR_NAME": author[0], "GIT_AUTHOR_EMAIL": author[1], "GIT_COMMITTER_NAME": by[0],
           "GIT_COMMITTER_EMAIL": by[1]}
    subprocess.run(["git", "-c", "commit.gpgsign=false", "-C", str(where), *args], env=env, check=True,
                   capture_output=True)


def repository(where: Path) -> Path:
    """where/work, a clone whose origin, where/remote.git, holds the agent's one commit on main."""
    git(where, "init", "-q", "--bare", "-b", "main", "remote.git")
    git(where, "init", "-q", "-b", "main", "work")
    work = where / "work"
    git(work, "commit", "-q", "--allow-empty", "-m", "on GitHub")
    git(work, "remote", "add", "origin", str(where / "remote.git"))
    git(work, "push", "-q", "-u", "origin", "main")
    return work


@pytest.fixture
def clone(tmp_path):
    """work/ in the hook's folder, a clone of its own for a test that changes it."""
    return repository(tmp_path)


@pytest.fixture(scope="module")
def sent(tmp_path_factory):
    """A clone whose main holds a commit made outside the agent on top of what origin has. The hook only reads it."""
    work = repository(tmp_path_factory.mktemp("sent"))
    git(work, "commit", "-q", "--allow-empty", "-m", "made outside the agent", author=SOMEONE)
    return work


@pytest.fixture(scope="module")
def refs(tmp_path_factory):
    """A clone whose main is the agent's, and whose feature and annotated tag v1 each hold a commit made outside the
    agent, which only they reach. The hook only reads it."""
    work = repository(tmp_path_factory.mktemp("refs"))
    git(work, "checkout", "-q", "-b", "feature")
    git(work, "commit", "-q", "--allow-empty", "-m", "on feature", author=SOMEONE)
    git(work, "checkout", "-q", "--detach", "main")
    git(work, "commit", "-q", "--allow-empty", "-m", "under a tag", author=SOMEONE)
    git(work, "tag", "-a", "v1", "-m", "v1")
    git(work, "checkout", "-q", "main")
    return work


# A push that sends the commit made outside the agent on top of main, with the folder found as the shell finds it
SENT = ["cd work && tools/as-agent.sh git push",
        "cd work && tools/as-agent.sh git push -u origin HEAD 2>&1 | tail -1",
        "cd && cd work && tools/as-agent.sh git push origin",
        "tools/as-agent.sh git --no-pager -C work push origin HEAD",
        "cd work && tools/as-agent.sh bash -c 'git push origin HEAD'",
        "cd work && eval tools/as-agent.sh git push",
        "cd work && (cd .. && ls) && tools/as-agent.sh git push origin HEAD",
        "(cd work && tools/as-agent.sh git push origin HEAD)",
        "(cd work; (cd ..) && tools/as-agent.sh git push origin HEAD) && ls",
        "tools/as-agent.sh git -c color.ui=never -C work push origin HEAD"]


@pytest.mark.parametrize("command", SENT, ids=[f"sent-{n}" for n in range(len(SENT))])
def test_a_push_that_sends_a_commit_another_login_made_is_refused(hook, sent, tmp_path, command):
    (tmp_path / "work").symlink_to(sent)
    code, out, err = hook(bash(command))
    assert (code, out) == (2, "")
    assert "1 of the commits it sends were not made by the agent" in err


def test_the_refusal_names_each_commit_another_made_or_committed_and_how_to_make_it_again(hook, clone, tmp_path):
    (tmp_path / "message").write_bytes(b"made outside the agent, f\xf6r hand")    # Latin-1, which git gives as UTF-8
    git(clone, "commit", "-q", "--allow-empty", "-F", str(tmp_path / "message"), author=SOMEONE)
    git(clone, "commit", "-q", "--allow-empty", "-m", "amended outside the agent", committer=SOMEONE)
    log = ["git", "-C", str(clone), "log", "--format=%h", "-2"]
    amended, made = subprocess.run(log, capture_output=True, text=True, check=True).stdout.split()
    assert hook(bash("cd work && tools/as-agent.sh git push origin HEAD:feature")) == (2, "", (
        "Not pushed. Fix each line below and push again.\n"
        "git push origin HEAD:feature: 2 of the commits it sends were not made by the agent, so GitHub shows them "
        f"under another login: {amended} by estim-os-agent[bot]: amended outside the agent; {made} by Someone Else: "
        "made outside the agent, f\u00f6r hand. They are not on GitHub yet, so make them again as the agent and push: "
        "tools/as-agent.sh git rebase --exec 'git commit --amend --no-edit --reset-author' <the commit before the "
        "first of them>. If GitHub has them already, git fetch and push again.\n"))


# main is the agent's; feature and the tag v1 each hold a commit made outside the agent, which only they reach
MADE, UNREAD = "were not made by the agent", "the hook cannot read which commits it sends"
REFS = [("push origin feature", MADE), ("push -o ci.skip origin feature", MADE), ("push --all origin", MADE),
        ("push --branches origin", MADE), ("push --mirror origin", MADE), ("push origin --tags", MADE),
        ("push origin tag v1", MADE), ("push origin no-such-branch", UNREAD), ("push ../remote.git HEAD", UNREAD),
        ("push --repo ../remote.git", UNREAD), ("push --repo=../remote.git", UNREAD), ("push --repo=origin", ""),
        ("push --repo origin", ""), ("push origin HEAD", ""),
        ("push origin --follow-tags", ""), ("push origin -d feature", ""), ("push origin --delete feature", ""),
        ("push origin :feature", "")]


@pytest.mark.parametrize(("args", "says"), REFS, ids=[a for a, _ in REFS])
def test_a_push_sends_what_its_refs_and_options_reach(hook, refs, tmp_path, args, says):
    (tmp_path / "work").symlink_to(refs)
    code, _, err = hook(bash(f"tools/as-agent.sh git -C work {args}"))
    assert (code, says in err) == (2, True) if says else (code, err) == (0, "")


# A push from a repository the hook cannot tell, whose commits could be anyone's. It is refused before git is asked.
UNPLACED = ["pushd work && tools/as-agent.sh git push origin HEAD",
            "eval cd work && tools/as-agent.sh git push origin HEAD",
            "eval 'cd work' && tools/as-agent.sh git push origin HEAD",
            "builtin cd work && tools/as-agent.sh git push origin HEAD",
            "if cd work; then tools/as-agent.sh git push origin HEAD; fi",
            "if ! cd work; then exit 1; fi; tools/as-agent.sh git push origin HEAD",
            "{ builtin cd work; tools/as-agent.sh git push origin HEAD; }",
            "if true; then command cd work; fi && tools/as-agent.sh git push origin HEAD",
            "{ cd work; tools/as-agent.sh git push origin HEAD; }",
            "cd work & tools/as-agent.sh git push origin HEAD",
            'cd "$HOME/work" && tools/as-agent.sh git push origin HEAD',
            "cd nowhere; tools/as-agent.sh git push origin HEAD",
            "env -C work tools/as-agent.sh git push origin HEAD",
            "tools/as-agent.sh env --chdir=work git push origin HEAD",
            "tools/as-agent.sh git --git-dir=work/.git push origin HEAD",
            "tools/as-agent.sh git --work-tree work --git-dir work/.git push origin HEAD",
            "GIT_DIR=work/.git tools/as-agent.sh git push origin HEAD",
            "export GIT_DIR=$PWD/work/.git; cd work && tools/as-agent.sh git push origin HEAD",
            "export GIT_DIR=work/.git; tools/as-agent.sh bash -c 'cd /tmp && git push origin HEAD'"]


@pytest.mark.parametrize("command", UNPLACED, ids=[f"unplaced-{n}" for n in range(len(UNPLACED))])
def test_a_push_from_a_repository_the_hook_cannot_tell_is_refused(hook, command):
    code, out, err = hook(bash(command))
    assert (code, out) == (2, "")
    assert "the hook cannot tell which repository it pushes from" in err


def test_a_push_the_hook_is_given_no_folder_for_is_refused_and_one_from_no_repository_passes(hook, clone,
                                                                                             monkeypatch):
    monkeypatch.chdir(clone)
    code, _, err = hook({**bash("tools/as-agent.sh git push origin HEAD"), "cwd": ""})
    assert (code, "the hook cannot tell which repository it pushes from" in err) == (2, True)
    assert hook(bash("tools/as-agent.sh git push origin no-such-branch")) == (0, "", "")


def test_a_push_of_the_agents_commits_or_of_commits_github_has_passes(hook, clone):
    git(clone, "commit", "-q", "--allow-empty", "-m", "made as the agent")
    assert hook(bash("cd work && tools/as-agent.sh git push -u origin HEAD")) == (0, "", "")
    git(clone, "commit", "-q", "--allow-empty", "-m", "made outside the agent", author=SOMEONE)
    git(clone, "push", "-q", "origin", "HEAD:merged")
    assert hook(bash("cd work && tools/as-agent.sh git push origin HEAD")) == (0, "", "")


def test_a_push_sends_what_another_remote_holds_and_the_remote_it_pushes_to_does_not(hook, clone, tmp_path):
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "mine.git")
    git(clone, "remote", "add", "mine", str(tmp_path / "mine.git"))
    git(clone, "commit", "-q", "--allow-empty", "-m", "made outside the agent", author=SOMEONE)
    git(clone, "push", "-q", "mine", "HEAD:x")
    for push in ("push origin HEAD", "push", "push origin"):
        code, _, err = hook(bash(f"tools/as-agent.sh git -C work {push}"))
        assert (code, MADE in err) == (2, True)
    assert hook(bash("tools/as-agent.sh git -C work push mine HEAD")) == (0, "", "")


def test_a_push_that_names_no_remote_is_read_against_the_remote_git_pushes_to(hook, clone, tmp_path):
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "mine.git")
    git(clone, "remote", "add", "mine", str(tmp_path / "mine.git"))
    git(clone, "commit", "-q", "--allow-empty", "-m", "made outside the agent", author=SOMEONE)
    git(clone, "push", "-q", "origin", "HEAD:x")
    assert hook(bash("tools/as-agent.sh git -C work push")) == (0, "", "")
    for key in "remote.pushDefault", "branch.main.pushRemote":
        git(clone, "config", key, "mine")
        code, _, err = hook(bash("tools/as-agent.sh git -C work push"))
        assert (code, MADE in err) == (2, True)
        git(clone, "config", "--unset", key)


def test_a_push_that_names_no_refspec_where_git_is_set_to_push_more_than_head_is_refused(hook, clone):
    git(clone, "checkout", "-q", "-b", "x")
    git(clone, "push", "-q", "origin", "x")
    git(clone, "commit", "-q", "--allow-empty", "-m", "made outside the agent", author=SOMEONE)
    git(clone, "checkout", "-q", "main")
    assert hook(bash("tools/as-agent.sh git -C work push origin")) == (0, "", "")
    for key, value in ("push.default", "matching"), ("remote.origin.push", "refs/heads/*:refs/heads/*"):
        git(clone, "config", key, value)
        code, _, err = hook(bash("tools/as-agent.sh git -C work push origin"))
        assert (code, UNREAD in err) == (2, True)
        assert hook(bash("tools/as-agent.sh git -C work push origin HEAD")) == (0, "", "")
        git(clone, "config", "--unset", key)
    code, _, err = hook(bash("tools/as-agent.sh git -C work push origin :"))
    assert (code, UNREAD in err) == (2, True)


def test_a_name_git_gives_in_another_encoding_or_a_signature_it_shows_does_not_stop_the_check(hook, clone, tmp_path):
    git(clone, "config", "i18n.logOutputEncoding", "ISO-8859-1")
    bjorn = ("Bj\u00f6rn", "b@example.invalid")
    git(clone, "commit", "-q", "--allow-empty", "-m", "made outside the agent", author=bjorn)
    code, _, err = hook(bash("tools/as-agent.sh git -C work push origin HEAD"))
    assert (code, "by Bj\ufffdrn: made outside the agent" in err) == (2, True)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "key")], check=True)
    git(clone, "config", "--unset", "i18n.logOutputEncoding")
    for key, value in ("gpg.format", "ssh"), ("user.signingkey", str(tmp_path / "key")), ("log.showSignature", "true"):
        git(clone, "config", key, value)
    git(clone, "commit", "-q", "-S", "--allow-empty", "-m", "signed outside the agent", author=SOMEONE)
    code, _, err = hook(bash("tools/as-agent.sh git -C work push origin HEAD"))
    assert (code, "2 of the commits it sends" in err, "signed outside the agent" in err) == (2, True, True)


def test_the_hook_knows_the_agent_by_the_email_tools_as_agent_commits_with():
    assert f'BOT_EMAIL="{check_post.AGENT_EMAIL}"' in (ROOT / "tools/as-agent.sh").read_text()


def test_after_a_compaction_the_session_is_told_to_hand_over_from_the_plan_file():
    [entry] = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["SessionStart"]
    [handler] = entry["hooks"]
    run = subprocess.run(["sh", "-c", handler["command"]], capture_output=True, text=True, check=True)
    told = ("This session compacted. Re-read the issue and the plan file, finish the step under way, then hand over "
            "from the plan file to a fresh session (.claude/skills/lead/SKILL.md, State and handover). Any other "
            "session goes on.\n")
    assert (entry["matcher"], run.stdout) == ("compact", told)
    assert "\n## State and handover\n" in (ROOT / ".claude/skills/lead/SKILL.md").read_text()
