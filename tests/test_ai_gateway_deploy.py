"""ai_gateway/deploy.sh, which .github/workflows/ai-gateway-deploy.yml runs on a merge to main for the development AI
gateway and by hand for the production one, ai_gateway/golive.sh,
the owner's one run that grants it and deploys with it, and ai_gateway/golive-dev.sh, which makes the development AI
gateway beside the production one and gives GitHub its address and token, run for real against
tests/standin_gcloud.py: Cloud Run, Firestore's databases, Artifact Registry, docker and gh in a file, where a deploy
runs the image's own serve.py with the service's settings at the service's address, beside the cloud of
ai_gateway/fake.py. tools/dev-gateway.sh, which brings that address and token to a developer's machine through
.github/workflows/dev-gateway.yml, runs against the same stand-in, which runs the workflow's step as GitHub would.
gcloud itself, with no account, checks the words of every call they make. No test here reaches the real Cloud Run: the
first deploy from GitHub after the owner's run is its proof (ai_gateway/README.md, Deploy)."""
import concurrent.futures
import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / ".github" / "workflows" / "ai-gateway-deploy.yml"
TRY = ROOT / ".github" / "workflows" / "ai-gateway-image.yml"
ID = "secret-project-4471"    # the project, which no public log may name
NUMBER = "880011223344"
REPOSITORY = 913422671    # as GitHub gives the id of example/estim-os
ACCESS = "the-access-token-7c2a"    # the token gcloud gives the one it is signed in as
SA = f"ai-gateway@{ID}.iam.gserviceaccount.com"
DEPLOYER = f"ai-gateway-deploy@{ID}.iam.gserviceaccount.com"
BUILDER = f"serviceAccount:{NUMBER}-compute@developer.gserviceaccount.com"    # the project's Compute Engine default
POOL = f"projects/{NUMBER}/locations/global/workloadIdentityPools/github"
SAMPLE = "us-docker.pkg.dev/cloudrun/container/hello"
CALLER, PAGE_KEY, GITHUB_TOKEN = "caller-token-0d41", "page-key-of-the-owner-5e2f", "github-token-91aa"
DEV_CALLER, DEV_PAGE_KEY = "dev-caller-token-3b7e", "dev-page-key-of-the-owner-8c19"    # the development AI gateway's
GATEWAYS = ("ai-gateway", "ai-gateway-dev")    # production, which a start by hand names, then development, a merge's
# The credentials file google-github-actions/auth writes, in its shape.
CREDENTIALS = json.dumps({
    "type": "external_account", "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
    "audience": f"//iam.googleapis.com/{POOL}/providers/estim-os-main", "token_url": "https://sts.googleapis.com/v1/token",
    "service_account_impersonation_url": "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/"
                                         f"{DEPLOYER}:generateAccessToken",
    "credential_source": {"url": "http://127.0.0.1:9/token", "headers": {"Authorization": "Bearer not-a-token"},
                          "format": {"type": "json", "subject_token_field_name": "value"}}})
SHELL = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c"]    # as a run step's shell on GitHub


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def cloud() -> Iterator[str]:
    """ai_gateway/fake.py on a port of its own: the Firestore, Cloud Storage and metadata server the AI gateway asks."""
    port = free_port()
    child = subprocess.Popen([sys.executable, "-I", str(ROOT / "ai_gateway" / "fake.py"), str(port)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=1):
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    child.kill()
    child.wait()


def live(cloud: str) -> dict[str, str]:
    """The settings of a live AI gateway, its limits, its keys and the cloud it asks."""
    return {"AI_GATEWAY_TOKEN": CALLER, "PAGE_KEY": PAGE_KEY, "GITHUB_TOKEN": GITHUB_TOKEN,
            "GITHUB_REPO": "example/estim-os", "GOOGLE_CLOUD_PROJECT": ID, "VERTEX_LOCATION": "eu",
            "FILES_BUCKET": f"{ID}-ai-gateway-files", "DAY_LIMIT_USD": "5", "MONTH_LIMIT_USD": "50",
            "DAY_STEP_USD": "1", "FIRESTORE_HOST": cloud, "STORAGE_HOST": cloud, "VERTEX_HOST": cloud,
            "GITHUB_API": cloud, "TOKEN_URL": f"{cloud}/computeMetadata/v1/token"}


def dev(settings: dict[str, str]) -> dict[str, str]:
    """The development AI gateway's settings beside the production one's: its own caller's token, page key and
    counts."""
    return settings | {"AI_GATEWAY_TOKEN": DEV_CALLER, "PAGE_KEY": DEV_PAGE_KEY, "FIRESTORE_DATABASE": "ai-gateway-dev"}


def in_kronor(cloud: str) -> dict[str, str]:
    """The settings of the live AI gateway while the code before this one ran, which counted in kronor."""
    return ({k: v for k, v in live(cloud).items() if not k.endswith("_USD")}
            | {"DAY_LIMIT": "50", "MONTH_LIMIT": "500", "DAY_STEP": "10", "SEK_PER_USD": "10.5"})


def project(settings: dict | None, development: dict | None = None, provider: bool = True, **gateway) -> dict:
    """The project for the stand-in: the service ai-gateway with the settings and its Firestore database, or neither
    when they are None, and the service ai-gateway-dev with the development settings and its database, or neither;
    each on Google's sample container. GitHub's log-in to Google, the provider estim-os-main, is there when provider is
    true."""
    made = {"issuer": "https://token.actions.githubusercontent.com"} if provider else None
    services = {name: {"settings": given, "image": SAMPLE, "account": SA, "port": free_port(), "pid": None}
                for name, given in zip(GATEWAYS, (settings, development), strict=True) if given is not None}
    return {"made": True, "number": NUMBER, "github": REPOSITORY, "provider": made,
            "gateway": {"services": services, "databases": list(services), "images": {}, "pids": [],
                        "repository": True, "account": True, "access": ACCESS} | gateway}


@pytest.fixture
def google(tmp_path) -> Iterator[Path]:
    """The stand-in's folder; every AI gateway the stand-in started there is stopped at the end."""
    here = tmp_path / "google"
    (here / "tmp").mkdir(parents=True)
    (here / "data").mkdir()
    yield here
    if (here / "project.json").exists():
        for pid in json.loads((here / "project.json").read_text())["gateway"]["pids"]:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


def git(repo: Path, *args: str) -> str:
    who = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(repo), "GIT_CONFIG_NOSYSTEM": "1", **who}
                          ).stdout.strip()


