"""deploy/golive.sh --print lists the commands it runs on a project that has none of it, and runs none: here no gcloud
can be run. LIST below is that list, command for command, as the shell reads it, so a change to what the deploy makes in
Google Cloud is made here too, on purpose; the live server's steps and the development server's are one list but for
the names. Where the list alone does not say why, a test says it: the ports open to everyone, SSH only through Google's
IAP, the runs of GitHub Actions that get the deploy account. What the list cannot show, the choice of a zone, the way of
the tokens and the key, the log-in's settings changed in one step and never twice, where the deploy account's and
estim-golive's grants sit, which run of GitHub's becomes which account, the outside check, and which server takes the
commit, is held by real runs against tests/standin_gcloud.py, a project in a file; gcloud itself, with no account,
checks the words of every call those runs make. .github/workflows/golive.yml's step runs golive.sh that way
too, and shows nothing private. deploy/ship.sh, which .github/workflows/deploy.yml runs on a merge to main for the
development server and release.yml for the live one, runs here against a gcloud that says what the real one says and
more, and a gh that gives a commit's statuses as GitHub does. deploy/machine.sh, which
makes the server on the machine, is rehearsed in .github/workflows/rehearse.yml, through deploy/ship.sh too; what no
rehearsal can see is held in its text here."""
import concurrent.futures
import ipaddress
import json
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deploy import rebuild as rebuilding  # noqa: E402

EVERYWHERE = "0.0.0.0/0"    # what gcloud takes when a rule names no source
IAP = ipaddress.ip_network("35.235.240.0/20")
WEB = {("tcp", 80), ("tcp", 443)}
P = "--project=PROJECT --quiet"
SA = "estim-server@PROJECT.iam.gserviceaccount.com"
DEV_SA = "estim-dev-server@PROJECT.iam.gserviceaccount.com"
TOKEN_OF = ('import json, sys; env = json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0]["env"]; '
            'print(next(e["value"] for e in env if e["name"] == "AI_GATEWAY_TOKEN"), end="")')
SSH = f"--zone=europe-north1-a --tunnel-through-iap {P}"
GOOGLE = "https://identitytoolkit.googleapis.com"
MASK = ("client.permissions.disabledUserSignup,client.permissions.disabledUserDeletion,signIn.email.enabled,"
        "signIn.email.passwordRequired,passwordPolicyConfig")
DEPLOY = "estim-deploy@PROJECT.iam.gserviceaccount.com"
MAPPING = "google.subject=assertion.sub,attribute.repository_id=assertion.repository_id"
GOLIVE = "estim-golive@PROJECT.iam.gserviceaccount.com"
# What estim-golive may do, as golive.sh grants it: all that golive.sh does.
RUNNER_ROLES = ["roles/serviceusage.serviceUsageAdmin", "roles/resourcemanager.projectIamAdmin",
                "roles/iam.serviceAccountAdmin", "roles/iam.workloadIdentityPoolAdmin", "roles/storage.admin",
                "roles/run.viewer", "roles/secretmanager.admin", "roles/serviceusage.apiKeysAdmin",
                "roles/firebaseauth.admin", "roles/compute.admin", "roles/iam.serviceAccountUser",
                "roles/iam.roleAdmin", "roles/iap.admin", "roles/monitoring.editor", "roles/compute.osAdminLogin",
                "roles/iap.tunnelResourceAccessor", "roles/logging.logWriter"]


def condition(repository: str) -> str:
    """The condition on the provider: only main of the repository, for a push or a start by hand, gets a token."""
    return (f"assertion.repository_id == '{repository}' && assertion.ref == 'refs/heads/main' && "
            "(assertion.event_name == 'push' || assertion.event_name == 'workflow_dispatch')")


def run_condition(repository: str, name: str) -> str:
    """The condition on the provider golive: only the job of golive.yml on main of the repository, started by hand, in
    its environment golive, gets a token."""
    return (f"assertion.repository_id == '{repository}' && assertion.ref == 'refs/heads/main' && "
            "assertion.event_name == 'workflow_dispatch' && assertion.environment == 'golive' && "
            f"assertion.workflow_ref == '{name}/.github/workflows/golive.yml@refs/heads/main'")


IAP_TUNNEL = "https://iap.googleapis.com/v1/projects/PROJECT_NUMBER/iap_tunnel/zones/europe-north1-a/instances"
TUNNEL_USER = {"policy": {"bindings": [{"role": "roles/iap.tunnelResourceAccessor",
                                        "members": [f"serviceAccount:{DEPLOY}"]}]}}
LOGIN = {"client": {"permissions": {"disabledUserSignup": True, "disabledUserDeletion": True}},
         "signIn": {"email": {"enabled": True, "passwordRequired": True}},
         "passwordPolicyConfig": {"passwordPolicyEnforcementState": "ENFORCE", "forceUpgradeOnSignin": True,
                                  "passwordPolicyVersions": [{"customStrengthOptions": {"minPasswordLength": 8}}]}}


def alert(channel: str, host: str = "estim.example.se") -> dict:
    """The alerting policy of the outside check: Google's uptime policy on the host, which mails the channel when two
    regions or more see the check fail."""
    check = f"https://{host}/api/projects"
    return {"displayName": "estim", "combiner": "OR", "notificationChannels": [channel],
            "documentation": {"mimeType": "text/markdown", "content": f"{check} does not answer 401 from two regions "
                              "or more, so the firm cannot reach the app. On the machine: sudo journalctl -u estim -u "
                              "caddy"},
            "conditions": [{"displayName": f"{check} fails from two regions or more", "conditionThreshold": {
                "filter": 'metric.type="monitoring.googleapis.com/uptime_check/check_passed" AND '
                          f'resource.type="uptime_url" AND resource.label.host="{host}"',
                "comparison": "COMPARISON_GT", "thresholdValue": 1, "duration": "240s", "trigger": {"count": 1},
                "aggregations": [{"alignmentPeriod": "1200s", "perSeriesAligner": "ALIGN_NEXT_OLDER",
                                  "crossSeriesReducer": "REDUCE_COUNT_FALSE",
                                  "groupByFields": ["resource.label.*"]}]}}]}


def served(name: str, host: str, gateway: str, url: str) -> str:
    """The list of a server's steps: its names are all that differ."""
    sa = f"{name}-server@PROJECT.iam.gserviceaccount.com"
    return f"""
gcloud iam service-accounts create {name}-server '--display-name=estim-os server {name}' {P}
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:{sa} --role=roles/firebaseauth.viewer \
  --condition=None {P}
gcloud secrets add-iam-policy-binding identity-api-key --member=serviceAccount:{sa} \
  --role=roles/secretmanager.secretAccessor {P}
gcloud storage buckets create gs://PROJECT-{name}-backups --location=EU --uniform-bucket-level-access \
  --public-access-prevention {P}
gcloud storage buckets update gs://PROJECT-{name}-backups --lifecycle-file=deploy/backup-lifecycle.json \
  --uniform-bucket-level-access --public-access-prevention --clear-soft-delete {P}
gcloud storage buckets add-iam-policy-binding gs://PROJECT-{name}-backups --member=serviceAccount:{sa} \
  --role=roles/storage.objectCreator {P}
gcloud run services describe {gateway} --region=europe-north1 --format=json {P} | python3 -c {shlex.quote(TOKEN_OF)} \
  | gcloud secrets create {gateway}-token --replication-policy=user-managed --locations=europe-north1 --data-file=- \
  {P}
gcloud secrets add-iam-policy-binding {gateway}-token --member=serviceAccount:{sa} \
  --role=roles/secretmanager.secretAccessor {P}
gcloud compute addresses create {name} --region=europe-north1 {P}
gcloud compute disks create {name}-data --zone=europe-north1-a --size=50GB --type=pd-balanced \
  --resource-policies=estim-data-daily {P}
gcloud compute instances create {name} --zone=europe-north1-a --machine-type=e2-standard-2 \
  --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud --boot-disk-size=20GB \
  --boot-disk-type=pd-balanced --disk=name={name}-data,device-name=estim-data,mode=rw,auto-delete=no --subnet=estim \
  --address=ADDRESS --service-account={sa} --scopes=cloud-platform --shielded-secure-boot --shielded-vtpm \
  --shielded-integrity-monitoring --metadata=enable-oslogin=TRUE {P}
gcloud compute disks add-labels {name}-data --zone=europe-north1-a --labels=estim=data {P}
gcloud iam service-accounts add-iam-policy-binding {sa} --member=serviceAccount:{DEPLOY} \
  --role=roles/iam.serviceAccountUser {P}
gcloud compute instances add-iam-policy-binding {name} --zone=europe-north1-a --member=serviceAccount:{DEPLOY} \
  --role=roles/compute.osAdminLogin {P}
curl -sS --fail-with-body -X POST -H @- {IAP_TUNNEL}/{name}:setIamPolicy \
  --data-binary {shlex.quote(json.dumps(TUNNEL_USER))}
gcloud compute scp deploy/machine.sh {name}:estim-machine.sh {SSH}
gcloud compute ssh {name} {SSH} \
  '--command=sudo bash estim-machine.sh {host} HEAD REPOSITORY PROJECT-{name}-backups {url} {gateway}-token'
"""


UPTIME = "--path=/api/projects --validate-ssl=true --period=1 --timeout=10"
GRANTS = "\n".join(f"gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:{GOLIVE} --role={role} "
                   f"--condition=None {P}" for role in RUNNER_ROLES)
