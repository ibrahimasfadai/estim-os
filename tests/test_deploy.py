"""deploy/golive.sh --print lists the commands it runs on a project that has none of it, and runs none: here no gcloud
can be run. The list is read as the shell reads it, and fails here when the deploy would open a port but 80 and 443 to
everyone, or SSH to more than Google's IAP; put the machine on a network whose rules it does not make; make the bucket
without uniform access; give the machine no data disk; or make a key file. The server it makes is rehearsed in
.github/workflows/rehearse.yml."""
import ipaddress
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVERYWHERE = "0.0.0.0/0"    # what gcloud takes when a rule names no source
IAP = ipaddress.ip_network("35.235.240.0/20")
WEB = {("tcp", 80), ("tcp", 443)}


def listed(path: str) -> str:
    return subprocess.run(["bash", str(ROOT / "deploy" / "golive.sh"), "--print", "estim.example.se"], check=True,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={"PATH": path, "HOME": "/nonexistent"}).stdout


def commands(text: str) -> list[list[str]]:
    """Each gcloud command of the list, a pipeline's commands each on their own."""
    out = []
    for line in text.splitlines():
        words = shlex.split(line) if line.startswith("gcloud ") else []
        while words[:1] == ["gcloud"] or (out and words[:1] == ["python3"]):
            cut = words.index("|") if "|" in words else len(words)
            out.append(words[:cut])
            words = words[cut + 1:]
    return [c for c in out if c[0] == "gcloud"]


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


def faults(cmds: list[list[str]]) -> list[str]:
    out = []
    networks, subnets, disks = set(), {}, set()
    for c in cmds:
        o = options(c)
        if c[1:4] == ["compute", "networks", "create"]:
            networks.add(c[4])
        elif c[1:5] == ["compute", "networks", "subnets", "create"]:
            subnets[c[5]] = o.get("--network")
        elif c[1:4] == ["compute", "disks", "create"]:
            disks.add(c[4])
        elif c[1:4] == ["compute", "firewall-rules", "create"]:
            if o.get("--direction", "INGRESS") != "INGRESS" or o.get("--action", "ALLOW") != "ALLOW":
                continue
            sources = [ipaddress.ip_network(s) for s in o.get("--source-ranges", EVERYWHERE).split(",")]
            for proto, port in ports(o.get("--rules") or o.get("--allow", "")):
                for s in sources:
                    if (proto, port) in WEB or ((proto, port) == ("tcp", 22) and s[0] in IAP and s[-1] in IAP):
                        continue
                    out.append(f"{c[4]} opens {proto}:{port or 'every port'} to {s}")
            if o.get("--network") not in networks:
                out.append(f"{c[4]} is a rule of the network {o.get('--network', 'default')}, which the deploy does "
                           "not make")
        elif c[1:4] == ["compute", "instances", "create"]:
            network = subnets.get(o["--subnet"]) if "--subnet" in o else o.get("--network", "default")
            if network not in networks:
                out.append(f"the machine is on the network {network}, whose rules the deploy does not make")
            attached = {kv.removeprefix("name=") for kv in o.get("--disk", "").split(",") if kv.startswith("name=")}
            if not attached & disks and "--create-disk" not in o:
                out.append("the machine gets no data disk")
        elif c[1:4] == ["storage", "buckets", "create"] and not {"--uniform-bucket-level-access",
                                                                  "--public-access-prevention"} <= o.keys():
            out.append(f"the bucket {c[4]} is made without uniform access or public access prevention")
        elif "keys" in c[1:5] and {"create", "upload"} & set(c[1:6]):
            out.append(f"a key is made: {' '.join(c[:6])}")
    return out


@pytest.fixture(scope="module")
def printed(tmp_path_factory) -> str:
    """The list, with a gcloud first on the PATH that only notes it was run."""
    bin_ = tmp_path_factory.mktemp("bin")
    (bin_ / "gcloud").write_text(f"#!/bin/sh\ntouch {bin_}/ran\nexit 1\n")
    (bin_ / "gcloud").chmod(0o755)
    text = listed(f"{bin_}:/usr/bin:/bin")
    assert not (bin_ / "ran").exists(), "golive.sh --print ran gcloud"
    return text


def test_the_list_makes_the_server_and_puts_the_commit_on_it(printed):
    cmds = commands(printed)
    made = {tuple(c[1:4]) for c in cmds}
    assert {("compute", "instances", "create"), ("storage", "buckets", "create"),
            ("secrets", "create", "ai-gateway-token"), ("compute", "addresses", "create")} <= made
    assert sum(c[1:4] == ["compute", "firewall-rules", "create"] for c in cmds) == 2
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    assert any(c[1:3] == ["compute", "ssh"] and f"sudo bash estim-machine.sh estim.example.se {head} " in
               options(c)["--command"] for c in cmds)


def test_the_list_opens_nothing_but_https_and_ssh_through_iap(printed):
    assert faults(commands(printed)) == []


def planted(cmds: list[list[str]], old: str, new: list[str]) -> list[list[str]]:
    """The commands with the first word old made the words new, or with the command new put before the one that
    starts with the words of old."""
    out, done = [], False
    for c in cmds:
        if not done and " ".join(c).startswith(old):
            out.append(new)
            done = True
        elif not done and old in c:
            i = c.index(old)
            c, done = c[:i] + new + c[i + 1:], True
        out.append(c)
    assert done
    return out


KEY = ["gcloud", "iam", "service-accounts", "keys", "create", "key.json", "--iam-account=x"]


@pytest.mark.parametrize(("old", "new", "fault"), [
    ("--rules=tcp:80,tcp:443", ["--rules=tcp:80,tcp:443,tcp:8787"], "estim-https opens tcp:8787 to 0.0.0.0/0"),
    ("--source-ranges=35.235.240.0/20", ["--source-ranges=0.0.0.0/0"], "estim-ssh-iap opens tcp:22 to 0.0.0.0/0"),
    ("--source-ranges=35.235.240.0/20", [], "estim-ssh-iap opens tcp:22 to 0.0.0.0/0"),
    ("--rules=tcp:22", ["--rules=tcp"], "estim-ssh-iap opens tcp:every port to 35.235.240.0/20"),
    ("--subnet=estim", ["--network=default"], "the machine is on the network default, whose rules the deploy does not "
                                              "make"),
    ("--disk=name=estim-data,device-name=estim-data,mode=rw,auto-delete=no", [], "the machine gets no data disk"),
    ("--uniform-bucket-level-access", [],
     "the bucket gs://PROJECT-estim-backups is made without uniform access or public access prevention"),
    ("gcloud compute addresses create", KEY, "a key is made: gcloud iam service-accounts keys create key.json"),
])
def test_a_planted_fault_in_the_list_is_found(printed, old, new, fault):
    assert faults(planted(commands(printed), old, new)) == [fault]