@pytest.fixture
def clone(tmp_path) -> tuple[Path, Path]:
    """A clone of GitHub's copy, on main, with ai_gateway/ as it is here and deploy/known.sh, which its golive.sh
    reads, committed and pushed, and a folder first on the PATH with the stand-ins of gcloud, docker and gh."""
    repo, bin_ = tmp_path / "estim-os", tmp_path / "bin"
    (repo / "ai_gateway").mkdir(parents=True)
    (repo / "deploy").mkdir()
    bin_.mkdir()
    shutil.copy2(ROOT / "deploy" / "known.sh", repo / "deploy")
    for name in ("serve.py", "model_prices.json", "Dockerfile", "build.sh", "deploy.sh", "golive.sh", "golive-dev.sh",
                 "try.sh"):
        shutil.copy2(ROOT / "ai_gateway" / name, repo / "ai_gateway")
    git(repo, "init", "-q", "--initial-branch=main")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "first")
    git(tmp_path, "init", "-q", "--bare", "--initial-branch=main", str(tmp_path / "github.git"))
    git(repo, "remote", "add", "origin", str(tmp_path / "github.git"))
    git(repo, "push", "-q", "origin", "main")
    standin = f"{shlex.quote(sys.executable)} -I {shlex.quote(str(ROOT / 'tests' / 'standin_gcloud.py'))}"
    for name, head in [("gcloud", ""), ("docker", "docker "), ("gh", "gh ")]:
        (bin_ / name).write_text(f'#!/bin/sh\nexec {standin} {head}"$@"\n')
        (bin_ / name).chmod(0o755)
    return repo, bin_


def calls(google: Path) -> list[list[str]]:
    noted = google / "calls.jsonl"
    return [json.loads(line) for line in noted.read_text().splitlines()] if noted.exists() else []


def state(google: Path) -> dict:
    return json.loads((google / "project.json").read_text())


def served(google: Path, name: str = "ai-gateway") -> dict:
    """The Cloud Run service of that name: its settings, image, identity and port."""
    return state(google)["gateway"]["services"][name]


def change(google: Path, **gateway) -> None:
    now = state(google)
    now["gateway"] |= gateway
    (google / "project.json").write_text(json.dumps(now))


def environment(clone: tuple[Path, Path], google: Path, **settings: str) -> dict[str, str]:
    return {"PATH": f"{clone[1]}:/usr/bin:/bin", "HOME": str(google), "TMPDIR": str(google / "tmp"),
            "STANDIN": str(google), "STANDIN_PROJECT": ID, **settings}


def from_github(clone: tuple[Path, Path], google: Path, event: str = "",
                **settings: str) -> tuple[subprocess.CompletedProcess, list]:
    """The workflow's step that runs deploy.sh, in the clone as in GitHub's checkout of main, with the deploy account's
    credentials file and the project from the Actions secret, and the AI gateway the workflow names for that event: the
    development one for a push, the production one for a start by hand. With no event it names both, production first,
    which holds deploy.sh for more than one; gives the run and the words of each call it made."""
    [step] = re.findall(r"^\s+- run: (ai_gateway/.+)$", FLOW.read_text(), re.M)
    [(merged, by_hand)] = re.findall(r"^\s+TO: \$\{\{ github\.event_name == 'push' && '([^']+)' \|\| '([^']+)' \}\}$",
                                     FLOW.read_text(), re.M)
    assert (merged, by_hand) == GATEWAYS[::-1]
    settings = {"TO": {"push": merged, "workflow_dispatch": by_hand, "": " ".join(GATEWAYS)}[event]} | settings
    (google / "gha-creds-1.json").write_text(CREDENTIALS)
    before = len(calls(google))
    env = environment(clone, google, CREDENTIALS=str(google / "gha-creds-1.json"), PROJECT=ID, GITHUB_ACTIONS="true")
    run = subprocess.run([*SHELL, step], cwd=clone[0], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                         env=env | settings)
    return run, calls(google)[before:]


def tried(clone: tuple[Path, Path], google: Path) -> tuple[subprocess.CompletedProcess, list]:
    """The step of the workflow ai-gateway-image, which the workflow check runs too, in the clone."""
    [step] = re.findall(r"^\s+- run: (ai_gateway/\S+)$", TRY.read_text(), re.M)
    assert f"      - run: {step}    #" in (ROOT / ".github" / "workflows" / "check.yml").read_text()
    before = len(calls(google))
    run = subprocess.run([*SHELL, step], cwd=clone[0], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                         env=environment(clone, google))
    return run, calls(google)[before:]


def golive(clone: tuple[Path, Path], google: Path, answers: str = "", script: str = "golive.sh",
           **settings: str) -> tuple[subprocess.CompletedProcess, list]:
    """ai_gateway/golive.sh, or another of its scripts, as the owner runs it in Cloud Shell, with the answers on
    stdin and the settings in its environment."""
    before = len(calls(google))
    run = subprocess.run(["bash", str(clone[0] / "ai_gateway" / script)], capture_output=True, text=True,
                         input=answers, env=environment(clone, google, GOOGLE_CLOUD_PROJECT=ID,
                                                        ESTIM_DATA=str(google / "data"), **settings))
    return run, calls(google)[before:]


def ask(google: Path, path: str, token: str | None = None, name: str = "ai-gateway",
        body: dict | None = None) -> tuple[int, str]:
    """What the AI gateway of that name, as the stand-in runs it, answers at the path, to a POST of the body if one
    is given."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    request = urllib.request.Request(f"http://127.0.0.1:{served(google, name)['port']}{path}", headers=headers,
                                     data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(request, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def options(words: list[str]) -> dict[str, str]:
    return {name: value for name, _, value in (w.partition("=") for w in words if w.startswith("--"))}


@pytest.fixture
def running(clone, google, cloud) -> str:
    """The live AI gateways with their settings, production and development, on which a first deploy has put the
    clone's commit."""
    (google / "project.json").write_text(json.dumps(project(live(cloud), dev(live(cloud)))))
    first, _ = from_github(clone, google)
    assert first.returncode == 0, first.stderr
    return git(clone[0], "rev-parse", "HEAD")