LIST = f"""
gcloud services enable compute.googleapis.com secretmanager.googleapis.com iap.googleapis.com storage.googleapis.com \
  identitytoolkit.googleapis.com apikeys.googleapis.com monitoring.googleapis.com iam.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com oslogin.googleapis.com {P}
gcloud iam service-accounts create estim-golive '--display-name=estim-os golive.sh from GitHub' {P}
{GRANTS}
gcloud iam workload-identity-pools create golive --location=global '--display-name=golive.yml on GitHub' {P}
gcloud iam workload-identity-pools providers create-oidc golive --location=global --workload-identity-pool=golive \
  --issuer-uri=https://token.actions.githubusercontent.com --attribute-mapping=google.subject=assertion.sub \
  {shlex.quote("--attribute-condition=" + run_condition("REPOSITORY_ID", "OWNER/REPOSITORY"))} {P}
gcloud iam service-accounts add-iam-policy-binding {GOLIVE} \
  --member=principal://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/golive\
/subject/SUB_CLAIM_PREFIX:environment:golive --role=roles/iam.workloadIdentityUser {P}
gcloud services api-keys create --key-id=estim-login '--display-name=estim-os log-in' \
  --api-target=service=identitytoolkit.googleapis.com {P}
gcloud services api-keys get-key-string estim-login '--format=value(keyString)' {P} \
  | gcloud secrets create identity-api-key --replication-policy=user-managed --locations=europe-north1 --data-file=- {P}
curl -sS --fail-with-body -X POST -H @- {GOOGLE}/v2/projects/PROJECT/identityPlatform:initializeAuth --data-binary ''
curl -sS --fail-with-body -X PATCH -H @- {GOOGLE}/admin/v2/projects/PROJECT/config?updateMask={MASK} \
  --data-binary {shlex.quote(json.dumps(LOGIN))}
gcloud compute networks create estim --subnet-mode=custom {P}
gcloud compute networks subnets create estim --network=estim --region=europe-north1 --range=10.20.0.0/24 {P}
gcloud compute firewall-rules create estim-https --network=estim --direction=INGRESS --action=ALLOW \
  --rules=tcp:80,tcp:443 --source-ranges=0.0.0.0/0 {P}
gcloud compute firewall-rules create estim-ssh-iap --network=estim --direction=INGRESS --action=ALLOW --rules=tcp:22 \
  --source-ranges=35.235.240.0/20 {P}
gcloud compute resource-policies create snapshot-schedule estim-data-daily --region=europe-north1 --daily-schedule \
  --start-time=02:00 --max-retention-days=14 --storage-location=europe-north1 \
  --on-source-disk-delete=keep-auto-snapshots {P}
gcloud iam workload-identity-pools create github --location=global '--display-name=GitHub Actions' {P}
gcloud iam workload-identity-pools providers create-oidc estim-os-main --location=global \
  --workload-identity-pool=github --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping={MAPPING} {shlex.quote("--attribute-condition=" + condition("REPOSITORY_ID"))} {P}
gcloud iam service-accounts create estim-deploy '--display-name=estim-os deploy from GitHub' {P}
gcloud iam service-accounts add-iam-policy-binding {DEPLOY} \
  --member=principalSet://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/github\
/attribute.repository_id/REPOSITORY_ID --role=roles/iam.workloadIdentityUser {P}
gcloud iam roles create estimDeploy \
  {shlex.quote("--title=estim-os deploy: the project's settings for gcloud compute ssh")} \
  --permissions=compute.projects.get --stage=GA {P}
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:{DEPLOY} \
  --role=projects/PROJECT/roles/estimDeploy --condition=None {P}
gcloud monitoring uptime create estim --resource-type=uptime-url \
  --resource-labels=host=estim.example.se,project_id=PROJECT --protocol=https {UPTIME} --status-codes=401 {P}
gcloud beta monitoring channels create --display-name=estim --type=email --channel-labels=email_address=ALERT_EMAIL {P}
gcloud beta monitoring policies create \
  {shlex.quote("--policy=" + json.dumps(alert("projects/PROJECT/notificationChannels/CHANNEL")))} {P}
{served("estim", "estim.example.se", "ai-gateway", "AI_GATEWAY_URL")}
{served("estim-dev", "dev.estim.example.se", "ai-gateway-dev", "AI_GATEWAY_DEV_URL")}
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
    downloads = [o for o in re.findall(r'curl [^\n]*-o "?([^"\s]+)"?', text) if o != "/dev/null"]    # keeps nothing
    assert sorted(downloads) == ["$tmp/bun.zip", "/etc/apt/keyrings/caddy.asc.new"]
    for path in downloads:
        check = re.search(rf'echo "\$(\w+_SHA256)  {re.escape(path)}" \| sha256sum -c --quiet \|\|\n?\s*die ', text)
        assert check, f"{path} is used unchecked"
        assert re.search(rf"^{check[1]}=[0-9a-f]{{64}}\b", text, re.MULTILINE), f"{check[1]} is not a sha256"
        assert text.index(path) < check.start() < text.index(path, check.end()), f"{path} is used before its check"


ZONES = ["europe-north1-a", "europe-north1-b", "europe-north1-c"]
TOKEN = "standin-token-5b1e"    # the production AI gateway's caller's token
DEV_TOKEN = "standin-dev-token-9c4d"    # the development AI gateway's
BLANK = {"policies": ["estim-data-daily"], "stamped": False, "labels": {}}
STAMPED = BLANK | {"stamped": True}    # a machine create named it, made or refused
MARKED = STAMPED | {"labels": {"estim": "data"}}    # a machine was made with it
KEY = "the-standin-key"    # an entropy that gitleaks takes for no key
ACCESS = "the-owner-token"    # the access token gcloud gives the one who runs golive.sh
BROWSER = "the-browser-key"    # the key Identity Platform makes for the web, which Google's config of the log-in holds
NUMBER = "123456789012"
REPOSITORY = 913422671    # as GitHub gives the id of example/estim-os
POOL = f"projects/{NUMBER}/locations/global/workloadIdentityPools/github"
PROVIDER = {"issuer": "https://token.actions.githubusercontent.com", "mapping": MAPPING,
            "condition": condition(str(REPOSITORY))}
DEPLOYED = {"pool": True, "account": True, "role": ["compute.projects.get"], "provider": PROVIDER}    # as golive.sh
NEW = {"made": False, "disks": {}, "machines": {}, "full": [], "refuse": None, "outage": None,
       "tokens": {"ai-gateway": TOKEN, "ai-gateway-dev": DEV_TOKEN}, "key": KEY, "keyerror": None, "access": ACCESS,
       "auth": None, "browser": BROWSER, "number": NUMBER, "github": REPOSITORY,
       "deploy": {"pool": False, "account": False, "role": None, "provider": None}, "iap": {}, "ran": {},
       "account": "owner@example.com", "watch": {"checks": [], "channels": [], "policies": []}}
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
# stamped by the refused creates; its log-in and the deploy from GitHub as they are once golive.sh has set them.
STUCK = NEW | {"made": True, "auth": READY, "deploy": DEPLOYED, "disks": {"estim-data": {ZONES[0]: STAMPED}},
               "full": ZONES[:1]}
QUOTA = "ERROR: (gcloud.compute.instances.create) Could not fetch resource:\n - Quota 'CPUS' exceeded.  Limit: 0.0"


@pytest.fixture(scope="module")
def clone(tmp_path_factory) -> tuple[Path, Path]:
    """A clean clone of golive.sh and golive-run.sh whose commit is on its https origin, and a folder first on the PATH
    with the stand-ins of gcloud and curl, a git whose fetch reaches nothing, as origin/main is set by hand, and whose
    ls-remote says main is at $MAIN_AT, else at the clone's commit, and fails when $MAIN_AT is unreachable, and a sleep
    that waits not."""
    tmp = tmp_path_factory.mktemp("golive")
    repo, bin_ = tmp / "estim-os", tmp / "bin"
    (repo / "deploy").mkdir(parents=True)
    bin_.mkdir()
    for name in ("golive.sh", "golive-run.sh"):
        shutil.copy(ROOT / "deploy" / name, repo / "deploy")
    git = shutil.which("git")
    assert git
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "-"],
                 ["remote", "add", "origin", "https://github.com/example/estim-os.git"],
                 ["update-ref", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run([git, *args], cwd=repo, check=True, env={"HOME": str(tmp), "GIT_CONFIG_NOSYSTEM": "1"})
    standin = shlex.quote(str(ROOT / "tests" / "standin_gcloud.py"))
    for name, body in [("gcloud", f'exec {shlex.quote(sys.executable)} -I {standin} "$@"'),
                       ("curl", f'exec {shlex.quote(sys.executable)} -I {standin} curl "$@"'),
                       ("git", f'[ "$1" = fetch ] && exit 0\n'
                               f'[ "$1" = ls-remote ] && [ "${{MAIN_AT:-}}" = unreachable ] && exit 128\n'
                               f'[ "$1" = ls-remote ] && printf "%s\\trefs/heads/main\\n" '
                               f'"${{MAIN_AT:-$({shlex.quote(git)} rev-parse HEAD)}}" && exit 0\n'
                               f'exec {shlex.quote(git)} "$@"'), ("sleep", "exit 0")]:
        (bin_ / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_ / name).chmod(0o755)
    (bin_ / "python3").symlink_to(sys.executable)
    return repo, bin_


def golive(clone: tuple[Path, Path], here: Path, project: dict, host: str = "estim.example.se",
           **settings: str) -> tuple[subprocess.CompletedProcess, list, dict]:
    """Runs golive.sh for real against the stand-in on the project, with the settings in its environment; gives the
    run, each call's words, the project."""
    repo, bin_ = clone
    here.mkdir()
    (here / "project.json").write_text(json.dumps(project))
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(here), "STANDIN": str(here), "GOOGLE_CLOUD_PROJECT": "PROJECT",
           **settings}
    run = subprocess.run(["bash", str(repo / "deploy" / "golive.sh"), host], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, env=env)
    noted = here / "calls.jsonl"
    calls = [json.loads(line) for line in noted.read_text().splitlines()] if noted.exists() else []
    return run, calls, json.loads((here / "project.json").read_text())


def zones(calls: list[list[str]], *words: str) -> list[str]:
    """The zone of each call that starts with the words."""
    return [options(c)["--zone"] for c in calls if c[:len(words)] == list(words)]


def shown(run: subprocess.CompletedProcess, calls: list[list[str]]) -> list[str]:
    """Each secret the run printed or gave a command in its words, where ps shows it."""
    words = [w for c in calls for w in c]
    return [s for s in (TOKEN, DEV_TOKEN, KEY, ACCESS, BROWSER)
            if s in run.stdout + run.stderr or any(s in w for w in words)]


def servers(zone: str) -> dict:
    """The live machine and the development one in the zone, each with its own data disk."""
    return {"estim": {zone: "estim-data"}, "estim-dev": {zone: "estim-dev-data"}}


def put_on(calls: list[list[str]]) -> list[str]:
    """Each machine the run ran deploy/machine.sh on."""
    return [c[2] for c in calls
            if c[:2] == ["compute", "ssh"] and "estim-machine.sh" in options(c).get("--command", "")]


def test_a_new_project_gets_all_of_it_in_the_first_zone_and_the_tokens_and_key_only_in_their_secrets(clone, tmp_path):
    run, calls, project = golive(clone, tmp_path / "run", NEW)
    assert run.returncode == 0, run.stderr
    assert project["machines"] == servers(ZONES[0])
    assert project["disks"] == {"estim-data": {ZONES[0]: MARKED}, "estim-dev-data": {ZONES[0]: MARKED}}
    assert (tmp_path / "run" / "secret-ai-gateway-token").read_text() == TOKEN
    assert (tmp_path / "run" / "secret-ai-gateway-dev-token").read_text() == DEV_TOKEN
    assert (tmp_path / "run" / "secret-identity-api-key").read_text() == KEY + "\n"    # as gcloud prints a value
    assert shown(run, calls) == []


def words_of(name: str, host: str, gateway: str, commit: str) -> list[str]:
    """What deploy/machine.sh takes on the server's machine from golive.sh at the commit."""
    return [host, commit, "https://github.com/example/estim-os.git", f"PROJECT-{name}-backups",
            f"https://{gateway}.invalid", f"{gateway}-token"]


def test_a_new_project_gets_a_development_server_beside_the_live_one_with_its_own_machine_disk_and_address(
        clone, tmp_path):
    """Both in the live one's zone, each with its own outside address, and this commit on both, the development one
    at dev.<host>. The run says which address each host is to point at."""
    run, calls, project = golive(clone, tmp_path / "run", NEW)
    assert run.returncode == 0, run.stderr
    assert project["machines"] == servers(ZONES[0])
    assert project["disks"] == {"estim-data": {ZONES[0]: MARKED}, "estim-dev-data": {ZONES[0]: MARKED}}
    assert [c[3] for c in calls if c[:3] == ["compute", "addresses", "create"]] == ["estim", "estim-dev"]
    made = {c[3]: options(c) for c in calls if c[:3] == ["compute", "instances", "create"]}
    assert {name: (o["--address"], o["--disk"]) for name, o in made.items()} == {
        "estim": ("203.0.113.5", "name=estim-data,device-name=estim-data,mode=rw,auto-delete=no"),
        "estim-dev": ("203.0.113.6", "name=estim-dev-data,device-name=estim-data,mode=rw,auto-delete=no")}
    assert project["ran"] == {"estim": words_of("estim", "estim.example.se", "ai-gateway", head(clone)),
                              "estim-dev": words_of("estim-dev", "dev.estim.example.se", "ai-gateway-dev", head(clone))}
    told = [line.split() for line in run.stdout.splitlines() if re.fullmatch(r"  \S+ A \S+", line)]
    assert told == [["estim.example.se", "A", "203.0.113.5"], ["dev.estim.example.se", "A", "203.0.113.6"]]


