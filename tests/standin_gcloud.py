"""A stand-in for gcloud, and for curl to Google's log-in service, which tests/test_deploy.py puts first on the PATH of
a real run of deploy/golive.sh. It keeps a project in $STANDIN/project.json, notes the words of each call in
$STANDIN/calls.jsonl, the input of each secret it makes in $STANDIN/secret-<name>, and each state of the log-in's config
in $STANDIN/auth.jsonl; only a call that changes the project writes it, as two calls of a pipeline run at once.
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
key       the string of the API key estim-login, which its create writes on stderr with the rest of the key, as gcloud
          does
keyerror  an error the create of the API key fails with, or null
access    the access token of the one who runs it
auth      the log-in's config as Admin v2 gives it, or null while Identity Platform is not on
browser   the API key Identity Platform makes for the web, in the config it gives"""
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


SERVICE = "https://identitytoolkit.googleapis.com"
# The config of the pilot firm's project on 14 Dec 2026 in its shape, the values invented: Identity Platform on, sign-up
# open, no way to sign in.
FRESH = {"subtype": "IDENTITY_PLATFORM", "client": {"permissions": {}},
         "signIn": {"hashConfig": {"algorithm": "SCRYPT", "rounds": 8, "memoryCost": 14}},
         "emailPrivacyConfig": {"enableImprovedEmailPrivacy": True}, "authorizedDomains": ["localhost"]}


def answer(code: int, body: dict) -> int:
    """Google's answer as curl -sS --fail-with-body gives it: the body, and 22 for a status of 400 or more."""
    print(json.dumps(body))
    return 22 if code >= 400 else 0


def refused(code: int, message: str) -> int:
    return answer(code, {"error": {"code": code, "message": message}})


def at(config: dict, path: str) -> tuple[dict, str]:
    """The object that holds the field of the dotted path in config, made where it is missing, and the field's name."""
    *parents, name = path.split(".")
    for p in parents:
        config = config.setdefault(p, {})
    return config, name


def curl(args: list[str], project: dict, path: Path) -> int:
    """curl -X <method> -H @- <url> [--data-binary <body>] to Admin v2 of Identity Platform, the headers on stdin."""
    method, url, body, headers = "GET", "", None, ""
    words = iter(args)
    for w in words:
        if w == "-X":
            method = next(words)
        elif w == "-H":
            headers = next(words)
        elif w == "--data-binary":
            body = next(words)
        elif not w.startswith("-"):
            url = w
    assert headers == "@-", "the headers come on stdin"
    sent = dict(line.split(": ", 1) for line in sys.stdin.read().splitlines() if line)
    if sent.get("Authorization") != f"Bearer {project['access']}":
        return refused(401, "Request is missing required authentication credential.")
    if sent.get("X-Goog-User-Project") != "PROJECT":
        return refused(403, "The identitytoolkit.googleapis.com API requires a quota project, which is not set.")
    auth = project["auth"]
    route, _, query = url.removeprefix(SERVICE).partition("?")
    if (method, route) == ("POST", "/v2/projects/PROJECT/identityPlatform:initializeAuth"):
        if body != "":
            return refused(400, "The request body must be empty.")
        if auth is not None:    # what Google does then is not written: here it refuses, so a run asks it only once
            return refused(409, "Identity Platform is on already.")
        project["auth"] = json.loads(json.dumps(FRESH))
        project["auth"]["client"]["apiKey"] = project["browser"]
    elif route != "/admin/v2/projects/PROJECT/config" or method not in ("GET", "PATCH"):
        return refused(404, f"No {method} {route}")
    elif auth is None:
        return refused(404, "CONFIGURATION_NOT_FOUND")
    elif method == "GET":
        return answer(200, {"name": "projects/PROJECT/config"} | auth)
    else:
        mask = [m for m in query.removeprefix("updateMask=").split(",") if m]
        if not query.startswith("updateMask=") or not mask:
            return refused(400, "An update mask is required.")
        change = json.loads(body or "{}")
        for field in mask:
            have, name = at(auth, field)
            want, _ = at(json.loads(json.dumps(change)), field)
            if name in want:
                have[name] = want[name]
            else:
                have.pop(name, None)
        if "passwordPolicyConfig" in auth:    # the fields only Google writes
            auth["passwordPolicyConfig"]["lastUpdateTime"] = "2026-12-14T09:00:00Z"
            for version in auth["passwordPolicyConfig"].get("passwordPolicyVersions", []):
                version["schemaVersion"] = 1
    path.write_text(json.dumps(project))
    with (HERE / "auth.jsonl").open("a") as states:
        states.write(json.dumps(project["auth"]) + "\n")
    return answer(200, {} if method == "POST" else {"name": "projects/PROJECT/config"} | project["auth"])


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
    if args[:1] == ["curl"]:
        return curl(args[1:], project, path)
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
        case ["auth", "print-access-token"]:
            print(project["access"])
        case ["services", "api-keys", "create"]:
            if project["keyerror"]:
                return fail(project["keyerror"])
            key = {"@type": "type.googleapis.com/google.api.apikeys.v2.Key", "createTime": STAMP,
                   "displayName": opts["display-name"], "etag": "standin", "keyString": project["key"],
                   "name": f"projects/PROJECT/locations/global/keys/{opts['key-id']}",
                   "restrictions": {"apiTargets": [{"service": opts["api-target"].removeprefix("service=")}]},
                   "uid": "standin-uid", "updateTime": STAMP}
            done = "Operation [operations/akmf.p7-standin] complete. Result: "
            print(done + json.dumps(key, indent=4, sort_keys=True), file=sys.stderr)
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
