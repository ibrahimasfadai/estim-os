"""deploy/golive.sh --print lists the commands it runs on a project that has none of it, and runs none: here no gcloud
can be run. LIST below is that list, command for command, as the shell reads it, so a change to what the deploy makes in
Google Cloud is made here too, on purpose. Where the list alone does not say why, a test says it: the ports open to
everyone, SSH only through Google's IAP. What the list cannot show, the choice of a zone, the way of the token and the
key, and the log-in's settings changed in one step and never twice, is held by real runs against
tests/standin_gcloud.py, a project in a file. deploy/machine.sh, which makes the server on the machine, is rehearsed in
.github/workflows/rehearse.yml; what no rehearsal can see is held in its text here."""
import ipaddress
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVERYWHERE = "0.0.0.0/0"    # what gcloud takes when a rule names no source
IAP = ipaddress.ip_network("35.235.240.0/20")
WEB = {("tcp", 80), ("tcp", 443)}
P = "--project=PROJECT --quiet"
SA = "estim-server@PROJECT.iam.gserviceaccount.com"
TOKEN_OF = ('import json, sys; env = json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0]["env"]; '
            'print(next(e["value"] for e in env if e["name"] == "AI_GATEWAY_TOKEN"), end="")')
SSH = f"--zone=europe-north1-a --tunnel-through-iap {P}"
GOOGLE = "https://identitytoolkit.googleapis.com"
MASK = ("client.permissions.disabledUserSignup,client.permissions.disabledUserDeletion,signIn.email.enabled,"
        "signIn.email.passwordRequired,passwordPolicyConfig")
LOGIN = {"client": {"permissions": {"disabledUserSignup": True, "disabledUserDeletion": True}},
         "signIn": {"email": {"enabled": True, "passwordRequired": True}},
         "passwordPolicyConfig": {"passwordPolicyEnforcementState": "ENFORCE", "forceUpgradeOnSignin": True,
                                  "passwordPolicyVersions": [{"customStrengthOptions": {"minPasswordLength": 8}}]}}
LIST = f"""
gcloud services enable compute.googleapis.com secretmanager.googleapis.com iap.googleapis.com storage.googleapis.com \
  identitytoolkit.googleapis.com apikeys.googleapis.com {P}
gcloud iam service-accounts create estim-server '--display-name=estim-os server' {P}
gcloud storage buckets create gs://PROJECT-estim-backups --location=EU --uniform-bucket-level-access \
  --public-access-prevention {P}
gcloud storage buckets update gs://PROJECT-estim-backups --lifecycle-file=deploy/backup-lifecycle.json \
  --uniform-bucket-level-access --public-access-prevention --clear-soft-delete {P}
gcloud storage buckets add-iam-policy-binding gs://PROJECT-estim-backups --member=serviceAccount:{SA} \
  --role=roles/storage.objectCreator {P}
gcloud run services describe ai-gateway --region=europe-north1 --format=json {P} | python3 -c {shlex.quote(TOKEN_OF)} \
  | gcloud secrets create ai-gateway-token --replication-policy=user-managed --locations=europe-north1 --data-file=- {P}
gcloud secrets add-iam-policy-binding ai-gateway-token --member=serviceAccount:{SA} \
  --role=roles/secretmanager.secretAccessor {P}
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:{SA} --role=roles/firebaseauth.viewer \
  --condition=None {P}
gcloud services api-keys create --key-id=estim-login '--display-name=estim-os log-in' \
  --api-target=service=identitytoolkit.googleapis.com {P}
gcloud services api-keys get-key-string estim-login '--format=value(keyString)' {P} \
  | gcloud secrets create identity-api-key --replication-policy=user-managed --locations=europe-north1 --data-file=- {P}
gcloud secrets add-iam-policy-binding identity-api-key --member=serviceAccount:{SA} \
  --role=roles/secretmanager.secretAccessor {P}
curl -sS --fail-with-body -X POST -H @- {GOOGLE}/v2/projects/PROJECT/identityPlatform:initializeAuth --data-binary ''
curl -sS --fail-with-body -X PATCH -H @- {GOOGLE}/admin/v2/projects/PROJECT/config?updateMask={MASK} \
  --data-binary {shlex.quote(json.dumps(LOGIN))}
gcloud compute networks create estim --subnet-mode=custom {P}
gcloud compute networks subnets create estim --network=estim --region=europe-north1 --range=10.20.0.0/24 {P}
gcloud compute firewall-rules create estim-https --network=estim --direction=INGRESS --action=ALLOW \
  --rules=tcp:80,tcp:443 --source-ranges=0.0.0.0/0 {P}
gcloud compute firewall-rules create estim-ssh-iap --network=estim --direction=INGRESS --action=ALLOW --rules=tcp:22 \
  --source-ranges=35.235.240.0/20 {P}
gcloud compute addresses create estim --region=europe-north1 {P}
gcloud compute resource-policies create snapshot-schedule estim-data-daily --region=europe-north1 --daily-schedule \
  --start-time=02:00 --max-retention-days=14 --storage-location=europe-north1 \
  --on-source-disk-delete=keep-auto-snapshots {P}
gcloud compute disks create estim-data --zone=europe-north1-a --size=50GB --type=pd-balanced \
  --resource-policies=estim-data-daily {P}
gcloud compute instances create estim --zone=europe-north1-a --machine-type=e2-standard-2 \
  --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud --boot-disk-size=20GB \
  --boot-disk-type=pd-balanced --disk=name=estim-data,device-name=estim-data,mode=rw,auto-delete=no --subnet=estim \
  --address=ADDRESS --service-account={SA} --scopes=cloud-platform --shielded-secure-boot --shielded-vtpm \
  --shielded-integrity-monitoring --metadata=enable-oslogin=TRUE {P}
gcloud compute disks add-labels estim-data --zone=europe-north1-a --labels=estim=data {P}
gcloud compute scp deploy/machine.sh estim:estim-machine.sh {SSH}
gcloud compute ssh estim {SSH} \
  '--command=sudo bash estim-machine.sh estim.example.se HEAD REPOSITORY PROJECT-estim-backups AI_GATEWAY_URL'
"""
LIFECYCLE = {"rule": [{"action": {"type": "Delete"}, "condition": {"age": 30}}]}