def test_the_development_server_reads_the_development_ai_gateways_token_and_nothing_of_the_live_one(clone, tmp_path):
    """Each server runs as an identity of its own, which reads its own AI gateway's token and the log-in's key and adds
    to its own bucket of backups: the development server cannot reach the production AI gateway, and nothing it backs
    up lies where the live server's backups do."""
    run, calls, project = golive(clone, tmp_path / "run", NEW)
    assert run.returncode == 0, run.stderr
    assert (tmp_path / "run" / "secret-ai-gateway-dev-token").read_text() == DEV_TOKEN
    for sa, name, gateway in [(SA, "estim", "ai-gateway"), (DEV_SA, "estim-dev", "ai-gateway-dev")]:
        assert [g[:2] for g in grants(calls) if g[2] == f"serviceAccount:{sa}"] == [
            ("projects PROJECT", "roles/firebaseauth.viewer"),
            (f"secrets {gateway}-token", "roles/secretmanager.secretAccessor"),
            ("secrets identity-api-key", "roles/secretmanager.secretAccessor"),
            (f"storage buckets gs://PROJECT-{name}-backups", "roles/storage.objectCreator")]
        [made] = [options(c) for c in calls if c[:4] == ["compute", "instances", "create", name]]
        assert made["--service-account"] == sa
        assert project["ran"][name][3:] == [f"PROJECT-{name}-backups", f"https://{gateway}.invalid", f"{gateway}-token"]


def test_a_second_run_makes_nothing_and_puts_this_commit_on_the_development_server_alone(clone, tmp_path):
    _, _, first = golive(clone, tmp_path / "first", NEW)
    made = first | {"made": True}
    run, calls, again = golive(clone, tmp_path / "second", made)
    assert run.returncode == 0, run.stderr
    assert again == made
    assert [c for c in calls if {"create", "create-oidc"} & set(c)] == []
    assert put_on(calls) == ["estim-dev"]
    assert "The live server runs a version already: it stays, with its host and repository" in run.stdout


# The live server as it is before its first run of golive.sh from this commit: its machine runs an older commit, put
# there by the deploy of a merge with the words of deploy/machine.sh from before the token's secret was one of them.
OLDER_LIVE = ["estim.example.se", "a" * 40, "https://github.com/example/estim-os.git", "PROJECT-estim-backups",
              "https://ai-gateway.invalid"]


def test_a_run_over_a_live_server_that_runs_a_version_leaves_it_and_makes_the_development_server(clone, tmp_path):
    _, _, first = golive(clone, tmp_path / "first", NEW)
    live = first | {"machines": {"estim": first["machines"]["estim"]},
                    "disks": {"estim-data": first["disks"]["estim-data"]}, "iap": {"estim": first["iap"]["estim"]},
                    "ran": {"estim": OLDER_LIVE}}
    run, calls, project = golive(clone, tmp_path / "second", live)
    assert run.returncode == 0, run.stderr
    assert project["ran"] == {"estim": OLDER_LIVE,
                              "estim-dev": words_of("estim-dev", "dev.estim.example.se", "ai-gateway-dev", head(clone))}
    assert put_on(calls) == ["estim-dev"]
    assert [c for c in calls if c[:2] == ["compute", "scp"] and c[3].startswith("estim:")] == []
    assert project["machines"] == servers(ZONES[0])


def test_a_live_machine_that_does_not_say_whether_it_runs_a_version_gets_nothing_and_stops_the_run(clone, tmp_path):
    _, _, first = golive(clone, tmp_path / "first", NEW)
    run, calls, project = golive(clone, tmp_path / "second", first | {"ran": {}, "unreachable": ["estim"]})
    assert run.returncode == 1
    assert run.stderr.splitlines()[-1] == ("golive.sh: the machine estim did not say whether it runs a version, so "
                                           "nothing was put on it: run this again")
    assert put_on(calls) == [] and project["ran"] == {}


def test_a_project_without_the_development_ai_gateway_stops_the_run_before_it_makes_anything(clone, tmp_path):
    start = NEW | {"tokens": {"ai-gateway": TOKEN}}
    run, calls, project = golive(clone, tmp_path / "run", start)
    assert run.returncode == 1
    assert run.stderr == "golive.sh: no development AI gateway in PROJECT: ai_gateway/golive-dev.sh comes first\n"
    assert [c[:3] for c in calls if c[0] != "curl"] == [["run", "services", "describe"]] * 2
    assert project == start


@pytest.mark.parametrize(("main_at", "said"), [
    ("f" * 40, f"this clone is at {{head}}, not main's newest {'f' * 40}, so nothing ran: run git checkout main && "
     "git pull, then this again"),
    ("unreachable", "could not ask GitHub for main's newest commit, so nothing ran: run this again where GitHub "
     "answers"),
], ids=["behind-main", "without-github"])
def test_a_clone_that_is_not_mains_newest_stops_the_run_before_it_asks_google_anything(clone, tmp_path, main_at, said):
    """Cloud Shell keeps an earlier clone, and golive.sh puts its clone's commit on the machine: from a clone behind
    main, or from a branch that is on GitHub, it would put that code over main's and say it was done."""
    run, calls, project = golive(clone, tmp_path / "run", NEW, MAIN_AT=main_at)
    assert (run.returncode, run.stdout, calls, project) == (1, "", [], NEW)
    assert run.stderr == f"golive.sh: {said.format(head=head(clone))}\n"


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
            for c in calls if c[0] == "curl" and any(w.startswith(GOOGLE) for w in c)]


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
    assert project["machines"] == servers(ZONES[1])    # the development machine in the live one's zone
    assert project["disks"] == {"estim-data": {ZONES[0]: STAMPED, ZONES[1]: MARKED},
                                "estim-dev-data": {ZONES[1]: MARKED}}
    assert zones(calls, "compute", "instances", "create") == [ZONES[0], ZONES[1], ZONES[1]]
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

    # The live machine is gone, its disk with the data stays (auto-delete=no), and zone a's stamped blank is first in
    # order. Made anew, it runs no version, so it takes this commit again.
    lost = project | {"machines": {"estim-dev": project["machines"]["estim-dev"]}}
    run, calls, project = golive(clone, tmp_path / "third", lost)
    assert run.returncode == 0, run.stderr
    assert project == lost | {"machines": servers(ZONES[1])}
    assert zones(calls, "compute", "instances", "create") == ZONES[1:2]
    assert put_on(calls) == ["estim", "estim-dev"]


def test_a_run_with_every_zone_full_leaves_no_mark_and_a_later_run_gets_the_machine_up(clone, tmp_path):
    run, calls, project = golive(clone, tmp_path / "full", STUCK | {"full": ZONES})
    assert run.returncode != 0
    assert project["machines"] == {}
    assert project["disks"] == {"estim-data": dict.fromkeys(ZONES, STAMPED)}

    run, calls, project = golive(clone, tmp_path / "b", project | {"full": [ZONES[0], ZONES[2]]})
    assert run.returncode == 0, run.stderr
    assert project["machines"] == servers(ZONES[1])
    assert project["disks"] == {"estim-data": {ZONES[0]: STAMPED, ZONES[1]: MARKED, ZONES[2]: STAMPED},
                                "estim-dev-data": {ZONES[1]: MARKED}}
    assert set(zones(calls, "compute", "ssh") + zones(calls, "compute", "scp")) == {ZONES[1]}


def test_a_machine_whose_disk_has_no_mark_gets_it_on_the_next_run(clone, tmp_path):
    """The script died between making the live machine and marking its disk, so before it put a version there."""
    start = STUCK | {"machines": {"estim": {ZONES[1]: "estim-data"}},
                     "disks": {"estim-data": {ZONES[0]: STAMPED, ZONES[1]: STAMPED}}}
    run, calls, project = golive(clone, tmp_path / "run", start)
    assert run.returncode == 0, run.stderr
    assert [c[3] for c in calls if c[:2] == ["compute", "instances"] and "create" in c] == ["estim-dev"]
    assert project == start | {"machines": servers(ZONES[1]),
                               "disks": {"estim-data": {ZONES[0]: STAMPED, ZONES[1]: MARKED},
                                         "estim-dev-data": {ZONES[1]: MARKED}},
                               "iap": project["iap"], "watch": project["watch"], "ran": project["ran"]}
    assert {name: list(tunnels) for name, tunnels in project["iap"].items()} == {"estim": ZONES[1:2],
                                                                                "estim-dev": ZONES[1:2]}
    assert tunnel_users(project, "estim", ZONES[1]) == [f"serviceAccount:{DEPLOY}"]
    assert put_on(calls) == ["estim", "estim-dev"]


# The machine is gone and its disk held the data in zone b: it goes nowhere else, and two such disks stop it.
LOST = STUCK | {"disks": {"estim-data": {ZONES[0]: STAMPED, ZONES[1]: MARKED}}, "full": []}


@pytest.mark.parametrize(("start", "tried"), [
    (STUCK | {"refuse": QUOTA, "full": []}, ZONES[:1]),
    (LOST | {"full": ZONES[1:2]}, ZONES[1:2]),
    (LOST | {"disks": {"estim-data": dict.fromkeys(ZONES[:2], MARKED)}}, []),
    (LOST | {"outage": "ERROR: (gcloud.compute.disks.list) Some requests did not succeed:\n - Backend Error"}, []),
])
def test_a_create_that_fails_for_any_reason_but_a_full_zone_stops_it_and_so_does_the_last_zone_it_may_go_to(
        clone, tmp_path, start, tried):
    run, calls, project = golive(clone, tmp_path / "run", start)
    assert run.returncode != 0
    assert zones(calls, "compute", "instances", "create") == tried
    assert project["machines"] == {}
    assert [d["labels"] for zs in project["disks"].values() for d in zs.values()] == [
        d["labels"] for zs in start["disks"].values() for d in zs.values()]
    assert zones(calls, "compute", "ssh") + zones(calls, "compute", "scp") == []
    assert [c for c in calls if "delete" in c] == []
    assert (start["refuse"] or start["outage"] or "golive.sh: ") in run.stderr


def tunnel_users(project: dict, machine: str, zone: str) -> list[str]:
    """Who may use IAP's tunnel to the machine in the zone."""
    bindings = project["iap"].get(machine, {}).get(zone, {}).get("bindings", [])
    return [m for b in bindings if b["role"] == "roles/iap.tunnelResourceAccessor" for m in b["members"]]


def grants(calls: list[list[str]]) -> list[tuple[str, str, str]]:
    """Each grant the run made, as (where it sits, role, to whom): gcloud's add-iam-policy-binding, and IAP's
    setIamPolicy, which holds the tunnel's whole policy."""
    out = []
    for c in calls:
        if "add-iam-policy-binding" in c:
            i, o = c.index("add-iam-policy-binding"), options(c)
            out.append((" ".join([*c[:i], c[i + 1], o.get("--zone", "")]).strip(), o["--role"], o["--member"]))
        elif c[0] == "curl" and (url := next((w for w in c if w.endswith(":setIamPolicy")), None)):
            zone, _, machine = url.split("/zones/")[1].removesuffix(":setIamPolicy").partition("/instances/")
            policy = json.loads(c[c.index("--data-binary") + 1])["policy"]
            out += [(f"iap tunnel {machine} {zone}", b["role"], m) for b in policy["bindings"] for m in b["members"]]
    return sorted(out)


def to_deploy(calls: list[list[str]]) -> list[tuple[str, str, str]]:
    """The grants to the deploy account, and the one on it."""
    return [g for g in grants(calls) if DEPLOY in g[0] + g[2]]


