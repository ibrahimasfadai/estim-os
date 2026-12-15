"""A stand-in for gcloud, and for curl to Google's log-in service, to IAP and to GitHub's API, which
tests/test_deploy.py puts first on the PATH of a real run of deploy/golive.sh. It keeps a project whose id is
$STANDIN_PROJECT, PROJECT when that is not set, in $STANDIN/project.json, notes the words of each call in
$STANDIN/calls.jsonl, the input of each secret it makes in $STANDIN/secret-<name>, and each state of the log-in's config
in $STANDIN/auth.jsonl; only a call that changes the project writes it, as two calls of a pipeline run at once. Like
Google, it refuses a machine in a zone without its
disk, a second disk or machine of the same name in a zone, SSH to a zone the machine is not in, a grant that names an
account, a role or a machine that is not there, a policy of IAP's that another change came before, and an alerting
policy that mails a channel that is not there; and a machine create stamps lastAttachTimestamp on the disk it names
even when it is refused, as one refused for a full zone did on 13 Dec 2026. Its list of disks also holds
estim-data-old in zone a, stamped and labelled. The project:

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
browser   the API key Identity Platform makes for the web, in the config it gives
number    the project's number
github    the id GitHub gives the repository example/estim-os, whose runs name themselves to Google by its id and
          its owner's in GitHub's default form
deploy    what the deploy from GitHub has: the pool github and the account estim-deploy (true or false), the custom
          role estimDeploy as its permissions or null, and the provider estim-os-main as its issuer, mapping and
          condition or null
iap       {zone: the IAM policy of IAP's tunnel to the machine estim in that zone}
account   the account gcloud is signed in as, or null for none; a log-in with a credentials file that is not there
          is refused
reading   true while a reading runs on the machine, so deploy/machine.sh there exits 75 (optional)
logging   an error every write to Cloud Logging fails with (optional)
limited   a token of GitHub's: its API then answers only a call with it, as it does an address over its limit for
          calls without one (optional)
subject   "custom" when the repository's runs name themselves to Google otherwise than by GitHub's default (optional)
unbound   an error every call but the log-in fails with, as when Google gives the account signed in no token
          (optional)
watch     Cloud Monitoring: {"checks": [uptime check], "channels": [notification channel], "policies": [alerting
          policy]}, each as gcloud's flags or the policy's JSON gave it, with the name Google gives it"""
import json
import os
import sys
from pathlib import Path

HERE = Path(os.environ["STANDIN"])
ID = os.environ.get("STANDIN_PROJECT", "PROJECT")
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


IAP = "https://iap.googleapis.com/v1/projects/{number}/iap_tunnel/zones/{zone}/instances/estim:"
OWNER = 581204    # the id GitHub gives the owner example


def github(url: str, project: dict, sent: dict[str, str]) -> int:
    """curl -fsSL to GitHub's API for the repository, the headers on stdin if any: its id and name, and the subject its
    runs' tokens carry, as GitHub gives them."""
    repository = "https://api.github.com/repos/example/estim-os"
    if project.get("limited") and sent.get("Authorization") != f"Bearer {project['limited']}":
        print("curl: (22) The requested URL returned error: 403", file=sys.stderr)
        return 22
    if url not in (repository, f"{repository}/actions/oidc/customization/sub") or project["github"] is None:
        print("curl: (22) The requested URL returned error: 404", file=sys.stderr)
        return 22
    if url == repository:
        print(json.dumps({"id": project["github"], "full_name": "example/estim-os", "private": False}))
    elif project.get("subject") == "custom":
        print(json.dumps({"use_default": False, "include_claim_keys": ["repo", "context", "job_workflow_ref"]}))
    else:
        print(json.dumps({"use_default": True, "use_immutable_subject": True,
                          "sub_claim_prefix": f"repo:example@{OWNER}/estim-os@{project['github']}"}))
    return 0


def tunnel(project: dict, zone: str, method: str, body: str) -> dict | None:
    """IAP's getIamPolicy and setIamPolicy of the tunnel to the machine; None when it refuses the policy given."""
    policy = project["iap"].get(zone, {"version": 1, "etag": "ACAB"})
    if method == "getIamPolicy":
        return policy
    given = json.loads(body)["policy"]
    if given.get("etag") != policy["etag"]:
        return None
    project["iap"][zone] = given | {"etag": f"BwY{len(json.dumps(given))}"}
    return project["iap"][zone]