def listed(path: str, host: str = "estim.example.se") -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(ROOT / "deploy" / "golive.sh"), "--print", host], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, env={"PATH": path, "HOME": "/nonexistent"})


def commands(text: str) -> list[list[str]]:
    """Each command of the list in words, a pipeline's commands with | between them."""
    lines = text.replace("\\\n", " ").splitlines()
    return [shlex.split(line) for line in lines if line.startswith(("gcloud ", "curl "))]


def options(words: list[str]) -> dict[str, str]:
    """--name=value and --name value, and a flag alone as ''."""
    out = {}
    for i, w in enumerate(words):
        if w.startswith("--"):
            name, eq, value = w.partition("=")
            nxt = words[i + 1] if i + 1 < len(words) else "--"
            out[name] = value if eq else ("" if nxt.startswith("--") else nxt)
    return out


def ports(rules: str) -> set[tuple[str, int | None]]:
    """tcp:80,tcp:8000-8001,udp as (protocol, port), None for every port of it."""
    out = set()
    for rule in rules.split(","):
        proto, _, span = rule.partition(":")
        if not span:
            out.add((proto, None))
            continue
        low, _, high = span.partition("-")
        out |= {(proto, p) for p in range(int(low), int(high or low) + 1)}
    return out


def opened(cmds: list[list[str]]) -> list[str]:
    """What the firewall rules of the list open beyond https to everyone and SSH to IAP."""
    out = []
    for c in cmds:
        o = options(c)
        if c[1:4] != ["compute", "firewall-rules", "create"]:
            continue
        if o.get("--direction", "INGRESS") != "INGRESS" or o.get("--action", "ALLOW") != "ALLOW":
            continue
        sources = [ipaddress.ip_network(s) for s in o.get("--source-ranges", EVERYWHERE).split(",")]
        for proto, port in ports(o.get("--rules") or o.get("--allow", "")):
            for s in sources:
                if (proto, port) in WEB or ((proto, port) == ("tcp", 22) and s[0] in IAP and s[-1] in IAP):
                    continue
                out.append(f"{c[4]} opens {proto}:{port or 'every port'} to {s}")
    return out


@pytest.fixture(scope="module")
def gcloud_noted(tmp_path_factory) -> Path:
    """A folder with a gcloud that only notes it was run, first on the PATH."""
    bin_ = tmp_path_factory.mktemp("bin")
    (bin_ / "gcloud").write_text(f"#!/bin/sh\ntouch {bin_}/ran\nexit 1\n")
    (bin_ / "gcloud").chmod(0o755)
    return bin_