AS_DEPLOY = f"serviceAccount:{DEPLOY}"
# Root on each machine through IAP, and no more: the instance's own policy and IAP's tunnel to it; acting as the
# machine's identity, without which OS Login lets no one onto a machine that runs as it; and on the project only the
# one permission gcloud compute ssh reads there (compute.projects.get). Only main of the repository gets to be it.
TO_DEPLOY = sorted([
    (f"iam service-accounts {DEPLOY}", "roles/iam.workloadIdentityUser",
     f"principalSet://iam.googleapis.com/{POOL}/attribute.repository_id/{REPOSITORY}"),
    ("projects PROJECT", "projects/PROJECT/roles/estimDeploy", AS_DEPLOY),
    *[g for sa, machine in [(SA, "estim"), (DEV_SA, "estim-dev")] for g in [
        (f"iam service-accounts {sa}", "roles/iam.serviceAccountUser", AS_DEPLOY),
        (f"compute instances {machine} {ZONES[0]}", "roles/compute.osAdminLogin", AS_DEPLOY),
        (f"iap tunnel {machine} {ZONES[0]}", "roles/iap.tunnelResourceAccessor", AS_DEPLOY)]],
])


def test_a_new_project_gets_a_deploy_account_for_main_of_this_repository_that_reaches_only_the_two_machines(
        clone, tmp_path):
    run, calls, project = golive(clone, tmp_path / "run", NEW)
    assert run.returncode == 0, run.stderr
    assert project["deploy"] == DEPLOYED    # the provider's condition word for word, the role's one permission
    assert to_deploy(calls) == TO_DEPLOY
    assert tunnel_users(project, "estim", ZONES[0]) == tunnel_users(project, "estim-dev", ZONES[0]) == [AS_DEPLOY]
    assert shown(run, calls) == []


MAIN = {"repository_id": str(REPOSITORY), "ref": "refs/heads/main", "event_name": "push"}


@pytest.mark.parametrize(("claims", "admitted"), [
    (MAIN, True),
    (MAIN | {"event_name": "workflow_dispatch"}, True),
    (MAIN | {"ref": "refs/heads/g-deploy-from-ci"}, False),
    (MAIN | {"ref": "refs/pull/80/merge", "event_name": "pull_request"}, False),
    (MAIN | {"event_name": "pull_request_target"}, False),    # its ref is the base branch
    (MAIN | {"event_name": "issue_comment"}, False),    # its ref is the default branch
    (MAIN | {"event_name": "schedule"}, False),
    (MAIN | {"repository_id": str(REPOSITORY + 1)}, False),    # a fork, or any other repository
], ids=["push-to-main", "by-hand-on-main", "branch", "pull-request", "pull-request-target", "comment", "schedule",
        "fork"])
def test_google_gives_the_token_only_to_a_push_or_a_start_by_hand_on_main_of_this_repository(claims, admitted):
    """The claims of GitHub's token for the run, against the provider's condition as golive.sh sets it. Google reads
    the condition as CEL; its == && || read alike in Python."""
    cel = PROVIDER["condition"].replace("&&", "and").replace("||", "or")
    assert eval(re.sub(r"assertion\.(\w+)", r"claims['\1']", cel), {"__builtins__": {}}, {"claims": claims}) is admitted


def made_for_the_deploy(calls: list[list[str]]) -> list[list[str]]:
    """The calls that make a part of the deploy from GitHub."""
    parts = {"github", "estim-os-main", "estim-deploy", "estimDeploy"}
    return [c for c in calls if {"create", "create-oidc"} & set(c) and parts & set(c)]


def test_a_second_run_changes_nothing_of_the_deploy_from_github_and_sets_back_a_condition_changed_in_the_console(
        clone, tmp_path):
    _, _, project = golive(clone, tmp_path / "first", NEW)
    run, calls, again = golive(clone, tmp_path / "second", project)
    assert run.returncode == 0, run.stderr
    assert again == project
    assert made_for_the_deploy(calls) == []
    assert [g for g in grants(calls) if g[0].startswith("iap ")] == []

    wide = PROVIDER | {"condition": f"assertion.repository_id == '{REPOSITORY}'"}    # any branch, event or request
    run, calls, again = golive(clone, tmp_path / "third", project | {"deploy": DEPLOYED | {"provider": wide}})
    assert run.returncode == 0, run.stderr
    assert again == project
    assert made_for_the_deploy(calls) == []


RUNS = f"projects/{NUMBER}/locations/global/workloadIdentityPools/golive"
OWNER_ID = 581204    # as the stand-in has GitHub give the id of the owner example
SUBJECT = f"repo:example@{OWNER_ID}/estim-os@{REPOSITORY}"    # how the repository's runs name themselves to Google


def test_a_new_project_gets_estim_golive_for_one_subject_in_a_pool_of_its_own_and_the_deploy_account_gains_nothing(
        clone, tmp_path):
    run, calls, _ = golive(clone, tmp_path / "run", NEW)
    assert run.returncode == 0, run.stderr
    assert [g for g in grants(calls) if GOLIVE in g[0] + g[2]] == sorted(
        [(f"iam service-accounts {GOLIVE}", "roles/iam.workloadIdentityUser",
          f"principal://iam.googleapis.com/{RUNS}/subject/{SUBJECT}:environment:golive")]
        + [("projects PROJECT", role, f"serviceAccount:{GOLIVE}") for role in RUNNER_ROLES])
    assert to_deploy(calls) == TO_DEPLOY
    [made] = [c for c in calls if c[:4] == ["iam", "workload-identity-pools", "providers", "create-oidc"]
              and c[4] == "golive"]
    assert options(made) == {"--location": "global", "--workload-identity-pool": "golive",
                             "--issuer-uri": "https://token.actions.githubusercontent.com",
                             "--attribute-mapping": "google.subject=assertion.sub",
                             "--attribute-condition": run_condition(str(REPOSITORY), "example/estim-os"),
                             "--project": "PROJECT", "--quiet": ""}
    assert shown(run, calls) == []


def test_a_repository_whose_runs_name_themselves_otherwise_stops_the_run_before_anything_is_made(clone, tmp_path):
    """The one grant to estim-golive names the subject in GitHub's default form; a repository whose runs name themselves
    otherwise would never match it, so the run says why and asks Google nothing."""
    run, calls, project = golive(clone, tmp_path / "run", NEW | {"subject": "custom"})
    assert run.returncode == 1
    assert run.stderr == ("golive.sh: the runs of example/estim-os name themselves otherwise than by GitHub's default: "
                          "\n")
    assert {c[0] for c in calls} == {"curl"} and project == NEW | {"subject": "custom"}


def job(file: str, ref: str = "refs/heads/main", event: str = "workflow_dispatch", environment: str = "",
        repository: str = "example/estim-os", prefix: str = SUBJECT, repository_id: int = REPOSITORY) -> dict:
    """The claims of GitHub's token for a job of the workflow file, as GitHub's page on them gives them: the subject
    names the environment when the job names one, else a pull request, else the ref."""
    sub = (f"{prefix}:environment:{environment}" if environment else f"{prefix}:pull_request"
           if event.startswith("pull_request") else f"{prefix}:ref:{ref}")
    claims = {"repository_id": str(repository_id), "ref": ref, "event_name": event, "sub": sub,
              "workflow_ref": f"{repository}/.github/workflows/{file}@{ref}"}
    return claims | ({"environment": environment} if environment else {})


def admitted(condition: str, claims: dict) -> bool:
    """Google reads the condition as CEL; its == && || read alike in Python. A claim the token lacks is no value."""
    cel = condition.replace("&&", "and").replace("||", "or")
    return eval(re.sub(r"assertion\.(\w+)", r"claims.get('\1')", cel), {"__builtins__": {}}, {"claims": claims})


GOLIVE_JOB = job("golive.yml", environment="golive")


@pytest.mark.parametrize("claims", [
    GOLIVE_JOB | {"repository_id": str(REPOSITORY + 1)},
    GOLIVE_JOB | {"ref": "refs/heads/k-golive"},
    GOLIVE_JOB | {"event_name": "push"},
    GOLIVE_JOB | {"environment": "production"},
    {k: v for k, v in GOLIVE_JOB.items() if k != "environment"},
    GOLIVE_JOB | {"workflow_ref": "example/estim-os/.github/workflows/deploy.yml@refs/heads/main"},
    GOLIVE_JOB | {"workflow_ref": "example/estim-os/.github/workflows/golive.yml@refs/heads/k-golive"},
], ids=["another-repository", "another-branch", "a-push", "another-environment", "no-environment", "another-file",
        "the-file-of-another-branch"])
def test_the_provider_golive_lets_in_golive_yml_on_main_by_hand_in_its_environment_and_nothing_else(made_new, claims):
    """Each claim the condition golive.sh sets on the provider golive names is checked on its own."""
    [condition] = [options(c)["--attribute-condition"] for c in made_new
                   if c[:5] == ["iam", "workload-identity-pools", "providers", "create-oidc", "golive"]]
    assert admitted(condition, GOLIVE_JOB)
    assert not admitted(condition, claims)


def becomes(calls: list[list[str]], claims: dict) -> set[str]:
    """The accounts a job with the claims can become, by the providers and the grants the run made. Google lets the
    token in through a provider whose condition holds, and names the job in that provider's pool by its subject and by
    each attribute the provider maps; an account is reached when its Workload Identity User grants name the job."""
    names = set()
    for c in calls:
        if c[:4] != ["iam", "workload-identity-pools", "providers", "create-oidc"]:
            continue
        o = options(c)
        if not admitted(o["--attribute-condition"], claims):
            continue
        pool = f"iam.googleapis.com/projects/{NUMBER}/locations/global/workloadIdentityPools/"
        pool += o["--workload-identity-pool"]
        names.add(f"principalSet://{pool}/*")
        for pair in o["--attribute-mapping"].split(","):
            target, _, claim = pair.partition("=assertion.")
            names.add(f"principal://{pool}/subject/{claims[claim]}" if target == "google.subject"
                      else f"principalSet://{pool}/{target}/{claims[claim]}")
    return {where.split()[-1].split("@")[0] for where, role, member in grants(calls)
            if role == "roles/iam.workloadIdentityUser" and member in names}


# Each kind of run GitHub can start here, and the accounts its job can become. A job that names the environment golive
# starts only once the owner approves it, so before that it has no token at all; and GitHub lets only main run there.
FORK = {"repository": "someone/estim-os", "prefix": f"repo:someone@7/estim-os@{REPOSITORY + 1}",
        "repository_id": REPOSITORY + 1}
RUNS_OF_GITHUB = {
    "a push to main": (job("deploy.yml", event="push"), {"estim-deploy"}),
    "deploy.yml by hand on main": (job("deploy.yml"), {"estim-deploy"}),
    "a pull request, from a branch or a fork": (job("check.yml", "refs/pull/7/merge", "pull_request"), set()),
    "pull_request_target, on main": (job("review.yml", event="pull_request_target"), set()),
    "golive.yml by hand on another branch": (job("golive.yml", "refs/heads/k-golive", environment="golive"), set()),
    "golive.yml by hand on main, approved": (GOLIVE_JOB, {"estim-deploy", "estim-golive"}),
    "another workflow by hand on main, in golive": (job("other.yml", environment="golive"), {"estim-deploy"}),
    "another workflow on a push to main, in golive": (job("other.yml", event="push", environment="golive"),
                                                      {"estim-deploy"}),
    "a schedule on main, in golive": (job("golive.yml", event="schedule", environment="golive"), set()),
    "golive.yml by hand on main of a fork": (job("golive.yml", environment="golive", **FORK), set()),
}


@pytest.fixture(scope="module")
def made_new(clone, tmp_path_factory) -> list[list[str]]:
    """The calls of a run on a new project."""
    run, calls, _ = golive(clone, tmp_path_factory.mktemp("new") / "run", NEW)
    assert run.returncode == 0, run.stderr
    return calls


@pytest.mark.parametrize("run_of_github", RUNS_OF_GITHUB)
def test_only_golive_yml_by_hand_on_main_in_its_environment_becomes_estim_golive(made_new, run_of_github):
    claims, accounts = RUNS_OF_GITHUB[run_of_github]
    assert becomes(made_new, claims) == accounts