def merge(clone: tuple[Path, Path], change_to: str | None = None) -> str:
    """A new commit on main, on GitHub too, with serve.py changed to the text if one is given; gives the commit."""
    if change_to is not None:
        (clone[0] / "ai_gateway" / "serve.py").write_text(change_to)
        git(clone[0], "add", ".")
    git(clone[0], "commit", "-qm", "next", "--allow-empty")
    git(clone[0], "push", "-q", "origin", "HEAD:main")
    return git(clone[0], "rev-parse", "HEAD")


def test_a_merge_puts_its_commit_on_the_development_ai_gateway_and_leaves_the_production_one(clone, google, running):
    """Development work reaches the production AI gateway only by a start by hand, never by a merge."""
    before = ask(google, "/version")
    commit = merge(clone)
    run, made = from_github(clone, google, event="push")
    assert run.returncode == 0, run.stderr
    assert run.stdout == f"deploy.sh: {commit} answers on ai-gateway-dev.\n" and run.stderr == ""
    assert [c[2] for c in made if c[:2] == ["run", "deploy"]] == ["ai-gateway-dev"]
    assert ask(google, "/version") == before != (200, commit)


def test_a_start_by_hand_puts_main_on_the_production_ai_gateway_and_leaves_the_development_one(clone, google, running):
    """Each kind of run reaches one AI gateway and waits in a group of its own, so neither takes the other's place
    while it waits and no two runs deploy one AI gateway at once."""
    before = ask(google, "/version", name="ai-gateway-dev")
    commit = merge(clone)
    run, made = from_github(clone, google, event="workflow_dispatch")
    assert run.returncode == 0, run.stderr
    assert run.stdout == f"deploy.sh: {commit} answers on ai-gateway.\n" and run.stderr == ""
    assert [c[2] for c in made if c[:2] == ["run", "deploy"]] == ["ai-gateway"]
    assert ask(google, "/version", name="ai-gateway-dev") == before != (200, commit)
    assert "  group: ai-gateway-deploy-${{ github.ref }}-${{ github.event_name }}\n" in FLOW.read_text()


def test_a_deploy_puts_its_commit_on_each_ai_gateway_named_from_one_image_with_every_setting_as_it_was(clone, google,
                                                                                                     running):
    settings = {name: served(google, name)["settings"] for name in GATEWAYS}
    commit = merge(clone)
    run, made = from_github(clone, google)
    assert run.returncode == 0, run.stderr
    assert run.stdout == (f"deploy.sh: {commit} answers on ai-gateway.\n"
                          f"deploy.sh: {commit} answers on ai-gateway-dev.\n") and run.stderr == ""
    image = f"europe-north1-docker.pkg.dev/{ID}/ai-gateway/ai-gateway:{commit}"
    inside = ["--region=europe-north1", f"--project={ID}", "--quiet"]
    token, login = ["auth", "print-access-token"], ["docker", "login", "--username=oauth2accesstoken",
                                                    "--password-stdin", "https://europe-north1-docker.pkg.dev"]
    assert sorted(made[1:3]) == sorted([token, login])    # a pipeline: both run at once
    assert made[:1] + made[3:] == [["auth", "login", f"--cred-file={google}/gha-creds-1.json", "--quiet"],
                    ["docker", "build", "--platform=linux/amd64", f"--build-arg=COMMIT={commit}", f"--tag={image}",
                     "-"],
                    ["docker", "push", image],
                    ["run", "services", "describe", "ai-gateway", "--format=value(status.url)", *inside],
                    ["run", "deploy", "ai-gateway", f"--image={image}", *inside],
                    ["run", "services", "describe", "ai-gateway-dev", "--format=value(status.url)", *inside],
                    ["run", "deploy", "ai-gateway-dev", f"--image={image}", *inside]]
    for name in GATEWAYS:
        assert served(google, name)["settings"] == settings[name] and served(google, name)["image"] == image
        assert ask(google, "/version", name=name) == (200, commit)
    # The new code takes each AI gateway's caller's token as the one before did, and its files are where they were.
    for name, caller in zip(GATEWAYS, (CALLER, DEV_CALLER), strict=True):
        assert ask(google, f"/files/{'0' * 64}", name=name)[0] == 401
        assert ask(google, f"/files/{'0' * 64}", caller, name=name)[0] == 404
    assert list((google / "tmp").iterdir()) == []    # docker's log-in, with the token, is gone with the run


def test_the_image_is_the_commits_own_files_and_not_what_the_checkout_holds_besides(clone, google, running):
    (clone[0] / "ai_gateway" / "serve.py").write_text("raise SystemExit('not committed')\n")
    run, _ = from_github(clone, google)
    assert run.returncode == 0, run.stderr
    assert [ask(google, "/version", name=name) for name in GATEWAYS] == [(200, running)] * 2


def test_the_deploy_names_the_image_and_no_setting_token_or_limit(clone, google, running):
    """The limits, the keys and the tokens are settings of the service. Cloud Run's deploy changes only what its words
    name, so a deploy whose words name only the image changes no setting."""
    merge(clone)
    _, made = from_github(clone, google)
    changing = [c for c in made if c[:2] in (["run", "deploy"], ["run", "services"]) and c[2] != "describe"]
    assert [sorted(options(c)) for c in changing] == [["--image", "--project", "--quiet", "--region"]] * 2
    assert [w for c in made for w in c if w.startswith("--") and "env" in w] == []


BROKEN = "raise SystemExit('this code does not start')\n"


