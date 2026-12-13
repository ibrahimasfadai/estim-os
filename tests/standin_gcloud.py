"""A stand-in for gcloud, which tests/test_deploy.py puts first on the PATH of a real run of deploy/golive.sh. It keeps
a project in $STANDIN/project.json, notes the words of each call in $STANDIN/calls.jsonl and the input of the secret it
makes in $STANDIN/secret; only a call that changes the project writes it, as two calls of a pipeline run at once.
Like Google, it refuses a machine in a zone without its disk, a second disk or machine of
the same name in a zone, and SSH to a zone the machine is not in. Its list of disks also holds estim-data-old in
zone a, which was attached once. The project:

made      the identity, bucket, secret, network, rules, address and snapshot schedule are there
disks     {zone: the resource policies of the disk estim-data in that zone}
used      the zones whose disk estim-data was attached to a machine once
machines  {zone: the disk attached to the machine estim in that zone}
full      the zones that have no machine to give
refuse    an error every machine create fails with, or null
outage    an error every list of disks fails with, or null
token     the AI gateway's token"""
import json
import os
import sys
from pathlib import Path

HERE = Path(os.environ["STANDIN"])
OLD_ZONE = "europe-north1-a"    # where estim-data-old is
# As gcloud printed it in the ten tries of 13 Dec 2026; only the code is known to be in it.
FULL = """ERROR: (gcloud.compute.instances.create) Could not fetch resource:
 - code: ZONE_RESOURCE_POOL_EXHAUSTED
   message: A e2-standard-2 VM instance is currently unavailable in the {zone} zone."""


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def missing(what: str) -> int:
    return fail(f"ERROR: Could not fetch resource:\n - The resource 'projects/PROJECT/{what}' was not found")


def pairs(items: list[str]) -> dict[str, str]:
    """name=value items as {name: value}, a name alone as {name: ''}."""
    return {name: value for name, _, value in (i.partition("=") for i in items)}


def main(args: list[str]) -> int:
    with (HERE / "calls.jsonl").open("a") as calls:
        calls.write(json.dumps(args) + "\n")
    project = json.loads((HERE / "project.json").read_text())
    words = [a for a in args if not a.startswith("--")]
    opts = pairs([a.removeprefix("--") for a in args if a.startswith("--")])
    zone = opts.get("zone", "")
    disks, machines = project["disks"], project["machines"]
    match words:
        case ["run", "services", "describe", "ai-gateway"] if opts["format"] == "json":
            env = [{"name": "OTHER", "value": "x"}, {"name": "AI_GATEWAY_TOKEN", "value": project["token"]}]
            print(json.dumps({"spec": {"template": {"spec": {"containers": [{"env": env}]}}}}))
        case ["run", "services", "describe", "ai-gateway"]:
            print("https://gateway.invalid")
        case ["secrets", "create", _]:
            (HERE / "secret").write_text(sys.stdin.read())
        case ["compute", "addresses", "describe", "estim"] if "format" in opts:
            print("203.0.113.5")
        case ["compute", "disks", "describe", "estim-data"]:
            return 0 if zone in disks else missing(f"zones/{zone}/disks/estim-data")
        case ["compute", "disks", "list"]:
            if project["outage"]:
                return fail(project["outage"])
            if opts["format"] != "value(name,zone.basename(),lastAttachTimestamp)":
                return fail(f"the stand-in prints no list as {opts['format']}")
            stamp = "2026-12-13T14:00:00.000-08:00"
            print(f"estim-data-old\t{OLD_ZONE}\t{stamp}")
            for z in disks:
                print(f"estim-data\t{z}\t{stamp if z in project['used'] else ''}")
        case ["compute", "instances", "describe", "estim"]:
            return 0 if zone in machines else missing(f"zones/{zone}/instances/estim")
        case ["compute", "disks", "create", "estim-data"]:
            if zone in disks:
                return fail(f"ERROR: The resource 'projects/PROJECT/zones/{zone}/disks/estim-data' already exists")
            disks[zone] = [p for p in opts.get("resource-policies", "").split(",") if p]
            (HERE / "project.json").write_text(json.dumps(project))
        case ["compute", "instances", "create", "estim"]:
            disk = pairs(opts["disk"].split(","))["name"]
            if project["refuse"]:
                return fail(project["refuse"])
            if zone in project["full"]:
                return fail(FULL.format(zone=zone))
            if zone in machines:
                return fail(f"ERROR: The resource 'projects/PROJECT/zones/{zone}/instances/estim' already exists")
            if disk != "estim-data" or zone not in disks:
                return missing(f"zones/{zone}/disks/{disk}")
            machines[zone] = disk
            project["used"] = sorted({*project["used"], zone})
            (HERE / "project.json").write_text(json.dumps(project))
        case ["compute", "ssh" | "scp", *_]:
            return 0 if zone in machines else missing(f"zones/{zone}/instances/estim")
        case [*_, "describe", _]:
            return 0 if project["made"] else missing(words[-1])
        case _:
            print(f"Updated [{' '.join(words)}].", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