def test_a_second_run_changes_nothing_of_estim_golive_and_sets_back_its_condition(clone, tmp_path):
    _, _, project = golive(clone, tmp_path / "first", NEW)
    run, calls, _ = golive(clone, tmp_path / "second", project | {"made": True})
    assert run.returncode == 0, run.stderr
    assert [c for c in calls if {"create", "create-oidc"} & set(c) and {"golive", "estim-golive"} & set(c)] == []
    [set_back] = [c for c in calls if c[:5] == ["iam", "workload-identity-pools", "providers", "update-oidc", "golive"]]
    assert options(set_back)["--attribute-condition"] == run_condition(str(REPOSITORY), "example/estim-os")


def watching(project: dict) -> tuple[list[dict], list[tuple[str, str]], list[dict]]:
    """The uptime checks without the names Google gives them, each email channel as its type and address, and the
    alerting policies without their names."""
    w = project["watch"]
    return ([{k: v for k, v in c.items() if k != "name"} for c in w["checks"]],
            [(c["type"], c["email"]) for c in w["channels"]], [{k: v for k, v in p.items() if k != "name"}
                                                                 for p in w["policies"]])


def asking(host: str) -> dict:
    """The uptime check golive.sh makes: the server's 401 to /api/projects, through https on a valid certificate."""
    return {"displayName": "estim", "host": host, "project": "PROJECT", "protocol": "https", "path": "/api/projects",
            "ssl": "true", "period": "1", "timeout": "10", "codes": "401"}


def test_the_outside_check_asks_the_host_for_the_servers_401_and_mails_the_account_that_ran_it(clone, tmp_path):
    run, _, project = golive(clone, tmp_path / "run", NEW)
    assert run.returncode == 0, run.stderr
    checks, channels, policies = watching(project)
    assert checks == [asking("estim.example.se")]
    assert channels == [("email", "owner@example.com")]
    assert policies == [alert(project["watch"]["channels"][0]["name"])]


def test_alert_email_names_whom_it_mails_and_each_run_sets_back_the_check_and_the_policy(clone, tmp_path):
    _, _, project = golive(clone, tmp_path / "first", NEW, ALERT_EMAIL="alerts@example.com")
    to = project["watch"]["channels"][0]["name"]
    assert watching(project)[1:] == ([("email", "alerts@example.com")], [alert(to)])

    w = project["watch"]
    changed = project | {"watch": w | {"checks": [w["checks"][0] | {"path": "/", "codes": "200", "period": "15"}],
                                       "policies": [w["policies"][0] | {"notificationChannels": []}]}}
    run, calls, again = golive(clone, tmp_path / "second", changed, ALERT_EMAIL="alerts@example.com")
    assert run.returncode == 0, run.stderr
    assert again == project
    assert [c for c in calls if "monitoring" in c[:2] and "create" in c] == []

    run, calls, moved = golive(clone, tmp_path / "third", project, "app.example.se", ALERT_EMAIL="alerts@example.com")
    assert run.returncode == 0, run.stderr
    assert watching(moved) == ([asking("estim.example.se"), asking("app.example.se")],
                               [("email", "alerts@example.com")], [alert(to, "app.example.se")])


def test_a_later_run_with_another_alert_email_mails_the_new_address(clone, tmp_path):
    _, _, first = golive(clone, tmp_path / "first", NEW, ALERT_EMAIL="wrong@example.com")
    run, _, again = golive(clone, tmp_path / "second", first, ALERT_EMAIL="alerts@example.com")
    assert run.returncode == 0, run.stderr
    w = again["watch"]
    assert watching(again)[1:] == ([("email", "wrong@example.com"), ("email", "alerts@example.com")],
                                   [alert(w["channels"][1]["name"])])
    assert w["policies"][0]["name"] == first["watch"]["policies"][0]["name"]


# A channel and a policy of the project's own, which golive.sh leaves as they are.
THEIRS = {"channels": [{"name": "projects/PROJECT/notificationChannels/9001", "displayName": "billing",
                        "type": "email", "email": "billing@example.com"}],
          "policies": [{"name": "projects/PROJECT/alertPolicies/9002", "displayName": "billing", "combiner": "OR",
                        "notificationChannels": ["projects/PROJECT/notificationChannels/9001"], "conditions": []}]}


def test_a_projects_own_policy_and_email_channel_stay_as_they_are_and_ours_come_beside_them(clone, tmp_path):
    run, _, project = golive(clone, tmp_path / "run", NEW | {"watch": NEW["watch"] | THEIRS})
    assert run.returncode == 0, run.stderr
    channels, policies = project["watch"]["channels"], project["watch"]["policies"]
    assert (channels[0], policies[0]) == (THEIRS["channels"][0], THEIRS["policies"][0])
    assert [(c["type"], c["email"]) for c in channels[1:]] == [("email", "owner@example.com")]
    assert watching(project)[2][1:] == [alert(channels[1]["name"])]


def test_a_run_with_no_alert_email_and_no_account_stops_before_it_makes_anything(clone, tmp_path):
    nobody = NEW | {"account": None}
    run, calls, project = golive(clone, tmp_path / "run", nobody)
    assert run.returncode == 1
    assert run.stderr.splitlines()[-1] == ("golive.sh: no ALERT_EMAIL and no account in gcloud's config: the outside "
                                           "check has no one to mail")
    assert calls[-1] == ["config", "get-value", "account"]
    assert project == nobody


WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
GOLIVE_FLOW = ROOT / ".github" / "workflows" / "golive.yml"


def secrets(flow: Path) -> set[str]:
    return set(re.findall(r"\$\{\{ secrets\.(\w+) \}\}", flow.read_text()))


def test_the_run_prints_the_actions_secrets_the_deploy_and_golive_yml_read_and_no_secret_of_googles(clone, tmp_path):
    """golive.yml's own are secrets of its environment golive, which a job reads only once the owner approves it."""
    run, calls, _ = golive(clone, tmp_path / "run", NEW)
    lines = [shlex.split(line) for line in run.stdout.splitlines() if line.startswith("  gh secret set ")]
    assert {w[w.index("--repo") + 1] for w in lines} == {"example/estim-os"}
    told = {(w[3], w[w.index("--env") + 1] if "--env" in w else ""): w[w.index("--body") + 1] for w in lines}
    assert told == {("DEPLOY_PROVIDER", ""): f"{POOL}/providers/estim-os-main", ("DEPLOY_ACCOUNT", ""): DEPLOY,
                    ("DEPLOY_PROJECT", ""): "PROJECT", ("DEPLOY_ZONE", ""): ZONES[0],
                    ("PROBE_HOST", ""): "estim.example.se", ("GOLIVE_PROVIDER", "golive"): f"{RUNS}/providers/golive",
                    ("GOLIVE_ACCOUNT", "golive"): GOLIVE, ("ALERT_EMAIL", "golive"): "owner@example.com"}
    assert secrets(WORKFLOW) == {name for name, _ in told if name.startswith("DEPLOY_")}
    assert secrets(GOLIVE_FLOW) == {name for name, env in told if env} | {"DEPLOY_PROJECT", "PROBE_HOST"}
    assert shown(run, calls) == []


def test_a_repository_github_gives_no_id_of_stops_the_run_before_it_asks_google_anything(clone, tmp_path):
    run, calls, _ = golive(clone, tmp_path / "run", NEW | {"github": None})
    assert run.returncode != 0
    assert "GitHub gives no id of example/estim-os" in run.stderr
    assert [c for c in calls if c[0] != "curl"] == []


def test_what_the_setup_gives_the_machine_a_deploy_from_github_finds_there():
    """golive.sh gives deploy/machine.sh the host, the repository, the bucket, the AI gateway and its token's secret
    with the commit, and deploy/ship.sh gives it only the commit: what the first leaves in /etc/estim/deploy is all the
    second needs. The rehearsal has no bucket or gateway, so it cannot see one left out."""
    text = (ROOT / "deploy" / "machine.sh").read_text()
    given = re.search(r"^  (REHEARSE= HOST=\$1 COMMIT=\$2 .*)$", text, re.M)
    assert given
    kept = re.search(r"printf '([^']*)' (.*?) > \"\$SETTINGS\.new\"", text, re.S)
    assert kept
    assert sorted(w.split("=")[0] for w in given[1].split() if not w.startswith("COMMIT=")) == sorted(
        re.findall(r"([A-Z]+)=%q", kept[1])) == sorted(re.findall(r'"\$(\w+)"', kept[2]))


SHIP_FLAGS = ["--zone=europe-north1-b", "--tunnel-through-iap", "--ssh-key-expire-after=1h",
              "--project=secret-project-4471", "--quiet"]
# What gcloud says on the runner, and the machine would say were it not in its journal: the account, the project, the
# zone and the host. None of it may reach the public log, nor the token in the credentials file.
SAID = ["sa_104857600012", "secret-project-4471", "europe-north1-b", "estim.example.se", "the-request-token"]
GCLOUD = """import json, os, sys
with open(os.path.join(os.environ["STANDIN"], "calls.jsonl"), "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
words = [w for w in sys.argv[1:] if not w.startswith("--")]
print("Authenticated as estim-deploy@secret-project-4471.iam.gserviceaccount.com")
print("Using OS Login user [sa_104857600012] for projects/secret-project-4471/zones/europe-north1-b", file=sys.stderr)
lost = words[:2] == ["compute", "ssh"] and os.environ["MACHINE"] == "-"
if " ".join(words[:2]) == os.environ.get("REFUSE") or lost:
    print("ERROR: (gcloud) PERMISSION_DENIED: estim-deploy@secret-project-4471", file=sys.stderr)
    sys.exit(1)
if words[:2] == ["compute", "scp"]:
    with open(words[2]) as sent, open(os.path.join(os.environ["STANDIN"], "copied"), "w") as copied:
        copied.write(sent.read())
if words[:2] == ["compute", "ssh"]:
    print("Done: https://estim.example.se serves it")
    print(os.environ["MACHINE"])
"""


# GitHub's API as gh gives it to the run: a commit's statuses are what STATUSES holds, or GitHub answers nothing.
GH = """import json, os, sys
with open(os.path.join(os.environ["STANDIN"], "calls.jsonl"), "a") as calls:
    calls.write(json.dumps(["gh", *sys.argv[1:]]) + "\\n")
if os.environ["STATUSES"] == "-":
    print("HTTP 502: Bad Gateway (https://api.github.com/repos/example/estim-os)", file=sys.stderr)
    sys.exit(1)
print(os.environ["STATUSES"])
"""


@pytest.fixture
def shipping(tmp_path) -> tuple[Path, dict[str, str]]:
    """A clone with deploy/ship.sh whose origin's main is its HEAD, and the environment deploy.yml gives ship.sh, with
    a gcloud first on the PATH that notes its calls and says what the real one says, and keeps the file it copies, and
    a gh that notes its calls among them."""
    git = shutil.which("git")
    assert git
    origin, repo, bin_ = tmp_path / "origin.git", tmp_path / "estim-os", tmp_path / "bin"
    (repo / "deploy").mkdir(parents=True)
    bin_.mkdir()
    for name in ("ship.sh", "machine.sh", "rollback.sh"):
        shutil.copy(ROOT / "deploy" / name, repo / "deploy")
    home = {"HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run([git, "init", "-q", "--bare", str(origin)], check=True, env=home)
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "-"],
                 ["remote", "add", "origin", str(origin)], ["push", "-q", "origin", "HEAD:refs/heads/main"]):
        subprocess.run([git, *args], cwd=repo, check=True, env=home)
    for name, standin in (("gcloud", GCLOUD), ("gh", GH)):
        (tmp_path / f"{name}.py").write_text(standin)
        (bin_ / name).write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I {tmp_path / name}.py "$@"\n')
        (bin_ / name).chmod(0o755)
    credentials = tmp_path / "gha-creds-1.json"
    credentials.write_text('{"credential_source": {"headers": {"Authorization": "Bearer the-request-token"}}}')
    return repo, home | {"PATH": f"{bin_}:/usr/bin:/bin", "STANDIN": str(tmp_path), "CREDENTIALS": str(credentials),
                         "PROJECT": "secret-project-4471", "ZONE": "europe-north1-b", "MACHINE": "0",
                         "GITHUB_OUTPUT": str(tmp_path / "output"), "GITHUB_REPOSITORY": "example/estim-os",
                         "GH_TOKEN": "the-runs-token", "STATUSES": "[]"}


