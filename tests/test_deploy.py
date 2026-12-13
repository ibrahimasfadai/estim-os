"""deploy/golive.sh --print lists the commands it runs on a project that has none of it, and runs none: here no gcloud
can be run. LIST below is that list, command for command, as the shell reads it, so a change to what the deploy makes in
Google Cloud is made here too, on purpose. Where the list alone does not say why, a test says it: the ports open to
everyone, SSH only through Google's IAP. deploy/machine.sh, which makes the server on the machine, is rehearsed in
.github/workflows/rehearse.yml; what no rehearsal can see is held in its text here."""
import ipaddress
import json
import re
import shlex
import subprocess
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
LIST = f"""
gcloud services enable compute.googleapis.com secretmanager.googleapis.com iap.googleapis.com storage.googleapis.com {P}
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
    return [shlex.split(line) for line in text.replace("\\\n", " ").splitlines() if line.startswith("gcloud ")]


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