@pytest.mark.parametrize(("change_to", "fault", "said"), [
    (None, {"stuck": True}, "Cloud Run took the image, but ai-gateway answers with {before}, not {commit}: "
     "Cloud Run, ai-gateway, Revisions shows where its traffic goes"),
    (None, {"down": True}, "Cloud Run took the image, but ai-gateway did not answer /version"),
    (BROKEN, {}, "Cloud Run did not take the image, so ai-gateway runs as it did: Cloud Run, ai-gateway, "
     "Revisions says why"),
    (None, {"repository": False}, "docker did not push the image to the repository ai-gateway, so nothing ran"),
    (None, {"denied": True}, "Google gave no token, or Artifact Registry did not take it, so nothing ran"),
], ids=["traffic-stays", "nothing-answers", "code-does-not-start", "no-repository", "token-refused"])
def test_a_deploy_whose_new_code_does_not_answer_is_red_and_says_why_in_one_line(clone, google, running, change_to,
                                                                                fault, said):
    commit = merge(clone, change_to)
    change(google, **fault)
    run, _ = from_github(clone, google)
    assert run.returncode == 1
    assert run.stdout == ""
    assert run.stderr == f"deploy.sh: {said.format(before=running, commit=commit)}\n"
    if not fault.get("down"):
        assert ask(google, "/version") == (200, running)
    # Development gets nothing while production does not answer the new commit.
    assert ask(google, "/version", name="ai-gateway-dev") == (200, running)


def test_each_pull_request_and_main_build_the_image_as_the_deploy_does_and_start_it_until_it_answers_its_commit(
        clone, google, running):
    """So the first build and start of a change is never a deploy, nor the owner's one run."""
    [deployed] = [c for c in calls(google) if c[:2] == ["docker", "build"]]
    run, made = tried(clone, google)    # on the commit the deploy put on the AI gateway
    assert run.returncode == 0, run.stderr
    assert run.stdout.endswith(f"try.sh: the image of {running} starts and answers /version with its commit.\n")
    [built] = [c for c in made if c[:2] == ["docker", "build"]]
    untagged = [[w for w in c if not w.startswith("--tag=")] for c in [built, deployed]]
    assert untagged[0] == untagged[1] and f"--build-arg=COMMIT={running}" in built
    [started] = [c for c in made if c[:2] == ["docker", "run"]]
    assert not {CALLER, PAGE_KEY, GITHUB_TOKEN, ID} & {w.partition("=")[2].partition("=")[2] for w in started}
    assert [c[0] for c in made if c[0] != "docker"] == []    # no gcloud, no gh: nothing reaches Google or GitHub
    assert [c[1] for c in made if c[1] in ("push", "login")] == []
    assert [c[:2] for c in made][-1] == ["docker", "rm"] and state(google)["gateway"]["containers"] == {}
    assert ask(google, "/version") == (200, running)    # the live AI gateway is as it was


@pytest.mark.parametrize(("dockerfile", "serve", "said"), [
    ("ENV AI_GATEWAY_COMMIT=$COMMIT", None, "the image of {commit} answers /version with '', not its commit"),
    (None, 'NEEDS = ("A_NEW_SETTING", ', "the image of {commit}, started with made-up settings, did not answer "
     "/version; its last lines are above"),
], ids=["image-without-its-commit", "code-does-not-start"])
def test_the_image_check_is_red_and_says_why_unless_the_image_starts_and_answers_its_own_commit(clone, google,
                                                                                               dockerfile, serve, said):
    (google / "project.json").write_text(json.dumps(project(None)))
    if dockerfile:
        path = clone[0] / "ai_gateway" / "Dockerfile"
        path.write_text(path.read_text().replace(dockerfile, ""))
    if serve:
        path = clone[0] / "ai_gateway" / "serve.py"
        path.write_text(path.read_text().replace("NEEDS = (", serve, 1))
    git(clone[0], "add", ".")
    commit = merge(clone)
    started = time.monotonic()
    run, made = tried(clone, google)
    assert run.returncode == 1
    assert run.stderr.endswith(f"try.sh: {said.format(commit=commit)}\n")
    if serve:
        assert "the AI gateway needs A_NEW_SETTING" in run.stderr    # what the code said, from the container's log
        assert time.monotonic() - started < 15    # it does not wait out its time when the code has stopped
    assert [c[:2] for c in made][-1] == ["docker", "rm"] and state(google)["gateway"]["containers"] == {}


def test_a_run_without_the_accounts_credentials_or_a_project_changes_nothing(clone, google, running):
    for settings, said in [({"CREDENTIALS": str(google / "none.json")},
                            "gcloud did not take the deploy account's credentials, so nothing ran"),
                           ({"PROJECT": ""}, "no project in $PROJECT, so nothing ran")]:
        run, made = from_github(clone, google, **settings)
        assert (run.returncode, run.stdout, run.stderr) == (1, "", f"deploy.sh: {said}\n")
        assert [c for c in made if c[0] != "auth"] == []


@pytest.mark.parametrize("fault", [{}, {"stuck": True}, {"down": True}, {"repository": False}])
def test_nothing_google_or_docker_says_and_no_token_reaches_the_public_log(clone, google, running, fault):
    merge(clone)
    change(google, **fault)
    run, _ = from_github(clone, google)
    private = [ID, NUMBER, ACCESS, DEPLOYER, CALLER, PAGE_KEY, GITHUB_TOKEN, DEV_CALLER, DEV_PAGE_KEY,
               *(f"127.0.0.1:{served(google, name)['port']}" for name in GATEWAYS)]
    assert [s for s in private if s in run.stdout + run.stderr] == []


def grants(made: list[list[str]]) -> list[tuple[str, str, str]]:
    """Each grant of the calls as (on what, role, to whom)."""
    out = []
    for c in made:
        if "add-iam-policy-binding" in c:
            o = options(c)
            on = " ".join(w for w in c[:c.index("add-iam-policy-binding") + 2] if w != "add-iam-policy-binding")
            out.append((on, o["--role"], o["--member"]))
    return sorted(out)


AS_DEPLOYER = f"serviceAccount:{DEPLOYER}"
# What a deploy of an image needs, each on its one resource, and GitHub's log-in: a run on main of the repository, by
# its id, through the provider estim-os-main and its condition.
TO_DEPLOYER = sorted([
    ("run services ai-gateway", "roles/run.developer", AS_DEPLOYER),
    ("artifacts repositories ai-gateway", "roles/artifactregistry.writer", AS_DEPLOYER),
    (f"iam service-accounts {SA}", "roles/iam.serviceAccountUser", AS_DEPLOYER),
    (f"iam service-accounts {DEPLOYER}", "roles/iam.workloadIdentityUser",
     f"principalSet://iam.googleapis.com/{POOL}/attribute.repository_id/{REPOSITORY}"),
])