# The words deploy.yml's step runs deploy/ship.sh with on a merge to main
[MERGE] = re.findall(r"^      - run: deploy/(ship\.sh.*)$", WORKFLOW.read_text(), re.M)


def ship(repo: Path, env: dict[str, str],
         words: str = MERGE) -> tuple[subprocess.CompletedProcess, list[list[str]]]:
    """deploy/ship.sh, or another script of deploy/, with the words after it, as its workflow's step runs it, and the
    calls of gcloud it made."""
    script, *rest = words.split()
    done = subprocess.run(["bash", str(repo / "deploy" / script), *rest], capture_output=True, text=True, env=env,
                          stdin=subprocess.DEVNULL)
    noted = Path(env["STANDIN"]) / "calls.jsonl"
    return done, [json.loads(line) for line in noted.read_text().splitlines()] if noted.exists() else []


def recorded(env: dict[str, str]) -> str:
    """What ship.sh wrote for its workflow's later steps: the commit, once it runs on the server."""
    output = Path(env["GITHUB_OUTPUT"])
    return output.read_text() if output.exists() else ""


def copied(env: dict[str, str]) -> str:
    """The file ship.sh copied to the machine, which it runs there as estim-machine.sh."""
    return (Path(env["STANDIN"]) / "copied").read_text()


def git(repo: Path, *words: str) -> str:
    return subprocess.run(["git", *words], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


# What deploy/rebuild.py says last, as the machine's last line but its exit
COUNTS = rebuilding.counts(["rebuilt", "rebuilt", "same", "unbuilt", "unbuilt", "unbuilt"])


def test_a_merge_puts_mains_commit_on_the_development_machine_alone_and_passes_it_only_the_commit(shipping):
    """deploy.yml's step puts it on the development server and on no other machine: the live server takes no merge.
    It passes on the counts of the results the new version built again, which the machine says before its exit, and
    its last line names the server and the AI gateway it reaches, which the machine says after it. Then, and only
    then, it names the commit for the step that records on GitHub that it ran there."""
    repo, env = shipping
    head = git(repo, "rev-parse", "HEAD")
    done, calls = ship(repo, env | {"MACHINE": f"{COUNTS}\n0 ai-gateway-dev"})
    assert done.returncode == 0, done.stderr
    assert done.stdout == (f"ship.sh: {head} runs on the development server.\nship.sh: stored results: 2 rebuilt, 1 "
                           "the same, 3 cannot be built, 0 kept for a stored change, 0 being read, 0 failed\n"
                           f"{GREEN.format(head)}\n")
    assert done.stderr == ""
    assert calls == [
        ["auth", "login", f"--cred-file={env['CREDENTIALS']}", "--quiet"],
        ["compute", "scp", calls[1][2], "estim-dev:estim-machine.sh", *SHIP_FLAGS],
        ["compute", "ssh", "estim-dev", *SHIP_FLAGS, "--command=sudo systemd-cat -t estim-deploy bash "
         f"estim-machine.sh {head}; code=$?; sudo cat /run/estim-rebuilt 2>/dev/null; echo $code $(sudo cat "
         "/run/estim-gateway 2>/dev/null)"],
    ]
    assert copied(env) == (repo / "deploy" / "machine.sh").read_text()
    assert recorded(env) == f"commit={head}\n"


@pytest.mark.parametrize("words", ["ship.sh", "ship.sh estim-prod", "ship.sh estim", "ship.sh estim 4f0c2e1",
                                   f"ship.sh estim {'4F0C2E1' + '0' * 33}", f"ship.sh estim-dev{'0' * 40}"])
def test_ship_given_any_words_but_estim_dev_or_estim_and_a_commit_is_red_and_asks_github_and_google_nothing(shipping,
                                                                                                         words):
    """The live server takes a commit only by its 40 characters, as GitHub names it."""
    repo, env = shipping
    done, calls = ship(repo, env, words)
    assert (done.returncode, done.stdout, done.stderr) == (1, "", "ship.sh: usage: deploy/ship.sh estim-dev, the "
                                                           "development server, or deploy/ship.sh estim <commit>, the "
                                                           "live server, with the commit's 40 characters\n")
    assert calls == [] and recorded(env) == ""


@pytest.mark.parametrize(("named", "said"), [
    ("ai-gateway", "the app on the development server reaches the AI gateway ai-gateway, not its own, ai-gateway-dev: "
     "deploy/golive.sh sets the address and the token"),
    ("", "the AI gateway at the address of the development server gives its token no name of an AI gateway of this "
     "project"),
    ("secret-project-4471", "the AI gateway at the address of the development server gives its token no name"),
], ids=["production", "no-name", "another-name"])
def test_a_deploy_to_a_server_that_reaches_not_its_own_ai_gateway_is_red_and_says_so_last(shipping, named, said):
    """The name is the one the AI gateway at the address in the server's own settings gives the server's token
    (deploy/machine.sh): the development server's own, ai-gateway-dev, is the one green answer for a merge, and a name
    of neither AI gateway is not shown. Nothing is recorded on GitHub."""
    repo, env = shipping
    done, _ = ship(repo, env | {"MACHINE": f"{COUNTS}\n0 {named}"})
    assert done.returncode == 1
    lines = done.stdout.splitlines()
    assert lines[0].endswith(" runs on the development server.") and len(lines) == 2
    assert done.stderr.startswith(f"ship.sh: {said}") and done.stderr.count("\n") == 1
    assert [s for s in SAID if s in done.stdout + done.stderr] == []
    assert recorded(env) == ""


@pytest.mark.parametrize("words", [MERGE, "rollback.sh"])
@pytest.mark.parametrize("said", ["", "brf-lonnen/20260101-120000: rebuilt: bundle.json",
                                  "2 rebuilt in estim.example.se",
                                  COUNTS.replace("2 rebuilt", "2 rebuilt sa_104857600012")],
                         ids=["none", "a-run", "a-host", "counts-and-more"])
def test_a_line_from_the_machine_that_is_not_the_counts_alone_is_not_shown(shipping, words, said):
    """The public log shows the machine's line only when it is numbers and the words of deploy/rebuild.py: the journal
    holds the rest, the names of the runs among it."""
    repo, env = shipping
    script = words.split()[0]
    tail = f" {RELEASES}{OLDER} {RELEASES}{NEWER}" if script == "rollback.sh" else " ai-gateway-dev"
    done, _ = ship(repo, env | {"MACHINE": f"{said}\n0{tail}"}, words)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[1] == (f"{script}: stored results: not rebuilt, or the rebuild said no counts; the "
                                           "machine's journal says why: sudo journalctl -u estim-rebuild")
    assert [s for s in [*SAID, "brf-lonnen"] if s in done.stdout + done.stderr] == []


# deploy/machine.sh's gateway_name, as its last step runs it on the machine, against an AI gateway made here.
GREEN = "ship.sh: the app of {} on the development server reaches the AI gateway ai-gateway-dev, the development one."
[OWN] = re.findall(r"^NAME_WAIT=(\d+) NAME_EVERY=(\d+)", (ROOT / "deploy" / "machine.sh").read_text(), re.M)
WAIT, EVERY = map(int, OWN)


def named(tmp_path: Path, answers: list[tuple[float, int, str]]) -> tuple[str, list[str], int]:
    """gateway_name with $DATA/.env naming an AI gateway that gives GET /name the answers in turn, each as (seconds it
    waits first, status, body), and the last again and again, or an address where nothing listens when there are none.
    It tells the time by a clock that only its sleep moves on, so a slow machine asks as often as a fast one. Gives what
    it said, the Authorization of each ask, and the seconds it slept."""
    asked: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers.get("Authorization", ""))
            late, status, body = answers[min(len(asked), len(answers)) - 1]
            time.sleep(late)
            try:
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body.encode())
            except OSError:    # curl gave up on it
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    if answers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    else:
        server.server_close()
    (tmp_path / ".env").write_text(f"AI_GATEWAY_URL=http://127.0.0.1:{port}\nAI_GATEWAY_TOKEN=server-token\n")
    text = (ROOT / "deploy" / "machine.sh").read_text()
    [function] = re.findall(r"^gateway_name\(\) \{\n.*?^\}\n", text, re.S | re.M)
    clock = ["unset SECONDS; SECONDS=0", "sleep() { SECONDS=$((SECONDS + $1)); }"]    # unset, SECONDS counts no more
    script = "\n".join(["set -euo pipefail", f"DATA={shlex.quote(str(tmp_path))}",
                        f"NAME_WAIT={WAIT} NAME_EVERY={EVERY}", *clock, function,
                        'gateway_name; echo "$SECONDS" >&2'])
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=120)
    if answers:
        server.shutdown()
    assert done.returncode == 0, done.stderr
    return done.stdout.strip(), asked, int(done.stderr)


@pytest.mark.parametrize("answers", [
    [(11, 200, "ai-gateway-dev"), (0, 200, "ai-gateway-dev")],
    [(0, 404, "Not here."), (0, 404, "Not here."), (0, 200, "ai-gateway-dev")],
    [(0, 504, "upstream request timeout"), (0, 200, "ai-gateway-dev")],
], ids=["later-than-curl-waits", "the-code-before-get-name", "cloud-runs-timeout"])
def test_a_cold_start_or_the_code_before_get_name_is_asked_again_and_the_deploy_ends_green(shipping, tmp_path,
                                                                                          answers):
    """On a cold start Cloud Run holds the request until an instance listens, which may take it 4 minutes; the
    gateway's code from before GET /name answers 404 until its deploy lands. Each ask carries the server's token."""
    name, asked, slept = named(tmp_path, answers)
    assert (name, asked, slept) == ("ai-gateway-dev", ["Bearer server-token"] * len(answers),
                                    EVERY * (len(answers) - 1))
    repo, env = shipping
    done, _ = ship(repo, env | {"MACHINE": f"{COUNTS}\n0 {name}"})
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == GREEN.format(git(repo, "rev-parse", "HEAD"))


@pytest.mark.parametrize(("answers", "said"), [
    ([(0, 200, "ai-gateway")], "ai-gateway"),
    ([(0, 401, "The AI gateway needs the caller's token")], ""),
    ([(0, 500, "")], ""),
], ids=["a-wrong-name", "the-token-refused", "another-failure"])
def test_a_name_or_a_refusal_is_final_at_the_first_ask(tmp_path, answers, said):
    name, asked, slept = named(tmp_path, answers)
    assert (name, len(asked), slept) == (said, 1, 0)


def test_no_answer_is_asked_again_every_step_until_the_wait_is_over_and_no_ai_gateway_at_the_address_not_at_all(
        tmp_path):
    """The server asks at once and every NAME_EVERY s after, the last when NAME_WAIT s have passed, and then gives no
    name. Where nothing listens, the first ask ends it: the rehearsal's machine has no AI gateway until it starts the
    stand-in."""
    name, asked, slept = named(tmp_path, [(0, 404, "Not here.")])
    assert name == "" and WAIT <= slept < WAIT + EVERY and len(asked) == slept // EVERY + 1
    assert named(tmp_path, []) == ("", [], 0)