@pytest.fixture(scope="module")
def printed(gcloud_noted) -> str:
    out = listed(f"{gcloud_noted}:/usr/bin:/bin")
    assert out.returncode == 0, out.stderr
    assert not (gcloud_noted / "ran").exists(), "golive.sh --print ran gcloud"
    return out.stdout


def test_the_list_is_what_the_deploy_makes_and_runs(printed):
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    assert commands(printed) == commands(LIST.replace(" HEAD ", f" {head} "))
    assert json.loads((ROOT / "deploy" / "backup-lifecycle.json").read_text()) == LIFECYCLE


def test_the_list_opens_nothing_but_https_and_ssh_through_iap(printed):
    assert opened(commands(printed)) == []


def planted(cmds: list[list[str]], old: str, new: list[str]) -> list[list[str]]:
    """The commands with the first word old made the words new."""
    out, done = [], False
    for c in cmds:
        if not done and old in c:
            i = c.index(old)
            c, done = c[:i] + new + c[i + 1:], True
        out.append(c)
    assert done
    return out


@pytest.mark.parametrize(("old", "new", "fault"), [
    ("--rules=tcp:80,tcp:443", ["--rules=tcp:80,tcp:443,tcp:8787"], "estim-https opens tcp:8787 to 0.0.0.0/0"),
    ("--source-ranges=35.235.240.0/20", ["--source-ranges=0.0.0.0/0"], "estim-ssh-iap opens tcp:22 to 0.0.0.0/0"),
    ("--source-ranges=35.235.240.0/20", [], "estim-ssh-iap opens tcp:22 to 0.0.0.0/0"),
    ("--rules=tcp:22", ["--rules=tcp"], "estim-ssh-iap opens tcp:every port to 35.235.240.0/20"),
])
def test_a_port_opened_beyond_https_and_iap_is_found(printed, old, new, fault):
    assert opened(planted(commands(printed), old, new)) == [fault]


@pytest.mark.parametrize("host", ["estim.example.se;reboot", "$(reboot).example.se", "estim.example.se reboot",
                                  "`reboot`.se", "estim.example.se|x", "-x.example.se", "Estim.example.se"])
def test_a_host_that_is_not_a_plain_name_is_refused_before_anything_is_printed(gcloud_noted, host):
    out = listed(f"{gcloud_noted}:/usr/bin:/bin", host)
    assert out.returncode != 0
    assert out.stdout == ""
    assert "not a host name" in out.stderr


def test_each_download_of_the_machine_is_checked_against_a_hash_it_holds():
    """No rehearsal can see this: the runner downloads the true files. Caddy's signing key and bun's zip are each
    checked against a sha256 the script holds before they are used."""
    text = (ROOT / "deploy" / "machine.sh").read_text()
    downloads = re.findall(r'curl [^\n]*-o "?([^"\s]+)"?', text)
    assert sorted(downloads) == ["$tmp/bun.zip", "/etc/apt/keyrings/caddy.asc.new"]
    for path in downloads:
        check = re.search(rf'echo "\$(\w+_SHA256)  {re.escape(path)}" \| sha256sum -c --quiet \|\|\n?\s*die ', text)
        assert check, f"{path} is used unchecked"
        assert re.search(rf"^{check[1]}=[0-9a-f]{{64}}\b", text, re.MULTILINE), f"{check[1]} is not a sha256"
        assert text.index(path) < check.start() < text.index(path, check.end()), f"{path} is used before its check"


ZONES = ["europe-north1-a", "europe-north1-b", "europe-north1-c"]
TOKEN = "standin-token-5b1e"
BLANK = {"policies": ["estim-data-daily"], "stamped": False, "labels": {}}
STAMPED = BLANK | {"stamped": True}    # a machine create named it, made or refused
MARKED = STAMPED | {"labels": {"estim": "data"}}    # a machine was made with it
KEY = "the-standin-key"    # an entropy that gitleaks takes for no key
ACCESS = "the-owner-token"    # the access token gcloud gives the one who runs golive.sh
BROWSER = "the-browser-key"    # the key Identity Platform makes for the web, which Google's config of the log-in holds
NEW = {"made": False, "disks": {}, "machines": {}, "full": [], "refuse": None, "outage": None, "token": TOKEN,
       "key": KEY, "keyerror": None, "access": ACCESS, "auth": None, "browser": BROWSER}
