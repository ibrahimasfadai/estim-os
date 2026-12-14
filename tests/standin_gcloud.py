"""A stand-in for gcloud, which tests/test_deploy.py puts first on the PATH of a real run of deploy/golive.sh. It keeps
a project in $STANDIN/project.json, notes the words of each call in $STANDIN/calls.jsonl and the input of each secret it
makes in $STANDIN/secret-<name>; only a call that changes the project writes it, as two calls of a pipeline run at once.
Like Google, it refuses a machine in a zone without its disk, a second disk or machine of the same name in a zone, and
SSH to a zone the machine is not in, and a machine create stamps lastAttachTimestamp on the disk it names even when it
is refused, as one refused for a full zone did on 13 Dec 2026. Its list of disks also holds estim-data-old in zone a,
stamped and labelled. The project:

made      the identity, bucket, secret, network, rules, address and snapshot schedule are there
disks     {zone: the disk estim-data in that zone, as {"policies": [...], "stamped": bool, "labels": {...}}}
machines  {zone: the disk attached to the machine estim in that zone}
full      the zones that have no machine to give
refuse    an error every machine create fails with, or null
outage    an error every list of disks fails with, or null
token     the AI gateway's token
key       the string of the API key estim-login"""
import json
import os
import sys
from pathlib import Path

HERE = Path(os.environ["STANDIN"])
STAMP = "2026-12-13T13:39:14.355-08:00"
OLD = {"name": "estim-data-old", "zone": "europe-north1-a", "stamped": True, "labels": {"estim": "data"}}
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


def value(fmt: str, disk: dict) -> str:
    """The disk as gcloud's --format=value(...) of the fields name, zone.basename(), lastAttachTimestamp and
    labels.<key> prints it: tab between fields, an empty one for a field the disk lacks."""
    fields = {"name": disk["name"], "zone.basename()": disk["zone"],
              "lastAttachTimestamp": STAMP if disk["stamped"] else ""}
    fields |= {f"labels.{key}": label for key, label in disk["labels"].items()}
    return "\t".join(fields.get(f, "") for f in fmt.removeprefix("value(").removesuffix(")").split(","))


def main(args: list[str]) -> int:
    with (HERE / "calls.jsonl").open("a") as calls:
        calls.write(json.dumps(args) + "\n")
    path = HERE / "project.json"
    project = json.loads(path.read_text())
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
        case ["secrets", "create", name]:
            (HERE / f"secret-{name}").write_text(sys.stdin.read())
        case ["services", "api-keys", "get-key-string", "estim-login"] if opts["format"] == "value(keyString)":
            print(project["key"])
        case ["compute", "addresses", "describe", "estim"] if "format" in opts:
            print("203.0.113.5")
        case ["compute", "disks", "describe", "estim-data"]:
            return 0 if zone in disks else missing(f"zones/{zone}/disks/estim-data")
        case ["compute", "disks", "list"]:
            if project["outage"]:
                return fail(project["outage"])
            for disk in [OLD] + [{"name": "estim-data", "zone": z} | d for z, d in disks.items()]:
                print(value(opts["format"], disk))
        case ["compute", "disks", "add-labels", "estim-data"]:
            if zone not in disks:
                return missing(f"zones/{zone}/disks/estim-data")
            disks[zone]["labels"] |= pairs(opts["labels"].split(","))
            path.write_text(json.dumps(project))
        case ["compute", "instances", "describe", "estim"]:
            return 0 if zone in machines else missing(f"zones/{zone}/instances/estim")
        case ["compute", "disks", "create", "estim-data"]:
            if zone in disks:
                return fail(f"ERROR: The resource 'projects/PROJECT/zones/{zone}/disks/estim-data' already exists")
            disks[zone] = {"policies": [p for p in opts.get("resource-policies", "").split(",") if p],
                           "stamped": False, "labels": {}}
            path.write_text(json.dumps(project))
        case ["compute", "instances", "create", "estim"]:
            disk = pairs(opts["disk"].split(","))["name"]
            if disk != "estim-data" or zone not in disks:
                return missing(f"zones/{zone}/disks/{disk}")
            disks[zone]["stamped"] = True
            path.write_text(json.dumps(project))
            if project["refuse"]:
                return fail(project["refuse"])
            if zone in project["full"]:
                return fail(FULL.format(zone=zone))
            if zone in machines:
                return fail(f"ERROR: The resource 'projects/PROJECT/zones/{zone}/instances/estim' already exists")
            machines[zone] = disk
            path.write_text(json.dumps(project))
        case ["compute", "ssh" | "scp", *_]:
            return 0 if zone in machines else missing(f"zones/{zone}/instances/estim")
        case [*_, "describe", _]:
            return 0 if project["made"] else missing(words[-1])
        case _:
            print(f"Updated [{' '.join(words)}].", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