# A model request of the reader's shape (ai_gateway/README.md, How a request goes), which the fake model answers.
ASKING = {"contents": [{"role": "user", "parts": [{"text": "Vilka kablar?"}]}],
          "generationConfig": {"maxOutputTokens": 64}}


def spent_today(cloud: str) -> dict[str, float]:
    """What each AI gateway's Firestore database, in the fake cloud, holds as spent today."""
    token = urllib.request.Request(f"{cloud}/computeMetadata/v1/token", headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(token, timeout=5) as r:
        bearer = {"Authorization": f"Bearer {json.load(r)['access_token']}"}
    day = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")
    out = {}
    for database in GATEWAYS:
        url = f"{cloud}/v1/projects/{ID}/databases/{database}/documents/days/{day}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=bearer), timeout=5) as r:
                out[database] = float(next(iter(json.load(r)["fields"]["spent_usd"].values())))
        except urllib.error.HTTPError as e:
            assert e.code == 404
            out[database] = 0.0
    return out


def test_before_golive_dev_sh_a_deploy_of_both_puts_its_commit_on_production_and_is_red_for_development(clone, google,
                                                                                             cloud):
    """Production first, so the development AI gateway, missing or broken, never keeps code from production."""
    (google / "project.json").write_text(json.dumps(project(live(cloud))))
    run, made = from_github(clone, google)
    commit = git(clone[0], "rev-parse", "HEAD")
    assert (run.returncode, run.stdout) == (1, f"deploy.sh: {commit} answers on ai-gateway.\n")
    assert run.stderr == ("deploy.sh: Cloud Run shows this account no AI gateway ai-gateway-dev, so it got nothing: "
                          "ai_gateway/README.md, Two AI gateways\n")
    assert ask(google, "/version") == (200, commit) and "ai-gateway-dev" not in state(google)["gateway"]["services"]
    assert [c[2] for c in made if c[:2] == ["run", "deploy"]] == ["ai-gateway"]


def test_golive_dev_sh_makes_the_development_ai_gateway_beside_production_and_each_refuses_the_others_token(
        clone, google, cloud):
    """The development AI gateway runs production's image with production's settings, its limits among them, but its
    own caller's token, page key and counts, and production stays as it was. A model request with the development
    token is refused by production and one with production's token is taken, and the other way round; what one counts
    is not on the other's count."""
    (google / "project.json").write_text(json.dumps(project(live(cloud))))
    from_github(clone, google)    # production has the clone's commit; development is not there yet
    production = served(google)
    run, made = golive(clone, google, script="golive-dev.sh")
    assert run.returncode == 0, run.stderr
    development = served(google, "ai-gateway-dev")
    ours, theirs = production["settings"], development["settings"]
    assert {k for k in ours | theirs if ours.get(k) != theirs.get(k)} == {"AI_GATEWAY_TOKEN", "PAGE_KEY",
                                                                          "FIRESTORE_DATABASE"}
    assert [theirs[k] for k in ("DAY_LIMIT_USD", "MONTH_LIMIT_USD", "DAY_STEP_USD")] == ["5", "50", "1"]
    assert theirs["FIRESTORE_DATABASE"] == "ai-gateway-dev"
    assert state(google)["gateway"]["databases"] == ["ai-gateway", "ai-gateway-dev"]
    made_up = theirs["AI_GATEWAY_TOKEN"]
    assert re.fullmatch("[0-9a-f]{64}", made_up) and re.fullmatch("[0-9a-f]{64}", theirs["PAGE_KEY"])
    assert made_up != theirs["PAGE_KEY"]
    assert (development["image"], development["account"]) == (production["image"], SA)
    assert served(google) == production
    assert ("run services ai-gateway-dev", "roles/run.developer", AS_DEPLOYER) in grants(made)
    assert [s for s in (made_up, theirs["PAGE_KEY"], CALLER, PAGE_KEY) if s in run.stdout + run.stderr] == []

    before = spent_today(cloud)
    assert ask(google, "/generate/gemini-4-neon", made_up, body=ASKING)[0] == 401
    assert ask(google, "/generate/gemini-4-neon", CALLER, name="ai-gateway-dev", body=ASKING)[0] == 401
    assert spent_today(cloud) == before
    assert ask(google, "/generate/gemini-4-neon", made_up, name="ai-gateway-dev", body=ASKING)[0] == 200
    after = spent_today(cloud)
    assert after["ai-gateway"] == before["ai-gateway"] and after["ai-gateway-dev"] > before["ai-gateway-dev"]
    assert ask(google, "/generate/gemini-4-neon", CALLER, body=ASKING)[0] == 200
    last = spent_today(cloud)
    assert last["ai-gateway"] > after["ai-gateway"] and last["ai-gateway-dev"] == after["ai-gateway-dev"]

    again, made = golive(clone, google, script="golive-dev.sh")
    assert again.returncode == 0, again.stderr
    assert [c for c in made if "create" in c or c[:2] == ["run", "deploy"]] == []
    assert served(google, "ai-gateway-dev") == development
    commit = merge(clone)
    merged, _ = from_github(clone, google)
    assert merged.returncode == 0, merged.stderr
    assert [ask(google, "/version", name=name) for name in GATEWAYS] == [(200, commit)] * 2


def developer(clone: tuple[Path, Path], google: Path) -> subprocess.CompletedProcess:
    """tools/dev-gateway.sh as a developer runs it, with gh signed in, on the data folder of the stand-in's folder."""
    return subprocess.run(["bash", str(ROOT / "tools" / "dev-gateway.sh")], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=environment(clone, google, ESTIM_DATA=str(google / "data")))


def on_github(google: Path, url: str, token: str) -> None:
    """The Actions variable AI_GATEWAY_URL and secret AI_GATEWAY_TOKEN, as an admin set them."""
    now = state(google)
    now["variables"], now["secrets"] = {"AI_GATEWAY_URL": url}, {"AI_GATEWAY_TOKEN": token}
    (google / "project.json").write_text(json.dumps(now))


KEPT = f"GOOGLE_CLOUD_PROJECT={ID}\nAI_GATEWAY_URL=http://127.0.0.1:9\nAI_GATEWAY_TOKEN=kept-token-55e0\n"


def test_a_developers_machine_gets_the_development_ai_gateways_address_and_token_and_nothing_shows_the_token(
        clone, google, running):
    """golive-dev.sh gives GitHub the development AI gateway's address and token, the token on stdin, and
    tools/dev-gateway.sh brings them to a developer's .env through .github/workflows/dev-gateway.yml, sealed with a key
    that never leaves the machine. The token is in no output, in no word of a call and in no artifact; the rest of .env
    stays, and the line that was there before goes."""
    beside, _ = golive(clone, google, script="golive-dev.sh")
    assert beside.returncode == 0, beside.stderr
    url = f"http://127.0.0.1:{served(google, 'ai-gateway-dev')['port']}"
    assert (state(google)["variables"], state(google)["secrets"]) == ({"AI_GATEWAY_URL": url},
                                                                      {"AI_GATEWAY_TOKEN": DEV_CALLER})
    (google / "data" / ".env").write_text(KEPT)
    run = developer(clone, google)
    assert run.returncode == 0, run.stderr
    assert run.stdout == (f"dev-gateway.sh: {google / 'data' / '.env'} asks the development AI gateway, "
                          "ai-gateway-dev, with its token, which was shown nowhere.\n")
    assert (google / "data" / ".env").read_text() == (f"GOOGLE_CLOUD_PROJECT={ID}\nAI_GATEWAY_URL={url}\n"
                                                      f"AI_GATEWAY_TOKEN={DEV_CALLER}\n")
    assert stat.S_IMODE((google / "data" / ".env").stat().st_mode) == 0o600
    [dispatched] = state(google)["runs"]
    assert dispatched["ok"] and list(dispatched["artifacts"]) == ["sealed"]
    shown = beside.stdout + beside.stderr + run.stdout + run.stderr + json.dumps(calls(google)) + json.dumps(dispatched)
    assert DEV_CALLER not in shown and CALLER not in shown
    assert list((google / "tmp").iterdir()) == []    # the key pair and what it opened are gone


@pytest.mark.parametrize(("gateway", "token", "named"), [
    ("ai-gateway", CALLER, "ai-gateway"),
    ("ai-gateway-dev", CALLER, "no name"),
    ("ai-gateway", DEV_CALLER, "no name"),
], ids=["production-as-github-held-it-before-golive-dev", "productions-token", "productions-address"])
def test_a_developers_machine_takes_no_production_address_or_token_and_keeps_its_env_as_it_was(
        clone, google, running, gateway, token, named):
    """What GitHub holds is written only when the AI gateway at its address names itself ai-gateway-dev to its token,
    and each AI gateway refuses the other's token: production's address or token, or both, never reach .env."""
    on_github(google, f"http://127.0.0.1:{served(google, gateway)['port']}", token)
    (google / "data" / ".env").write_text(KEPT)
    run = developer(clone, google)
    assert run.returncode == 1
    assert run.stderr == (f"dev-gateway.sh: the AI gateway at GitHub's AI_GATEWAY_URL answers GitHub's "
                          f"AI_GATEWAY_TOKEN with {named}, not ai-gateway-dev, so {google / 'data' / '.env'} stays as "
                          "it was: ai_gateway/golive-dev.sh sets the two (ai_gateway/README.md, Two AI gateways)\n")
    assert (google / "data" / ".env").read_text() == KEPT
    assert token not in run.stdout + run.stderr


def test_the_one_run_on_the_live_ai_gateway_grants_the_deploy_from_github_and_deploys_with_the_same_script(
        clone, google, cloud):
    settings = live(cloud)
    (google / "project.json").write_text(json.dumps(project(settings, repository=False, account=False,
                                                            builder=BUILDER)))
    run, made = golive(clone, google)
    assert run.returncode == 0, run.stderr
    commit = git(clone[0], "rev-parse", "HEAD")
    assert f"deploy.sh: {commit} answers on ai-gateway.\n" in run.stdout
    assert ask(google, "/version") == (200, commit)
    assert [g for g in grants(made) if DEPLOYER in g[0] + g[2]] == TO_DEPLOYER
    assert state(google)["variables"] == {"AI_GATEWAY_DEPLOY": "on"}
    assert "vars.AI_GATEWAY_DEPLOY == 'on'" in FLOW.read_text()
    after = state(google)["gateway"]
    assert served(google)["settings"] == settings and after["repository"] and after["account"]
    assert after["cleanup"] == {"dry run": False, "policies": KEEP_NEWEST}
    # One way code reaches the AI gateway: the image deploy.sh builds. golive.sh sets settings and builds nothing.
    assert [c for c in made if c[:2] == ["run", "deploy"]] == [
        ["run", "deploy", "ai-gateway", f"--image={served(google)['image']}", "--region=europe-north1",
         f"--project={ID}", "--quiet"]]
    assert [w for c in made for w in c if w.startswith("--source")] == []
    # Nothing builds as the Compute Engine default identity now, so the right the deploy from source gave it is gone.
    assert after["builder"] is None
    again, made = golive(clone, google)
    assert again.returncode == 0, again.stderr
    parts = (["artifacts", "repositories"], ["iam", "service-accounts"])
    assert [c for c in made if "create" in c and c[:2] in parts] == []
    assert [c for c in made if c[:2] == ["projects", "remove-iam-policy-binding"]] == []
    assert served(google)["settings"] == settings


@pytest.mark.parametrize("clone_is", ["behind-main", "on-a-branch", "without-github"])
def test_the_one_run_from_a_clone_that_is_not_mains_newest_stops_before_it_changes_anything(clone, google, cloud,
                                                                                           clone_is):
    """Cloud Shell keeps an earlier clone. Run from it, golive.sh would grant for and deploy older code over newer, the
    deploy from GitHub's among it, and say it was done."""
    (google / "project.json").write_text(json.dumps(project(live(cloud))))
    before = state(google)
    newest = merge(clone)
    if clone_is == "behind-main":
        git(clone[0], "reset", "-q", "--hard", "HEAD~1")
    elif clone_is == "on-a-branch":
        git(clone[0], "checkout", "-q", "-b", "other")
        git(clone[0], "commit", "-qm", "on a branch", "--allow-empty")
    else:
        git(clone[0], "remote", "set-url", "origin", str(clone[0].parent / "gone.git"))
    here = git(clone[0], "rev-parse", "HEAD")
    run, made = golive(clone, google)
    assert (run.returncode, run.stdout, made) == (1, "", [])    # no call to Google, GitHub or docker
    assert state(google) == before
    assert run.stderr == ("golive.sh: could not ask GitHub for main's newest commit, so nothing ran: run this again "
                          "where GitHub answers\n" if clone_is == "without-github" else
                          f"golive.sh: this clone is at {here}, not main's newest {newest}, so nothing ran: run git "
                          "checkout main && git pull, then this again\n")


def test_without_githubs_log_in_the_one_run_deploys_and_leaves_the_deploy_from_github_off(clone, google, cloud):
    (google / "project.json").write_text(json.dumps(project(live(cloud), provider=False)))
    run, made = golive(clone, google)
    assert run.returncode == 0, run.stderr
    assert "make it as ai_gateway/README.md, Deploy, says. Run this again" in run.stdout
    assert [g for g in grants(made) if "workloadIdentityUser" in g[1]] == []
    assert "variables" not in state(google)
    assert ask(google, "/version") == (200, git(clone[0], "rev-parse", "HEAD"))


# The newest 5 images of the repository ai-gateway stay and Artifact Registry deletes the others: a version that a keep
# rule and a delete rule both name is kept (README, Deploy).
KEEP_NEWEST = [{"name": "delete-older", "action": {"type": "Delete"}, "condition": {"tagState": "any"}},
               {"name": "keep-newest", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 5}}]