def curl(args: list[str], project: dict, path: Path) -> int:
    """curl -X <method> -H @- <url> [--data-binary <body>] to Admin v2 of Identity Platform or to IAP, the headers on
    stdin; or curl -fsSL [-H @-] <url> to GitHub's API."""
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
    sent = dict(line.split(": ", 1) for line in sys.stdin.read().splitlines() if line) if headers == "@-" else {}
    if url.startswith("https://api.github.com/"):
        return github(url, project, sent)
    assert headers == "@-", "the headers come on stdin"
    if sent.get("Authorization") != f"Bearer {project['access']}":
        return refused(401, "Request is missing required authentication credential.")
    if sent.get("X-Goog-User-Project") != ID:
        return refused(403, "The identitytoolkit.googleapis.com API requires a quota project, which is not set.")
    auth = project["auth"]
    route, _, query = url.removeprefix(SERVICE).partition("?")
    zone = next((z for z in project["machines"] if url.startswith(IAP.format(number=project["number"], zone=z))), None)
    if method == "POST" and zone and url.endswith(("getIamPolicy", "setIamPolicy")):
        policy = tunnel(project, zone, url.rpartition(":")[2], body or "{}")
        if policy is None:
            return refused(409, "There were concurrent policy changes.")
        path.write_text(json.dumps(project))
        return answer(200, policy)
    if url.startswith("https://iap.googleapis.com/"):
        return refused(404, f"No {method} {url}")
    if (method, route) == ("POST", f"/v2/projects/{ID}/identityPlatform:initializeAuth"):
        if body != "":
            return refused(400, "The request body must be empty.")
        if auth is not None:    # what Google does then is not written: here it refuses, so a run asks it only once
            return refused(409, "Identity Platform is on already.")
        project["auth"] = json.loads(json.dumps(FRESH))
        project["auth"]["client"]["apiKey"] = project["browser"]
    elif route != f"/admin/v2/projects/{ID}/config" or method not in ("GET", "PATCH"):
        return refused(404, f"No {method} {route}")
    elif auth is None:
        return refused(404, "CONFIGURATION_NOT_FOUND")
    elif method == "GET":
        return answer(200, {"name": f"projects/{ID}/config"} | auth)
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
    return answer(200, {} if method == "POST" else {"name": f"projects/{ID}/config"} | project["auth"])


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def missing(what: str) -> int:
    return fail(f"ERROR: Could not fetch resource:\n - The resource 'projects/{ID}/{what}' was not found")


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


def named(name: str, opts: dict[str, str], project: dict) -> bool:
    """Whether what a grant to or on the deploy account names is there; Google refuses one that names what is not."""
    deploy = project["deploy"]
    if "estim-deploy@" not in name + opts["member"]:
        return True
    return (deploy["account"] and (name != "estim" or opts.get("zone") in project["machines"])
            and (deploy["role"] is not None or not opts["role"].startswith("projects/")))


def watch(words: list[str], opts: dict[str, str], project: dict) -> int | None:
    """gcloud monitoring and gcloud beta monitoring: the uptime checks, the email channels and the alerting policies;
    None for a command it does not know."""
    checks, channels, policies = (project["watch"][k] for k in ("checks", "channels", "policies"))
    match words:
        case ["monitoring", "uptime", "list-configs"] if opts["format"] == (
                "value(name,displayName,monitoredResource.labels.host)"):
            for c in checks:
                print(f"{c['name']}\t{c['displayName']}\t{c['host']}")
        case ["monitoring", "uptime", "create", name]:
            labels = pairs(opts["resource-labels"].split(","))
            checks.append({"name": f"projects/{ID}/uptimeCheckConfigs/{name}-{len(checks) + 7}", "displayName": name,
                           "host": labels["host"], "project": labels["project_id"], "protocol": opts["protocol"],
                           "path": opts["path"], "ssl": opts["validate-ssl"], "period": opts["period"],
                           "timeout": opts["timeout"], "codes": opts["status-codes"]})
        case ["monitoring", "uptime", "update", check]:
            found = [c for c in checks if c["name"].rpartition("/")[2] == check]
            if not found:
                return missing(f"uptimeCheckConfigs/{check}")
            found[0].update(path=opts["path"], ssl=opts["validate-ssl"], period=opts["period"],
                            timeout=opts["timeout"], codes=opts["set-status-codes"])
        case ["beta", "monitoring", "channels", "list"] if opts["format"] == "value(name,type,labels.email_address)":
            for c in channels:
                print(f"{c['name']}\t{c['type']}\t{c['email']}")
        case ["beta", "monitoring", "channels", "create"]:
            channels.append({"name": f"projects/{ID}/notificationChannels/{len(channels) + 1001}",
                             "displayName": opts["display-name"], "type": opts["type"],
                             "email": pairs(opts["channel-labels"].split(","))["email_address"]})
        case ["beta", "monitoring", "policies", "list"] if opts["format"] == "value(name,displayName)":
            for p in policies:
                print(f"{p['name']}\t{p['displayName']}")
        case ["beta", "monitoring", "policies", "create" | "update", *name]:
            policy = json.loads(opts["policy"])
            if not set(policy["notificationChannels"]) <= {c["name"] for c in channels}:
                return fail(f"ERROR: (gcloud.monitoring.policies) INVALID_ARGUMENT: {policy['notificationChannels']}")
            if not name:
                policies.append({"name": f"projects/{ID}/alertPolicies/{len(policies) + 2001}"} | policy)
            elif found := [p for p in policies if p["name"] == name[0]]:
                found[0].clear()
                found[0].update({"name": name[0]} | policy)
            else:
                return missing(name[0].removeprefix(f"projects/{ID}/"))
        case _:
            return None
    return 0