# The log-in's config of the pilot firm's project on 14 Dec 2026, in its shape, the values invented: Identity Platform
# on, sign-up open, no way to sign in, no password policy.
PILOT = {"subtype": "IDENTITY_PLATFORM", "client": {"apiKey": BROWSER, "permissions": {}},
         "signIn": {"hashConfig": {"algorithm": "SCRYPT", "rounds": 8, "memoryCost": 14}},
         "emailPrivacyConfig": {"enableImprovedEmailPrivacy": True}, "notification": {"sendEmail": {}},
         "authorizedDomains": ["localhost", "PROJECT.firebaseapp.com"]}
READY = PILOT | {"client": PILOT["client"] | LOGIN["client"], "signIn": PILOT["signIn"] | LOGIN["signIn"],
                 "passwordPolicyConfig": LOGIN["passwordPolicyConfig"]}    # as golive.sh leaves it
SET = {"sign-up": False, "deletion": False, "email": True, "password": True, "policy": "ENFORCE", "at sign-in": True,
       "least": 8}
# The real project at 22:55 on 13 Dec 2026: all but the machine, which zone a had none of, and zone a's blank disk
# stamped by the refused creates; its log-in as it is once golive.sh has set it.
STUCK = NEW | {"made": True, "auth": READY, "disks": {ZONES[0]: STAMPED}, "full": ZONES[:1]}
QUOTA = "ERROR: (gcloud.compute.instances.create) Could not fetch resource:\n - Quota 'CPUS' exceeded.  Limit: 0.0"


@pytest.fixture(scope="module")
def clone(tmp_path_factory) -> tuple[Path, Path]:
    """A clean clone of golive.sh whose commit is on its https origin, and a folder first on the PATH with the stand-ins
    of gcloud and curl, a git whose fetch reaches nothing, as origin/main is set by hand, and a sleep that waits not."""
    tmp = tmp_path_factory.mktemp("golive")
    repo, bin_ = tmp / "estim-os", tmp / "bin"
    (repo / "deploy").mkdir(parents=True)
    bin_.mkdir()
    shutil.copy(ROOT / "deploy" / "golive.sh", repo / "deploy")
    git = shutil.which("git")
    assert git
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "-"],
                 ["remote", "add", "origin", "https://github.com/example/estim-os.git"],
                 ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run([git, *args], cwd=repo, check=True, env={"HOME": str(tmp), "GIT_CONFIG_NOSYSTEM": "1"})
    standin = shlex.quote(str(ROOT / "tests" / "standin_gcloud.py"))
    for name, body in [("gcloud", f'exec {shlex.quote(sys.executable)} -I {standin} "$@"'),
                       ("curl", f'exec {shlex.quote(sys.executable)} -I {standin} curl "$@"'),
                       ("git", f'[ "$1" = fetch ] && exit 0\nexec {shlex.quote(git)} "$@"'), ("sleep", "exit 0")]:
        (bin_ / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_ / name).chmod(0o755)
    (bin_ / "python3").symlink_to(sys.executable)
    return repo, bin_


def golive(clone: tuple[Path, Path], here: Path, project: dict) -> tuple[subprocess.CompletedProcess, list, dict]:
    """Runs golive.sh for real against the stand-in on the project; gives the run, each call's words, the project."""
    repo, bin_ = clone
    here.mkdir()
    (here / "project.json").write_text(json.dumps(project))
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(here), "STANDIN": str(here), "GOOGLE_CLOUD_PROJECT": "PROJECT"}
    run = subprocess.run(["bash", str(repo / "deploy" / "golive.sh"), "estim.example.se"], capture_output=True,
                         text=True, stdin=subprocess.DEVNULL, env=env)
    calls = [json.loads(line) for line in (here / "calls.jsonl").read_text().splitlines()]
    return run, calls, json.loads((here / "project.json").read_text())


def zones(calls: list[list[str]], *words: str) -> list[str]:
    """The zone of each call that starts with the words."""
    return [options(c)["--zone"] for c in calls if c[:len(words)] == list(words)]


def shown(run: subprocess.CompletedProcess, calls: list[list[str]]) -> list[str]:
    """Each secret the run printed or gave a command in its words, where ps shows it."""
    words = [w for c in calls for w in c]
    return [s for s in (TOKEN, KEY, ACCESS, BROWSER) if s in run.stdout + run.stderr or any(s in w for w in words)]