# The code before this one as golive.sh meets it on the live AI gateway: like serve.py until this change, it stops at
# its start without its settings in kronor, and it answers its commit.
BEFORE = """import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
if missing := [k for k in ("DAY_LIMIT", "MONTH_LIMIT", "DAY_STEP", "SEK_PER_USD") if not os.environ.get(k)]:
    raise SystemExit(f"the AI gateway needs {', '.join(missing)}")
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        out = os.environ["AI_GATEWAY_COMMIT"].encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
ThreadingHTTPServer(("", int(os.environ["PORT"])), Handler).serve_forever()
"""


def test_the_one_run_on_an_ai_gateway_counting_in_kronor_asks_once_for_the_limits_in_dollars_and_then_drops_kronor(
        clone, google, cloud):
    """The code before keeps running, with its settings in kronor, until this commit's code answers: the limits in
    dollars come in beside them, and they go once this code runs. A run after that asks nothing and changes no
    setting."""
    (google / "project.json").write_text(json.dumps(project(in_kronor(cloud), dev(in_kronor(cloud)))))
    before = merge(clone, BEFORE)
    assert from_github(clone, google)[0].returncode == 0 and ask(google, "/version") == (200, before)
    commit = merge(clone, (ROOT / "ai_gateway" / "serve.py").read_text())
    run, made = golive(clone, google, "5\n50\n1\n")
    assert run.returncode == 0, run.stderr
    assert "It holds no limits in US dollars yet" in run.stdout
    assert ask(google, "/version") == (200, commit) and served(google)["settings"] == live(cloud)
    changes = [c[:3] if c[:2] == ["run", "deploy"] else options(c) for c in made
               if c[:2] == ["run", "deploy"] or c[:3] == ["run", "services", "update"]]
    assert [sorted(o) if isinstance(o, dict) else o for o in changes] == [
        ["--no-invoker-iam-check", "--project", "--quiet", "--region", "--update-env-vars"],
        ["run", "deploy", "ai-gateway"],
        ["--project", "--quiet", "--region", "--remove-env-vars"]]
    assert changes[0]["--update-env-vars"].endswith(",DAY_LIMIT_USD=5,MONTH_LIMIT_USD=50,DAY_STEP_USD=1")
    assert changes[2]["--remove-env-vars"] == "DAY_LIMIT,MONTH_LIMIT,DAY_STEP,SEK_PER_USD"
    assert [s for s in (CALLER, PAGE_KEY, GITHUB_TOKEN) if s in run.stdout + run.stderr] == []
    again, made = golive(clone, google)
    assert again.returncode == 0, again.stderr
    assert [c for c in made if any(w.startswith("--remove-env-vars") for w in c)] == []
    assert served(google)["settings"] == live(cloud)