@pytest.mark.parametrize(("machine", "refuse", "said"), [
    ("75", None, "a reading runs on the development server, so this deploy changed nothing and it runs as it did."),
    ("1", None, "deploy/machine.sh failed on the development server (exit 1)"),
    ("sudo: a password is required", None, "deploy/machine.sh failed on the development server (exit unknown)"),
    ("-", None, "the deploy account lost its connection to the development server, or never had it"),
    ("0", "compute scp", "the deploy account did not reach the development server through IAP"),
    ("0", "auth login", "gcloud did not take the deploy account's credentials"),
], ids=["a-reading-runs", "machine-sh-failed", "no-exit", "no-connection", "no-copy", "no-account"])
def test_a_deploy_that_fails_is_red_and_says_why_in_one_line_of_its_own(shipping, machine, refuse, said):
    """Nothing is recorded on GitHub."""
    repo, env = shipping
    done, _ = ship(repo, env | {"MACHINE": machine, "REFUSE": refuse or ""})
    assert done.returncode == 1
    assert done.stdout == ""
    assert done.stderr.startswith(f"ship.sh: {said}") and done.stderr.count("\n") == 1
    assert recorded(env) == ""


@pytest.mark.parametrize("machine", ["0", "75", "1", "-"])
def test_nothing_gcloud_or_the_machine_says_and_no_token_reaches_the_public_log(shipping, machine):
    repo, env = shipping
    merged, _ = ship(repo, env | {"MACHINE": machine})
    head = git(repo, "rev-parse", "HEAD")
    released, _ = release(repo, env | {"MACHINE": machine, "STATUSES": json.dumps([RAN])}, head)
    assert [s for s in [*SAID, env["GH_TOKEN"]] if s in merged.stdout + merged.stderr + released.stdout +
            released.stderr] == []


def test_a_run_for_a_commit_main_has_moved_past_changes_nothing_and_records_nothing(shipping):
    """A run started again for an older commit, after a newer one was merged: the newer one's run deploys, and
    records on GitHub that its commit ran on the development server."""
    repo, env = shipping
    head = git(repo, "rev-parse", "HEAD")
    newer = subprocess.run(["git", "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "newer"], cwd=repo, env=env | {
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"},
        capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "push", "-q", "origin", f"{newer}:refs/heads/main"], cwd=repo, env=env, check=True)
    done, calls = ship(repo, env)
    assert done.returncode == 0, done.stderr
    assert done.stdout == (f"ship.sh: main is at {newer} now, after {head}; its own run puts it on the development "
                           "server, so this one changes nothing.\n")
    assert calls == [] and recorded(env) == ""


# release.yml's step, which runs deploy/ship.sh in a checkout of main for the commit it was started with, in $COMMIT
RELEASE_FLOW = ROOT / ".github" / "workflows" / "release.yml"
[RELEASE] = re.findall(r"^      - run: (deploy/ship\.sh .*)$", RELEASE_FLOW.read_text(), re.M)
# The status development deploy.yml's step sets once the commit ran on the development server, as GitHub gives it back
# among the commit's statuses: GitHub names the run's own token github-actions[bot].
RAN = {"url": "https://api.github.com/repos/example/estim-os/statuses/0", "state": "success",
       "description": "Ran on the development server", "context": "development",
       "target_url": "https://github.com/example/estim-os/actions/runs/9",
       "creator": {"login": "github-actions[bot]", "id": 41898282, "type": "Bot"}}


def release(repo: Path, env: dict[str, str], commit: str) -> tuple[subprocess.CompletedProcess, list[list[str]]]:
    """release.yml's step for the commit, as GitHub runs it, and the calls of gh and gcloud it made."""
    done = subprocess.run([*SHELL, RELEASE], cwd=repo, capture_output=True, text=True, env=env | {"COMMIT": commit},
                          stdin=subprocess.DEVNULL)
    noted = Path(env["STANDIN"]) / "calls.jsonl"
    return done, [json.loads(line) for line in noted.read_text().splitlines()] if noted.exists() else []


def moved_on(repo: Path, env: dict[str, str]) -> tuple[str, str]:
    """main moves past HEAD to a commit whose deploy/machine.sh differs, and the checkout with it; gives both."""
    older = git(repo, "rev-parse", "HEAD")
    with (repo / "deploy" / "machine.sh").open("a") as machine:
        machine.write("# a later commit's\n")
    for words in (["-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qam", "newer"],
                  ["push", "-q", "origin", "HEAD:refs/heads/main"]):
        subprocess.run(["git", *words], cwd=repo, env=env, check=True)
    return older, git(repo, "rev-parse", "HEAD")


def asked_for(commit: str) -> list[str]:
    return ["gh", "api", f"repos/example/estim-os/commits/{commit}/statuses?per_page=100"]


def test_a_release_puts_a_commit_that_ran_on_the_development_server_on_the_live_machine_alone(shipping):
    """For a commit main has moved past, which is as good a release: GitHub is asked first for its statuses, and the
    record among them lets the commit, with its own deploy/machine.sh, the one that ran on the development server, go
    on the live server, the machine estim, and on no other. Its last line names the commit, the live server and the
    production AI gateway."""
    repo, env = shipping
    older, _ = moved_on(repo, env)
    other = RAN | {"context": "check", "creator": {"login": "someone", "id": 7, "type": "User"}}
    done, calls = release(repo, env | {"STATUSES": json.dumps([other, RAN]), "MACHINE": f"{COUNTS}\n0 ai-gateway"},
                          older)
    assert done.returncode == 0, done.stderr
    assert done.stdout == (f"ship.sh: {older} runs on the live server.\nship.sh: stored results: {COUNTS}\nship.sh: "
                           f"the app of {older} on the live server reaches the AI gateway ai-gateway, the production "
                           "one.\n")
    assert done.stderr == ""
    assert calls == [
        asked_for(older),
        ["auth", "login", f"--cred-file={env['CREDENTIALS']}", "--quiet"],
        ["compute", "scp", calls[2][2], "estim:estim-machine.sh", *SHIP_FLAGS],
        ["compute", "ssh", "estim", *SHIP_FLAGS, "--command=sudo systemd-cat -t estim-deploy bash estim-machine.sh "
         f"{older}; code=$?; sudo cat /run/estim-rebuilt 2>/dev/null; echo $code $(sudo cat /run/estim-gateway "
         "2>/dev/null)"],
    ]
    assert copied(env) == git(repo, "show", f"{older}:deploy/machine.sh") + "\n"
    assert "# a later commit's" not in copied(env)


@pytest.mark.parametrize(("statuses", "said"), [
    ([], "{} has not run on the development server: GitHub holds no status development that deploy.yml set on it, so "
     "this release changed nothing. A merge to main puts its commit there."),
    ([RAN | {"creator": {"login": "someone", "id": 7, "type": "User"}}], "{} has not run on the development server"),
    ([RAN | {"creator": {"login": "estim-os-agent[bot]", "id": 8, "type": "Bot"}}],
     "{} has not run on the development server"),
    ([RAN | {"state": "pending"}], "{} has not run on the development server"),
    ([RAN | {"context": "development server"}], "{} has not run on the development server"),
    ("-", "GitHub did not give the statuses of {}, so this release changed nothing."),
], ids=["no-status", "another-writer", "another-bot", "not-success", "another-name", "github-does-not-answer"])
def test_a_release_of_a_commit_without_deploy_ymls_record_is_red_and_asks_google_nothing(shipping, statuses, said):
    """Anyone who may write to the repository can set a status named development, but GitHub names its writer: only
    the one deploy.yml's own token sets is the record that the commit ran on the development server."""
    repo, env = shipping
    head = git(repo, "rev-parse", "HEAD")
    done, calls = release(repo, env | {"STATUSES": statuses if statuses == "-" else json.dumps(statuses)}, head)
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr.startswith(f"ship.sh: {said.format(head)}") and done.stderr.count("\n") == 1
    assert calls == [asked_for(head)] and recorded(env) == ""


@pytest.mark.parametrize(("named", "said"), [
    ("ai-gateway-dev", "the app on the live server reaches the AI gateway ai-gateway-dev, not its own, ai-gateway: "
     "deploy/golive.sh sets the address and the token"),
    ("", "the AI gateway at the address of the live server gives its token no name of an AI gateway of this project"),
], ids=["development", "no-name"])
def test_a_release_whose_live_server_reaches_not_the_production_ai_gateway_is_red_and_says_so_last(shipping, named,
                                                                                                   said):
    repo, env = shipping
    head = git(repo, "rev-parse", "HEAD")
    done, _ = release(repo, env | {"STATUSES": json.dumps([RAN]), "MACHINE": f"{COUNTS}\n0 {named}"}, head)
    assert done.returncode == 1
    assert done.stdout == f"ship.sh: {head} runs on the live server.\nship.sh: stored results: {COUNTS}\n"
    assert done.stderr.startswith(f"ship.sh: {said}") and done.stderr.count("\n") == 1


def test_a_release_while_a_reading_runs_changes_nothing_and_says_to_start_it_again_for_that_commit(shipping):
    repo, env = shipping
    older, _ = moved_on(repo, env)
    done, _ = release(repo, env | {"STATUSES": json.dumps([RAN]), "MACHINE": "75"}, older)
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr == (f"ship.sh: a reading runs on the live server, so this deploy changed nothing and it runs as "
                           f"it did. Run this workflow again for {older} once the reading has ended: Actions, release, "
                           "Run workflow.\n")


# deploy/rollback.sh, which .github/workflows/rollback.yml runs, against the same gcloud: MACHINE is what the machine
# says last, estim-rollback's exit and the folders current and previous name after it.
NEWER, OLDER = "4f0c2e1" + "0" * 33, "9b1d3a7" + "0" * 33
RELEASES = "/opt/estim/releases/"


def test_rollback_runs_estim_rollback_on_the_machine_as_the_deploy_reaches_it_and_says_which_commit_runs(shipping):
    """It passes on the counts of the results the version that now runs built again."""
    repo, env = shipping
    done, calls = ship(repo, env | {"MACHINE": f"{COUNTS}\n0 {RELEASES}{OLDER} {RELEASES}{NEWER}"}, "rollback.sh")
    assert done.returncode == 0, done.stderr
    assert done.stdout == (f"rollback.sh: {OLDER} runs on the server, and {NEWER} is the version before.\nrollback.sh: "
                           f"stored results: {COUNTS}\n")
    assert done.stderr == ""
    assert calls == [
        ["auth", "login", f"--cred-file={env['CREDENTIALS']}", "--quiet"],
        ["compute", "ssh", "estim", *SHIP_FLAGS, "--command=sudo systemd-cat -t estim-deploy estim-rollback; code=$?; "
         "sudo cat /run/estim-rebuilt 2>/dev/null; echo $code $(readlink /opt/estim/current) "
         "$(readlink /opt/estim/previous)"],
    ]


@pytest.mark.parametrize(("machine", "refuse", "said"), [
    (f"3 {RELEASES}{NEWER}", None, f"the server has no version before {NEWER}, so this rollback changed nothing."),
    (f"4 {RELEASES}{OLDER} {RELEASES}{NEWER}", None, f"{OLDER} does not answer on the server 30 s after its start. Run "
     f"this workflow again to go forward to {NEWER}: Actions, rollback, Run workflow."),
    (f"1 {RELEASES}{NEWER} {RELEASES}{OLDER}", None, "estim-rollback failed on the machine (exit 1)"),
    ("sudo: a password is required", None, "estim-rollback failed on the machine (exit unknown)"),
    ("-", None, "the deploy account lost its connection to the machine, or never had it"),
    ("0", "auth login", "gcloud did not take the deploy account's credentials"),
], ids=["no-version-before", "no-answer", "estim-rollback-failed", "no-exit", "no-connection", "no-account"])
def test_a_rollback_that_fails_is_red_and_says_why_in_one_line_of_its_own(shipping, machine, refuse, said):
    repo, env = shipping
    done, _ = ship(repo, env | {"MACHINE": machine, "REFUSE": refuse or ""}, "rollback.sh")
    assert done.returncode == 1
    assert done.stdout == ""
    assert done.stderr.startswith(f"rollback.sh: {said}") and done.stderr.count("\n") == 1