def main(args: list[str]) -> int:
    with (HERE / "calls.jsonl").open("a") as calls:
        calls.write(json.dumps(args) + "\n")
    path = HERE / "project.json"
    project = json.loads(path.read_text())
    if args[:1] == ["curl"]:
        return curl(args[1:], project, path)
    if project.get("unbound") and args[:2] != ["auth", "login"]:
        return fail(project["unbound"])
    words = [a for a in args if not a.startswith("--")]
    opts = pairs([a.removeprefix("--") for a in args if a.startswith("--")])
    zone = opts.get("zone", "")
    disks, machines, deploy = project["disks"], project["machines"], project["deploy"]
    if "monitoring" in words[:2]:
        done = watch(words, opts, project)
        if done is not None:
            path.write_text(json.dumps(project))
            return done
    match words:
        case ["config", "get-value", "account"] if project["account"]:
            print(project["account"])
        case ["config", "get-value", "account"]:
            print("(unset)", file=sys.stderr)    # as gcloud says it, with exit 0
        case ["run", "services", "describe", "ai-gateway"] if opts["format"] == "json":
            env = [{"name": "OTHER", "value": "x"}, {"name": "AI_GATEWAY_TOKEN", "value": project["token"]}]
            print(json.dumps({"spec": {"template": {"spec": {"containers": [{"env": env}]}}}}))
        case ["run", "services", "describe", "ai-gateway"]:
            print("https://gateway.invalid")
        case ["secrets", "create", name]:
            (HERE / f"secret-{name}").write_text(sys.stdin.read())
        case ["auth", "login"] if not Path(opts.get("cred-file", "")).is_file():
            return fail(f"ERROR: (gcloud.auth.login) Unable to read file [{opts.get('cred-file', '')}]")
        case ["logging", "write", _, _] if project.get("logging"):
            return fail(project["logging"])
        case ["auth", "print-access-token"]:
            print(project["access"])
        case ["services", "api-keys", "create"]:
            if project["keyerror"]:
                return fail(project["keyerror"])
            key = {"@type": "type.googleapis.com/google.api.apikeys.v2.Key", "createTime": STAMP,
                   "displayName": opts["display-name"], "etag": "standin", "keyString": project["key"],
                   "name": f"projects/{ID}/locations/global/keys/{opts['key-id']}",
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
                return fail(f"ERROR: The resource 'projects/{ID}/zones/{zone}/disks/estim-data' already exists")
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
                return fail(f"ERROR: The resource 'projects/{ID}/zones/{zone}/instances/estim' already exists")
            machines[zone] = disk
            path.write_text(json.dumps(project))
        case ["compute", "ssh" | "scp", *_]:
            if zone not in machines:
                return missing(f"zones/{zone}/instances/estim")
            return 75 if project.get("reading") and "estim-machine.sh" in opts.get("command", "") else 0
        case ["projects", "describe", name] if name == ID and opts["format"] == "value(projectNumber)":
            print(project["number"])
        case ["iam", "workload-identity-pools", "describe", "github"]:
            return 0 if deploy["pool"] else missing("locations/global/workloadIdentityPools/github")
        case ["iam", "workload-identity-pools", "create", "github"]:
            deploy["pool"] = True
            path.write_text(json.dumps(project))
        case ["iam", "workload-identity-pools", "providers", "describe", "estim-os-main"]:
            return 0 if deploy["provider"] else missing("workloadIdentityPools/github/providers/estim-os-main")
        case ["iam", "workload-identity-pools", "providers", "create-oidc" | "update-oidc" as how, "estim-os-main"]:
            if not deploy["pool"] or (how == "create-oidc") == bool(deploy["provider"]):
                return fail(f"ERROR: (gcloud.iam.workload-identity-pools.providers.{how}) refused")
            given = {"issuer": opts.get("issuer-uri"), "mapping": opts.get("attribute-mapping"),
                     "condition": opts.get("attribute-condition")}
            deploy["provider"] = (deploy["provider"] or {}) | {k: v for k, v in given.items() if v is not None}
            path.write_text(json.dumps(project))
        case ["iam", "service-accounts", "describe", name] if name == f"estim-deploy@{ID}.iam.gserviceaccount.com":
            return 0 if deploy["account"] else missing(f"serviceAccounts/{name}")
        case ["iam", "service-accounts", "create", "estim-deploy"]:
            deploy["account"] = True
            path.write_text(json.dumps(project))
        case ["iam", "roles", "describe", "estimDeploy"]:
            return 0 if deploy["role"] is not None else missing("roles/estimDeploy")
        case ["iam", "roles", "create", "estimDeploy"]:
            deploy["role"] = opts["permissions"].split(",")
            path.write_text(json.dumps(project))
        case [*_, "add-iam-policy-binding", name] if not named(name, opts, project):
            return fail(f"ERROR: (gcloud.add-iam-policy-binding) INVALID_ARGUMENT: {name}, {opts['member']} or "
                        f"{opts['role']} does not exist")
        case [*_, "describe", _]:
            return 0 if project["made"] else missing(words[-1])
        case _:
            print(f"Updated [{' '.join(words)}].", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
