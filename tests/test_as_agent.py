"""tools/as-agent.sh runs a command as the GitHub App estim-os-agent. Each test runs it with a key made here, against
a GitHub made here on 127.0.0.1, in a home whose git hands out the owner's password, as a Mac's credential helper
would, and whose .curlrc traces every request. A folder first in PATH holds stand-ins for programs, which note each
run and its arguments: curl among them always, so a test sees whether a request left and what curl was started
with."""
import base64
import http.server
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "as-agent.sh"
BOT = "estim-os-agent[bot] <368634022+estim-os-agent[bot]@users.noreply.github.com>"
OWNER_HELPER = "!f() { echo username=owner; echo password=owner-password; }; f"
OWNER_GIT = f"""[user]
    name = Owner
    email = owner@example.invalid
[credential]
    helper = "{OWNER_HELPER}"
[credential "https://github.com"]
    helper = "{OWNER_HELPER}"
"""


@pytest.fixture(scope="module")
def keys(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("keys")
    for argv in (["genrsa", "-out", "key.pem", "2048"], ["rsa", "-in", "key.pem", "-pubout", "-out", "public.pem"]):
        subprocess.run(["openssl", *argv], cwd=folder, check=True, capture_output=True)
    return folder


@dataclass
class Agent:
    """The tool with a key and a GitHub made here. `seen` holds each request GitHub got, `answer` what it answers a
    sign-in with: a new installation token, unless a test changes it."""
    tmp: Path
    bin: Path
    key: Path
    api: str
    env: dict[str, str]
    seen: list[dict]
    answer: dict

    @property
    def token(self) -> str:
        return self.answer["body"]["token"]

    def run(self, *argv: str, cwd: Path | None = None, stdin: str | None = None, **env: str):
        return subprocess.run([TOOL, *argv], cwd=cwd or self.tmp, env=self.env | env, input=stdin,
                              capture_output=True, text=True, umask=0o022)

    def stub(self, name: str, then: str) -> Path:
        """A program `name` first in PATH that notes the arguments of each run, then runs the shell line `then`."""
        program = self.bin / name
        program.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "$0.ran"\n{then}\n')
        program.chmod(0o700)
        return program

    def ran(self, name: str) -> str | None:
        """The arguments of every run of the stand-in `name`, one per line, or None when it never ran."""
        noted = self.bin / f"{name}.ran"
        return noted.read_text() if noted.exists() else None

    def git(self, *argv: str, cwd: Path) -> str:
        """Plain git, as the owner."""
        return subprocess.run(["git", *argv], cwd=cwd, env=self.env, check=True, capture_output=True,
                              text=True).stdout

    def repo(self) -> Path:
        repo = self.tmp / "repo"
        repo.mkdir()
        self.git("init", "-q", "-b", "main", cwd=repo)
        self.git("commit", "-q", "--allow-empty", "-m", "start", cwd=repo)
        return repo


@pytest.fixture
def agent(tmp_path, keys):
    seen, answer = [], {"status": 201, "body": {"token": "ghs_" + secrets.token_hex(18), "expires_at": "soon"}}

    class GitHub(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append({"method": "POST", "path": self.path, "headers": dict(self.headers)})
            self.send_response(answer["status"])
            self.end_headers()
            body = answer["body"](self.headers) if callable(answer["body"]) else answer["body"]
            self.wfile.write(body.encode() if isinstance(body, str) else json.dumps(body).encode())

        def do_GET(self):
            seen.append({"method": "GET", "path": self.path, "headers": dict(self.headers)})
            self.send_response(404)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text(OWNER_GIT)
    (home / ".curlrc").write_text(f'trace-ascii = "{tmp_path / "curl-trace"}"\n')
    bin = tmp_path / "bin"
    bin.mkdir()
    key = tmp_path / "key.pem"
    shutil.copy(keys / "key.pem", key)
    key.chmod(0o600)
    api = f"http://127.0.0.1:{server.server_port}"
    env = {"PATH": f"{bin}:{os.environ['PATH']}", "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1",
           "ESTIM_AGENT_KEY": str(key), "ESTIM_AGENT_API": api}
    agent = Agent(tmp_path, bin, key, api, env, seen, answer)
    agent.stub("curl", f'exec {shutil.which("curl")} "$@"')
    yield agent
    server.shutdown()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_in(agent: Agent) -> str:
    [asked] = [r for r in agent.seen if r["method"] == "POST"]
    scheme, jwt = asked["headers"]["Authorization"].split(" ")
    assert scheme == "Bearer"
    return jwt


def refused_in_one_line(out) -> bool:
    return out.returncode != 0 and out.stdout == "" and len(out.stderr.splitlines()) == 1


def test_the_sign_in_is_signed_by_the_key_names_the_app_and_lives_ten_minutes_at_most(agent, keys):
    assert agent.run("true").returncode == 0
    assert agent.seen[0]["path"] == "/app/installations/192469874/access_tokens"
    head, claims, signature = sign_in(agent).split(".")
    (agent.tmp / "signed").write_text(f"{head}.{claims}")
    (agent.tmp / "signature").write_bytes(unb64(signature))
    subprocess.run(["openssl", "dgst", "-sha256", "-verify", keys / "public.pem", "-signature",
                    agent.tmp / "signature", agent.tmp / "signed"], check=True, capture_output=True)
    assert json.loads(unb64(head))["alg"] == "RS256"
    said, now = json.loads(unb64(claims)), time.time()
    assert said["iss"] == "6198563"
    assert said["iat"] <= now < said["exp"] <= now + 600


def test_the_sign_in_goes_in_no_programs_arguments_and_in_no_trace_a_curlrc_asks_for(agent):
    assert agent.run("true").returncode == 0
    started_with = agent.ran("curl")
    assert started_with is not None and sign_in(agent) not in started_with
    assert not (agent.tmp / "curl-trace").exists()


def test_the_command_gets_the_token_for_gh(agent):
    out = agent.run("sh", "-c", 'printf %s "$GH_TOKEN"')
    assert (out.returncode, out.stdout) == (0, agent.token)


def test_the_command_writes_files_with_the_umask_it_was_given(agent):
    assert agent.run("touch", "made").returncode == 0
    assert (agent.tmp / "made").stat().st_mode & 0o777 == 0o644


def test_git_gives_github_the_token_and_another_host_nothing_whatever_helper_or_askpass_the_machine_has(agent):
    askpass = agent.stub("askpass", "echo owner-password")

    def fill(host: str, *tool: str):
        return subprocess.run([*tool, "git", "credential", "fill"], input=f"protocol=https\nhost={host}\n\n",
                              cwd=agent.tmp, env=agent.env | {"GIT_ASKPASS": str(askpass)}, capture_output=True,
                              text=True)

    assert "password=owner-password" in fill("github.com").stdout.splitlines()
    given = fill("github.com", str(TOOL)).stdout.splitlines()
    assert "username=x-access-token" in given and f"password={agent.token}" in given
    elsewhere = fill("elsewhere.example", str(TOOL))
    assert elsewhere.returncode != 0 and "password" not in elsewhere.stdout
    assert agent.ran("askpass") is None and "terminal prompts disabled" in elsewhere.stderr


def test_the_callers_own_git_config_from_the_environment_is_kept(agent):
    out = agent.run("git", "config", "--get", "estim.probe", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="estim.probe",
                    GIT_CONFIG_VALUE_0="kept")
    assert (out.returncode, out.stdout) == (0, "kept\n")


def test_commits_and_merges_are_by_the_bot(agent):
    repo = agent.repo()
    agent.git("switch", "-q", "-c", "side", cwd=repo)
    agent.git("commit", "-q", "--allow-empty", "-m", "by the owner", cwd=repo)
    agent.git("switch", "-q", "main", cwd=repo)
    assert agent.run("git", "commit", "-q", "--allow-empty", "-m", "one", cwd=repo).returncode == 0
    assert agent.run("git", "merge", "-q", "--no-ff", "-m", "merge", "side", cwd=repo).returncode == 0
    by = agent.git("log", "-2", "--format=%an <%ae>|%cn <%ce>", cwd=repo).splitlines()
    assert by == [f"{BOT}|{BOT}"] * 2


@pytest.mark.parametrize("case", ["command fails", "push fails", "GitHub refuses", "GitHub fails", "traced"])
def test_no_output_of_the_tool_holds_the_token_the_sign_in_or_the_key(agent, case):
    repo, token = agent.repo(), agent.token
    if case == "GitHub refuses":
        agent.answer.update(status=401, body=lambda asked: {"message": "Bad credentials", "asked": dict(asked)})
    if case == "GitHub fails":
        agent.answer.update(status=500, body="<html>busy</html>")
    push = ["git", "push", "https://127.0.0.1:1/estim-os.git", "HEAD"]
    argv, env = {"command fails": (["false"], {}), "push fails": (push, {}),
                 "traced": (push, {"SHELLOPTS": "xtrace", "GIT_TRACE": "1", "GIT_CURL_VERBOSE": "1"})
                 }.get(case, (["true"], {}))
    out = agent.run(*argv, cwd=repo, **env)
    assert out.returncode != 0
    told = out.stdout + out.stderr
    key_lines = [line for line in agent.key.read_text().splitlines() if not line.startswith("-----")]
    assert token not in told and sign_in(agent) not in told and not any(line in told for line in key_lines)


def test_github_refusing_the_sign_in_is_told_in_one_line(agent):
    agent.answer.update(status=401, body={"message": "A JSON web token could not be decoded"})
    out = agent.run("touch", "ran")
    assert refused_in_one_line(out) and "HTTP 401" in out.stderr and "could not be decoded" in out.stderr
    assert not (agent.tmp / "ran").exists()


@pytest.mark.parametrize("case", ["missing", "no key", "a public key", "0o644", "0o640", "0o604", "0o700",
                                  "0o644 whose mode stat cannot read"])
def test_a_key_that_is_missing_is_no_key_or_can_be_read_by_others_is_refused(agent, keys, case):
    if case.endswith("cannot read"):
        agent.stub("stat", "exit 1")
        agent.key.chmod(0o644)
    elif case == "missing":
        agent.key.unlink()
    elif case == "no key":
        agent.key.write_text("not a key\n")
    elif case == "a public key":
        agent.key.write_text((keys / "public.pem").read_text())
    else:
        agent.key.chmod(int(case, 8))
    out = agent.run("touch", "ran")
    assert refused_in_one_line(out) and str(agent.key) in out.stderr
    assert agent.ran("curl") is None and agent.seen == [] and not (agent.tmp / "ran").exists()


@pytest.mark.parametrize("mode", [0o600, 0o400], ids=oct)
def test_a_key_only_its_owner_reads_is_used(agent, mode):
    agent.key.chmod(mode)
    assert agent.run("touch", "ran").returncode == 0 and (agent.tmp / "ran").exists()


@pytest.mark.parametrize("remote", ["ssh://git@127.0.0.1/estim-os.git", "git@127.0.0.1:estim-os.git", "http", "file"])
def test_a_remote_that_is_not_https_is_refused(agent, remote):
    repo, bare = agent.repo(), agent.tmp / "bare.git"
    agent.git("init", "-q", "--bare", str(bare), cwd=agent.tmp)
    agent.stub("ssh", "exit 1")
    url = {"http": f"{agent.api}/estim-os.git", "file": str(bare)}.get(remote, remote)
    out = agent.run("git", "push", url, "HEAD:refs/heads/side", cwd=repo)
    assert refused_in_one_line(out) and "not allowed" in out.stderr
    assert agent.ran("ssh") is None
    assert [r["method"] for r in agent.seen] == ["POST"] and agent.git("branch", cwd=bare) == ""


@pytest.mark.parametrize("api", ["https://api.github.com.elsewhere.example", "https://elsewhere.example",
                                 "http://127.0.0.1:1@elsewhere.example", "{stand-in}/elsewhere"])
def test_the_sign_in_goes_only_to_github_or_a_stand_in_here(agent, api):
    out = agent.run("touch", "ran", ESTIM_AGENT_API=api.replace("{stand-in}", agent.api))
    assert refused_in_one_line(out) and "the sign-in goes only to" in out.stderr
    assert agent.ran("curl") is None and agent.seen == [] and not (agent.tmp / "ran").exists()