@pytest.mark.parametrize("machine", [f"0 {RELEASES}sa_104857600012 {RELEASES}{NEWER}", "3 /srv/estim.example.se",
                                     f"4 {RELEASES}{OLDER} europe-north1-b", "1", "-"])
def test_a_rollback_shows_nothing_gcloud_or_the_machine_says_but_the_commits_and_no_token(shipping, machine):
    repo, env = shipping
    done, _ = ship(repo, env | {"MACHINE": machine}, "rollback.sh")
    assert [s for s in SAID if s in done.stdout + done.stderr] == []


# golive.yml's step, as GitHub runs it, with these as its secrets. Its log is public: none of them, nor the project's
# number, the zones, the address, the account it runs as, or a token or key of Google's, may show in it.
MARK = "secret-project-4471"
HOST_MARK = "estim-4471.example.se"
EMAIL_MARK = "alerts-4471@example.com"
RUN_TOKEN = "the-runs-token"    # GitHub's token of the run, which its API asks of a runner's address
PRIVATE = [MARK, "880011223344", *ZONES, "203.0.113.5", "203.0.113.6", HOST_MARK, EMAIL_MARK, TOKEN, DEV_TOKEN, KEY,
           ACCESS, BROWSER, RUN_TOKEN]
SECRETS = NEW | {"number": "880011223344", "account": f"estim-golive@{MARK}.iam.gserviceaccount.com",
                 "limited": RUN_TOKEN}
# The credentials file google-github-actions/auth writes, in its shape.
CREDENTIALS = json.dumps({
    "type": "external_account", "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
    "audience": "//iam.googleapis.com/projects/880011223344/locations/global/workloadIdentityPools/golive/providers/"
                "golive",
    "token_url": "https://sts.googleapis.com/v1/token",
    "service_account_impersonation_url": "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/"
                                         f"estim-golive@{MARK}.iam.gserviceaccount.com:generateAccessToken",
    "credential_source": {"url": "http://127.0.0.1:9/token", "headers": {"Authorization": "Bearer not-a-token"},
                          "format": {"type": "json", "subject_token_field_name": "value"}}})
SHELL = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c"]    # as a run step's shell on GitHub


def from_github(clone: tuple[Path, Path], here: Path, project: dict,
                **settings: str) -> tuple[subprocess.CompletedProcess, list, dict]:
    """golive.yml's step that runs golive.sh, in the clone as in GitHub's checkout, with the secrets above and the
    settings; gives the run, each call's words, the project."""
    repo, bin_ = clone
    [step] = re.findall(r"^\s+- run: (deploy/\S+)$", GOLIVE_FLOW.read_text(), re.M)
    here.mkdir()
    (here / "project.json").write_text(json.dumps(project))
    (here / "gha-creds-1.json").write_text(CREDENTIALS)
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(here), "STANDIN": str(here), "STANDIN_PROJECT": MARK,
           "CREDENTIALS": str(here / "gha-creds-1.json"), "DEPLOY_PROJECT": MARK, "PROBE_HOST": HOST_MARK,
           "ALERT_EMAIL": EMAIL_MARK, "GITHUB_RUN_ID": "4242", "GITHUB_ACTIONS": "true", "GH_TOKEN": RUN_TOKEN,
           **settings}
    run = subprocess.run([*SHELL, step], cwd=repo, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
    noted = here / "calls.jsonl"
    calls = [json.loads(line) for line in noted.read_text().splitlines()] if noted.exists() else []
    return run, calls, json.loads((here / "project.json").read_text())


def head(clone: tuple[Path, Path]) -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=clone[0], capture_output=True, text=True).stdout.strip()


def test_golive_yml_runs_golive_sh_whose_words_go_to_cloud_logging_and_says_one_line_with_nothing_private(clone,
                                                                                                          tmp_path):
    run, calls, project = from_github(clone, tmp_path / "run", SECRETS)
    assert run.returncode == 0, run.stderr
    assert run.stdout == (f"golive-run.sh: golive.sh ran to its end: Google holds what it makes, and {head(clone)} "
                          "runs on the development server, and on the live server if it ran no version before. What it "
                          "said is in Cloud Logging of the project, the log golive.\n")
    assert run.stderr == ""
    assert [s for s in PRIVATE if s in run.stdout + run.stderr] == []
    assert calls[:2] == [["auth", "login", f"--cred-file={tmp_path}/run/gha-creds-1.json", "--quiet"],
                         ["auth", "print-access-token"]]
    # The runner's key pair is new each run: what it leaves on estim-golive ends, as the deploy's does.
    reached = [c for c in calls if c[:2] in (["compute", "ssh"], ["compute", "scp"])]
    assert reached and all("--ssh-key-expire-after=1h" in c for c in reached)
    [kept] = [c for c in calls if c[:2] == ["logging", "write"]]
    assert kept[2] == "golive" and kept[4:] == ["--severity=NOTICE", f"--project={MARK}", "--quiet"]
    assert kept[3].startswith(f"Run 4242 of {head(clone)}, exit 0:\n1/8 ")
    assert [s for s in (MARK, ZONES[0], "203.0.113.5", "203.0.113.6", HOST_MARK, EMAIL_MARK) if s not in kept[3]] == []
    assert watching(project)[1] == [("email", EMAIL_MARK)]    # whom ALERT_EMAIL names, not the account it runs as


STOPPED = ("golive.sh stopped in step 7 of 8 (exit 1). The steps before it are done and stay, and a run again "
           "changes nothing that is right. What it said is in Cloud Logging of the project, the log golive.")
READING = ("a reading runs on the development server, so golive.sh's last step changed nothing there and it runs as it "
           "did; its steps in Google are done. Run this workflow again once the reading has ended. What it said is in "
           "Cloud Logging of the project, the log golive.")
NO_ANSWER = ("golive.sh stopped before its first step (exit 1). The steps before it are done and stay, and a run again "
             "changes nothing that is right. What it said is in Cloud Logging of the project, the log golive.")
NO_TOKEN = ("Google gave this run no token for estim-golive, so nothing ran. Look at the condition of the provider "
            "golive and its grant to the job's subject (README, Deploy), and at the environment's secrets "
            "GOLIVE_PROVIDER and GOLIVE_ACCOUNT.")
UNKEPT = ("golive.sh ran to its end: Google holds what it makes, and {head} runs on the development server, and on the "
          "live server if it ran no version before. Cloud Logging did not take what it said, so that is lost; run it "
          "again to see it.")


REFUSED = (f"ERROR: (gcloud.auth.print-access-token) ('Unable to acquire impersonated credentials', 'Permission "
           f"iam.serviceAccounts.getAccessToken denied on estim-golive@{MARK}.iam.gserviceaccount.com')")


@pytest.mark.parametrize(("start", "settings", "said", "kept"), [
    (SECRETS | {"refuse": f"ERROR: (gcloud.compute.instances.create) Quota 'CPUS' exceeded in projects/{MARK}"}, {},
     STOPPED, "ERROR"),
    (SECRETS | {"reading": "estim-dev"}, {}, READING, "ERROR"),
    (SECRETS, {"GH_TOKEN": ""}, NO_ANSWER, "ERROR"),
    (SECRETS | {"logging": f"ERROR: (gcloud.logging.write) PERMISSION_DENIED on projects/{MARK}"}, {}, UNKEPT,
     "NOTICE"),
    (SECRETS, {"ALERT_EMAIL": ""}, "the Actions secret ALERT_EMAIL is empty or not set, so nothing ran", None),
    (SECRETS, {"PROBE_HOST": ""}, "the Actions secret PROBE_HOST is empty or not set, so nothing ran", None),
    (SECRETS, {"DEPLOY_PROJECT": ""}, "the Actions secret DEPLOY_PROJECT is empty or not set, so nothing ran", None),
    (SECRETS, {"MAIN_AT": "f" * 40}, f"main is at {'f' * 40} now, after {{head}}, so nothing ran. Start this workflow "
     "again: Actions, golive, Run workflow.", None),
    (SECRETS, {"MAIN_AT": "unreachable"}, "GitHub did not say which commit main is at, so nothing ran", None),
    (SECRETS, {"CREDENTIALS": "/nonexistent/gha-creds-1.json"},
     "gcloud did not take the account's credentials, so nothing ran", None),
    (SECRETS | {"unbound": REFUSED}, {}, NO_TOKEN, None),
], ids=["a-step-fails", "a-reading-runs", "no-token-for-githubs-api", "no-log", "no-alert-email", "no-host",
        "no-project", "main-moved-on", "github-says-nothing-of-main", "no-credentials", "google-gives-no-token"])
def test_a_run_from_github_that_does_not_end_is_red_and_says_why_in_one_line_with_nothing_private(
        clone, tmp_path, start, settings, said, kept):
    """kept: the severity golive.sh's words went to Cloud Logging at, or None when golive.sh did not run."""
    run, calls, project = from_github(clone, tmp_path / "run", start, **settings)
    assert run.returncode == 1
    assert run.stdout == ""
    assert run.stderr == f"golive-run.sh: {said.format(head=head(clone))}\n"
    assert [s for s in PRIVATE if s in run.stdout + run.stderr] == []
    assert [c[4] for c in calls if c[:2] == ["logging", "write"]] == ([f"--severity={kept}"] if kept else [])
    assert kept or ({c[1] for c in calls} <= {"login", "print-access-token"} and project == start)


REAL_GCLOUD = shutil.which("gcloud")


def checked(words: list[str], config: Path) -> tuple[list[str], int, str]:
    """What gcloud, with no account and its config in a folder of its own, does with the words."""
    assert REAL_GCLOUD
    run = subprocess.run([REAL_GCLOUD, *words], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120,
                         env={"PATH": f"{Path(REAL_GCLOUD).parent}:/usr/bin:/bin", "HOME": str(config),
                              "CLOUDSDK_CONFIG": str(config / "gcloud")})
    return words, run.returncode, run.stderr


@pytest.mark.skipif(REAL_GCLOUD is None, reason="no gcloud on this machine")
def test_gcloud_takes_the_words_of_every_call_a_run_from_github_makes_on_a_new_project_and_on_one_it_made(clone,
                                                                                                        tmp_path):
    """gcloud checks a call's words before it asks for an account, so each call that gets as far as the missing account
    is one gcloud takes; the log-in, which needs none, it takes whole."""
    words, project = [], SECRETS
    for run in ("new", "again"):
        ran, calls, project = from_github(clone, tmp_path / run, project)
        assert ran.returncode == 0, ran.stderr
        words += [c for c in calls if c[0] != "curl" and c not in words]
    assert {tuple(c[:3]) for c in words} >= {("iam", "workload-identity-pools", "providers"),
                                             ("logging", "write", "golive"),
                                             ("auth", "login", f"--cred-file={tmp_path}/new/gha-creds-1.json")}
    assert any(c[3:4] == ["update-oidc"] for c in words)    # the second run sets the provider golive back
    configs = [tmp_path / f"config-{i}" for i in range(len(words))]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(checked, words, configs))
    refused = [(" ".join(w), code, said.strip()[-300:]) for w, code, said in results
               if (code, w[:2]) != (0, ["auth", "login"])
               and "You do not currently have an active account selected" not in said]
    assert refused == []