def test_a_new_project_gets_all_of_it_in_the_first_zone_and_the_token_and_key_only_in_their_secrets(clone, tmp_path):
    run, calls, project = golive(clone, tmp_path / "run", NEW)
    assert run.returncode == 0, run.stderr
    assert project["machines"] == {ZONES[0]: "estim-data"}
    assert project["disks"] == {ZONES[0]: MARKED}
    assert (tmp_path / "run" / "secret-ai-gateway-token").read_text() == TOKEN
    assert (tmp_path / "run" / "secret-identity-api-key").read_text() == KEY + "\n"    # as gcloud prints a value
    assert shown(run, calls) == []


def test_an_api_key_google_will_not_make_stops_the_run_with_what_gcloud_said(clone, tmp_path):
    """Its create's stderr is held back, as it holds the key when one is made; when the create fails it is shown."""
    denied = "ERROR: (gcloud.services.api-keys.create) PERMISSION_DENIED: Permission denied to create API key."
    run, calls, _ = golive(clone, tmp_path / "run", NEW | {"keyerror": denied})
    assert run.returncode != 0
    assert denied in run.stderr
    assert not (tmp_path / "run" / "secret-identity-api-key").exists()
    assert zones(calls, "compute", "instances", "create") == []


CONFIG = "GET /admin/v2/projects/PROJECT/config"
INIT = "POST /v2/projects/PROJECT/identityPlatform:initializeAuth"
CHANGE = "PATCH /admin/v2/projects/PROJECT/config"


def asked(calls: list[list[str]]) -> list[str]:
    """Each request to Google's log-in service, as its method and path."""
    return [f"{c[c.index('-X') + 1]} {next(w for w in c if w.startswith(GOOGLE)).removeprefix(GOOGLE).split('?')[0]}"
            for c in calls if c[0] == "curl"]


def log_in(config: dict) -> dict:
    """What of the log-in's config golive.sh sets, as it stands in the config."""
    permissions = config.get("client", {}).get("permissions", {})
    email = config.get("signIn", {}).get("email", {})
    policy = config.get("passwordPolicyConfig", {})
    least = (policy.get("passwordPolicyVersions") or [{}])[0].get("customStrengthOptions", {}).get("minPasswordLength")
    return {"sign-up": not permissions.get("disabledUserSignup"),
            "deletion": not permissions.get("disabledUserDeletion"),
            "email": bool(email.get("enabled")), "password": bool(email.get("passwordRequired")),
            "policy": policy.get("passwordPolicyEnforcementState"),
            "at sign-in": bool(policy.get("forceUpgradeOnSignin")), "least": least}


@pytest.mark.parametrize(("auth", "first"), [(None, [CONFIG, INIT, CONFIG, CHANGE]), (PILOT, [CONFIG, CHANGE])])
def test_the_log_in_is_set_in_one_change_that_never_leaves_sign_up_open_with_a_way_in_and_a_second_run_changes_nothing(
        clone, tmp_path, auth, first):
    """From a project with no log-in, and from the pilot firm's, where Identity Platform is on and what the change
    leaves out stays as it was. Each state Google holds on the way is looked at: two changes in the wrong order fail."""
    run, calls, project = golive(clone, tmp_path / "first", NEW | {"auth": auth})
    assert run.returncode == 0, run.stderr
    states = [json.loads(line) for line in (tmp_path / "first" / "auth.jsonl").read_text().splitlines()]
    assert [s for s in states if log_in(s)["email"] and log_in(s)["sign-up"]] == []
    assert asked(calls) == first
    assert log_in(project["auth"]) == SET
    assert {k: v for k, v in project["auth"].items() if k not in LOGIN} == {k: v for k, v in states[0].items()
                                                                           if k not in LOGIN}
    assert project["auth"]["client"]["apiKey"] == BROWSER
    assert project["auth"]["signIn"]["hashConfig"] == states[0]["signIn"]["hashConfig"]
    assert shown(run, calls) == []

    run, calls, again = golive(clone, tmp_path / "second", project)
    assert run.returncode == 0, run.stderr
    assert asked(calls) == [CONFIG]
    assert again == project
    assert "nothing changed" in run.stdout
    assert shown(run, calls) == []