ANSWERS = f"5\n50\n1\n{PAGE_KEY}\n{GITHUB_TOKEN}\n"


def test_a_first_go_live_makes_the_service_with_its_settings_and_then_deploys_with_the_same_script(clone, google):
    (google / "project.json").write_text(json.dumps(project(None, provider=False, repository=False, account=False)))
    run, made = golive(clone, google, ANSWERS)
    assert run.returncode == 0, run.stderr
    gateway = served(google)
    settings = gateway["settings"]
    assert {k: settings[k] for k in ("DAY_LIMIT_USD", "MONTH_LIMIT_USD", "DAY_STEP_USD", "PAGE_KEY", "GITHUB_TOKEN")
            } == {"DAY_LIMIT_USD": "5", "MONTH_LIMIT_USD": "50", "DAY_STEP_USD": "1", "PAGE_KEY": PAGE_KEY,
                  "GITHUB_TOKEN": GITHUB_TOKEN}
    assert not {"DAY_LIMIT", "MONTH_LIMIT", "DAY_STEP", "SEK_PER_USD"} & set(settings)
    assert not (google / "data" / ".env").exists()    # production's token never goes to a developer's machine
    assert ask(google, "/version") == (200, git(clone[0], "rev-parse", "HEAD"))
    assert [options(c)["--image"] for c in made if c[:2] == ["run", "deploy"]] == [SAMPLE, gateway["image"]]
    assert [s for s in (PAGE_KEY, GITHUB_TOKEN, settings["AI_GATEWAY_TOKEN"]) if s in run.stdout + run.stderr] == []