def test_a_zone_with_no_machine_moves_the_machine_and_a_disk_of_its_own_to_the_next_and_a_later_run_stays(
        clone, tmp_path):
    """From the real project, where zone a's blank disk is stamped; and once the machine is lost, it comes back in
    the zone of the disk that holds the data."""
    run, calls, project = golive(clone, tmp_path / "first", STUCK)
    assert run.returncode == 0, run.stderr
    assert project["machines"] == {ZONES[1]: "estim-data"}
    assert project["disks"] == {ZONES[0]: STAMPED, ZONES[1]: MARKED}
    assert zones(calls, "compute", "instances", "create") == ZONES[:2]
    assert set(zones(calls, "compute", "ssh") + zones(calls, "compute", "scp")) == {ZONES[1]}
    assert [c for c in calls if "delete" in c] == []
    unused = [line for line in run.stdout.splitlines() if ZONES[0] in line]
    assert len(unused) == 1 and "estim-data" in unused[0], run.stdout

    # Zone a has machines again, where a run that looked only there would make a second machine.
    again = project | {"full": []}
    run, calls, project = golive(clone, tmp_path / "second", again)
    assert run.returncode == 0, run.stderr
    assert project == again
    assert [c for c in calls if "create" in c] == []
    assert set(zones(calls, "compute", "ssh") + zones(calls, "compute", "scp")) == {ZONES[1]}
    assert any(options(c).get("--command", "").startswith("sudo bash estim-machine.sh ") for c in calls)

    # The machine is gone, its disk with the data stays (auto-delete=no), and zone a's stamped blank is first in order.
    lost = project | {"machines": {}}
    run, calls, project = golive(clone, tmp_path / "third", lost)
    assert run.returncode == 0, run.stderr
    assert project == lost | {"machines": {ZONES[1]: "estim-data"}}
    assert zones(calls, "compute", "instances", "create") == ZONES[1:2]


def test_a_run_with_every_zone_full_leaves_no_mark_and_a_later_run_gets_the_machine_up(clone, tmp_path):
    run, calls, project = golive(clone, tmp_path / "full", STUCK | {"full": ZONES})
    assert run.returncode != 0
    assert project["machines"] == {}
    assert project["disks"] == dict.fromkeys(ZONES, STAMPED)

    run, calls, project = golive(clone, tmp_path / "b", project | {"full": [ZONES[0], ZONES[2]]})
    assert run.returncode == 0, run.stderr
    assert project["machines"] == {ZONES[1]: "estim-data"}
    assert project["disks"] == {ZONES[0]: STAMPED, ZONES[1]: MARKED, ZONES[2]: STAMPED}
    assert set(zones(calls, "compute", "ssh") + zones(calls, "compute", "scp")) == {ZONES[1]}


def test_a_machine_whose_disk_has_no_mark_gets_it_on_the_next_run(clone, tmp_path):
    """The script died between making the machine and marking its disk."""
    start = STUCK | {"machines": {ZONES[1]: "estim-data"}, "disks": {ZONES[0]: STAMPED, ZONES[1]: STAMPED}}
    run, calls, project = golive(clone, tmp_path / "run", start)
    assert run.returncode == 0, run.stderr
    assert [c for c in calls if "create" in c] == []
    assert project == start | {"disks": {ZONES[0]: STAMPED, ZONES[1]: MARKED}}


# The machine is gone and its disk held the data in zone b: it goes nowhere else, and two such disks stop it.
LOST = STUCK | {"disks": {ZONES[0]: STAMPED, ZONES[1]: MARKED}, "full": []}


@pytest.mark.parametrize(("start", "tried"), [
    (STUCK | {"refuse": QUOTA, "full": []}, ZONES[:1]),
    (LOST | {"full": ZONES[1:2]}, ZONES[1:2]),
    (LOST | {"disks": dict.fromkeys(ZONES[:2], MARKED)}, []),
    (LOST | {"outage": "ERROR: (gcloud.compute.disks.list) Some requests did not succeed:\n - Backend Error"}, []),
])
def test_a_create_that_fails_for_any_reason_but_a_full_zone_stops_it_and_so_does_the_last_zone_it_may_go_to(
        clone, tmp_path, start, tried):
    run, calls, project = golive(clone, tmp_path / "run", start)
    assert run.returncode != 0
    assert zones(calls, "compute", "instances", "create") == tried
    assert project["machines"] == {}
    assert {z: d["labels"] for z, d in project["disks"].items()} == {z: d["labels"] for z, d in start["disks"].items()}
    assert zones(calls, "compute", "ssh") + zones(calls, "compute", "scp") == []
    assert [c for c in calls if "delete" in c] == []
    assert (start["refuse"] or start["outage"] or "golive.sh: ") in run.stderr