def test_a_first_go_live_asks_again_for_a_grant_to_its_new_deploy_account_until_google_sees_it(clone, google, tmp_path):
    """Google refused a new account's first grant on 16 Dec 2026, the moment after it made it (deploy/known.sh). Here
    it refuses the new account ai-gateway-deploy's first two, and the run tells the time by a sleep that waits not and
    notes its seconds."""
    (google / "project.json").write_text(json.dumps(project(None, provider=False, repository=False, account=False)
                                                    | {"lag": 2}))
    (tmp_path / "clock").mkdir()
    (tmp_path / "clock" / "sleep").write_text('#!/bin/sh\necho "$1" >> "$STANDIN/slept"\n')
    (tmp_path / "clock" / "sleep").chmod(0o755)
    run, made = golive(clone, google, ANSWERS, PATH=f"{tmp_path / 'clock'}:{clone[1]}:/usr/bin:/bin")
    assert run.returncode == 0, run.stderr
    assert ask(google, "/version") == (200, git(clone[0], "rev-parse", "HEAD"))
    [every] = re.findall(r"^KNOWN_WAIT=\d+ KNOWN_EVERY=(\d+)$", (ROOT / "deploy" / "known.sh").read_text(), re.M)
    assert (google / "slept").read_text().split() == [every] * 2
    assert state(google)["accounts"] == {DEPLOYER: 0}
    first = next(c for c in made if "add-iam-policy-binding" in c and f"--member=serviceAccount:{DEPLOYER}" in c)
    assert made.count(first) == 3


def test_a_new_account_google_never_sees_within_the_wait_stops_the_run_red(clone, google, tmp_path):
    """Google does not see ai-gateway-deploy for all of deploy/known.sh's wait, which the run tells by the sleeps it
    notes. The run stops red at that grant, says so in its last line, and deploys nothing."""
    (google / "project.json").write_text(json.dumps(project(None, provider=False, repository=False, account=False)
                                                    | {"lag": 1000}))
    (tmp_path / "clock").mkdir()
    (tmp_path / "clock" / "sleep").write_text('#!/bin/sh\necho "$1" >> "$STANDIN/slept"\n')
    (tmp_path / "clock" / "sleep").chmod(0o755)
    run, made = golive(clone, google, ANSWERS, PATH=f"{tmp_path / 'clock'}:{clone[1]}:/usr/bin:/bin")
    [wait] = re.findall(r"^KNOWN_WAIT=(\d+) KNOWN_EVERY=\d+$", (ROOT / "deploy" / "known.sh").read_text(), re.M)
    assert run.returncode == 1
    assert run.stderr.splitlines()[-1] == (f"golive.sh: Google still says so after {wait} s, so the run stopped; "
                                           "what it made stays: run it again later")
    assert sum(map(int, (google / "slept").read_text().split())) == int(wait)
    assert not [c for c in made if c[:2] == ["run", "deploy"] and options(c)["--image"] != SAMPLE]


REAL_GCLOUD = shutil.which("gcloud")
# What golive.sh writes to a file of its own for a call, and deletes when it ends: given anew in the same shape.
MADE_FILES = {"--env-vars-file": 'DAY_LIMIT_USD: "5"\n', "--lifecycle-file": json.dumps(
    {"rule": [{"action": {"type": "Delete"}, "condition": {"age": 7}}]}), "--policy": json.dumps(KEEP_NEWEST)}


def checked(words: list[str], config: Path) -> tuple[list[str], int, str]:
    """What gcloud, with no account and its config in a folder of its own, does with the words."""
    assert REAL_GCLOUD
    config.mkdir()
    for i, w in enumerate(words):
        name, _, path = w.partition("=")
        if name in MADE_FILES and not Path(path).exists():
            (config / name).write_text(MADE_FILES[name])
            words = [*words[:i], f"{name}={config / name}", *words[i + 1:]]
    run = subprocess.run([REAL_GCLOUD, *words], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120,
                         env={"PATH": f"{Path(REAL_GCLOUD).parent}:/usr/bin:/bin", "HOME": str(config),
                              "CLOUDSDK_CONFIG": str(config / "gcloud")})
    return words, run.returncode, run.stderr


@pytest.mark.skipif(REAL_GCLOUD is None, reason="no gcloud on this machine")
def test_gcloud_takes_the_words_of_every_call_of_the_deploy_golive_sh_first_and_live_and_golive_dev_sh(
        clone, google, cloud, tmp_path):
    """gcloud checks a call's words before it asks for an account, so each call that gets as far as the missing account
    is one gcloud takes; the log-in, which needs none, it takes whole."""
    (google / "project.json").write_text(json.dumps(project(None, repository=False, account=False, builder=BUILDER)))
    first, words = golive(clone, google, ANSWERS)
    now = state(google)
    now["gateway"]["services"]["ai-gateway"]["settings"]["SEK_PER_USD"] = "10.5"    # as before the switch
    (google / "project.json").write_text(json.dumps(now))
    again, more = golive(clone, google)
    beside, besides = golive(clone, google, script="golive-dev.sh")
    merge(clone)
    merged, most = from_github(clone, google)
    assert (first.returncode, again.returncode, beside.returncode, merged.returncode) == (0, 0, 0, 0), (
        merged.stderr + beside.stderr + again.stderr)
    words = [c for c in words + more + besides + most if c[0] not in ("docker", "gh")]
    words = [c for i, c in enumerate(words) if c not in words[:i]]
    assert {tuple(c[:2]) for c in words} >= {("run", "deploy"), ("run", "services"), ("artifacts", "repositories"),
                                            ("auth", "login"), ("projects", "get-iam-policy"),
                                            ("projects", "remove-iam-policy-binding"), ("firestore", "databases")}
    assert {o for c in words for o in options(c)} >= {"--remove-env-vars", "--policy", "--env-vars-file"}
    assert ["run", "services", "describe", "ai-gateway", "--format=json"] in [c[:5] for c in words]
    configs = [tmp_path / f"config-{i}" for i in range(len(words))]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(checked, words, configs))
    refused = [(" ".join(w), code, said.strip()[-300:]) for w, code, said in results
               if (code, w[:2]) != (0, ["auth", "login"])
               and "You do not currently have an active account selected" not in said]
    assert refused == []
