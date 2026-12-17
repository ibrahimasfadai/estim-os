"""A stand-in for gcloud, and for curl to Google's log-in service, to IAP and to GitHub's API, which
tests/test_deploy.py puts first on the PATH of a real run of deploy/golive.sh. It keeps a project whose id is
$STANDIN_PROJECT, PROJECT when that is not set, in $STANDIN/project.json, notes the words of each call in
$STANDIN/calls.jsonl, the input of each secret it makes in $STANDIN/secret-<name>, and each state of the log-in's config
in $STANDIN/auth.jsonl; only a call that changes the project writes it, as two calls of a pipeline run at once. Like
Google, it refuses a machine in a zone without its disk, a disk another machine there has, a second disk or machine of
the same name in a zone, SSH to a zone the machine is not in, a grant that names an account, a role or a machine that
is not there, a policy of IAP's that another change came before, and an alerting policy that mails a channel that is
not there; and a machine create stamps lastAttachTimestamp on the disk it names even when it is refused, as one refused
for a full zone did on 13 Dec 2026. Its list of disks also holds estim-data-old in zone a, stamped and labelled. The
project:

made      the identities, buckets, secrets, network, rules, addresses and snapshot schedule are there
accounts  {account: how many grants that name it Google still refuses}, for each account a create made (optional)
lag       how many of the first grants that name a new account Google refuses as if the account did not exist, as it
          refused estim-dev-server's first grant on 16 Dec 2026, made the moment before (optional, 0 when not set)
disks     {disk: {zone: that disk in that zone, as {"policies": [...], "stamped": bool, "labels": {...}}}}
machines  {machine: {zone: the disk attached to that machine in that zone}}
full      the zones that have no machine to give
refuse    an error every machine create fails with, or null
outage    an error every list of disks fails with, or null
tokens    {AI gateway: its caller's token}, for each AI gateway the project has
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
iap       {machine: {zone: the IAM policy of IAP's tunnel to that machine in that zone}}
ran       {machine: the words deploy/machine.sh last ran with there, the host first}: the version it runs, which a
          machine made anew has not (optional)
account   the account gcloud is signed in as, or null for none; a log-in with a credentials file that is not there
          is refused
reading   the machine a reading runs on, where deploy/machine.sh exits 75 and changes nothing (optional)
unreachable  the machines SSH does not reach (optional)
logging   an error every write to Cloud Logging fails with (optional)
limited   a token of GitHub's: its API then answers only a call with it, as it does an address over its limit for
          calls without one (optional)
subject   "custom" when the repository's runs name themselves to Google otherwise than by GitHub's default (optional)
unbound   an error every call but the log-in fails with, as when Google gives the account signed in no token
          (optional)
watch     Cloud Monitoring: {"checks": [uptime check], "channels": [notification channel], "policies": [alerting
          policy]}, each as gcloud's flags or the policy's JSON gave it, with the name Google gives it
gateway   the AI gateway's part, for tests/test_ai_gateway_deploy.py, which runs ai_gateway/golive.sh and
          ai_gateway/deploy.sh with the stand-in as docker and gh too (optional; see gateway() below)"""
import base64
import contextlib
import io
import itertools
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(os.environ["STANDIN"])
FLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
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


IAP = "https://iap.googleapis.com/v1/projects/{number}/iap_tunnel/zones/{zone}/instances/{name}:"
ADDRESSES = {"estim": "203.0.113.5", "estim-dev": "203.0.113.6"}    # the outside address Google gives each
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


def tunnel(project: dict, name: str, zone: str, method: str, body: str) -> dict | None:
    """IAP's getIamPolicy and setIamPolicy of the tunnel to the machine; None when it refuses the policy given."""
    policies = project["iap"].setdefault(name, {})
    policy = policies.get(zone, {"version": 1, "etag": "ACAB"})
    if method == "getIamPolicy":
        return policy
    given = json.loads(body)["policy"]
    if given.get("etag") != policy["etag"]:
        return None
    policies[zone] = given | {"etag": f"BwY{len(json.dumps(given))}"}
    return policies[zone]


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
    machine = next(((n, z) for n, zones in project["machines"].items() for z in zones
                    if url.startswith(IAP.format(number=project["number"], zone=z, name=n))), None)
    if method == "POST" and machine and url.endswith(("getIamPolicy", "setIamPolicy")):
        policy = tunnel(project, *machine, url.rpartition(":")[2], body or "{}")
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


def named(words: list[str], opts: dict[str, str], project: dict) -> bool:
    """Whether what a grant to or on the deploy account names is there; Google refuses one that names what is not."""
    deploy, name = project["deploy"], words[-1]
    if "estim-deploy@" not in name + opts["member"]:
        return True
    return (deploy["account"] and (words[:2] != ["compute", "instances"]
                                   or opts.get("zone") in project["machines"].get(name, {}))
            and (deploy["role"] is not None or not opts["role"].startswith("projects/")))


def machine(words: list[str], opts: dict[str, str], project: dict, path: Path) -> int:
    """gcloud compute ssh and scp to a machine, which answers what deploy/golive.sh asks it: whether it runs a version,
    and deploy/machine.sh, whose words it keeps as the version it runs."""
    name = words[2] if words[1] == "ssh" else words[3].partition(":")[0]
    if opts["zone"] not in project["machines"].get(name, {}):
        return missing(f"zones/{opts['zone']}/instances/{name}")
    if name in project.get("unreachable", []):
        return fail("ERROR: (gcloud.compute.start-iap-tunnel) Error while connecting [4003: 'failed to connect to "
                    "backend']. (Failed to connect to port 22)")
    command = opts.get("command", "")
    if "systemctl cat estim.service" in command:
        print("runs" if name in project["ran"] else "new")
    elif "estim-machine.sh" in command:
        if project.get("reading") == name:
            return 75
        project["ran"][name] = shlex.split(command)[3:]
        path.write_text(json.dumps(project))
    return 0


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


REGION = "europe-north1"
HOST = f"{REGION}-docker.pkg.dev"
SAMPLE = "us-docker.pkg.dev/cloudrun/container/hello"    # Google's sample container, which runs no code of ours
DEPLOYER = f"ai-gateway-deploy@{ID}.iam.gserviceaccount.com"
ENV_NAMES = "value(spec.template.spec.containers[0].env[].name)"    # the settings' names, as gcloud prints them


def environment(dockerfile: str, given: dict[str, str]) -> dict[str, str]:
    """The environment the Dockerfile's ARG and ENV lines give its image, from the build args given."""
    out, args = {}, {}
    for line in dockerfile.splitlines():
        match line.split(None, 1):
            case ["ARG", name]:
                args[name] = given.get(name, "")
            case ["ENV", pair]:
                name, _, value = pair.partition("=")
                for arg, v in args.items():
                    value = value.replace(f"${{{arg}}}", v).replace(f"${arg}", v)
                out[name] = value
    return out


def answers(port: int) -> str | None:
    """What the code at the port answers on /version, or None while nothing does."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/version", timeout=1) as r:
            return r.read().decode()
    except OSError:
        return None


def serve(gw: dict, name: str, service: dict, image: str | None) -> bool:
    """Runs the image as Cloud Run runs a revision of the service of that name: serve.py from the image's files, with
    the service's settings over the image's environment and K_SERVICE its name, at the service's port, in place of what
    ran there. False, and what ran before runs again, when it does not answer within 10 s, as Cloud Run keeps the
    revision before when a new one does not start."""
    if service.get("pid"):
        with contextlib.suppress(ProcessLookupError):
            os.kill(service["pid"], signal.SIGTERM)
        for _ in range(100):
            if answers(service["port"]) is None:
                break
            time.sleep(0.05)
    service["pid"] = None
    if image is None or image == SAMPLE:
        return True
    built = gw["images"][image]
    env = {"PATH": "/usr/bin:/bin"} | built["env"] | service["settings"] | {"PORT": str(service["port"]),
                                                                             "K_SERVICE": name}
    child = subprocess.Popen([sys.executable, "-I", "serve.py"], cwd=built["files"], env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    gw["pids"].append(child.pid)
    for _ in range(200):
        if answers(service["port"]) is not None:
            service["pid"] = child.pid
            return True
        if child.poll() is not None:
            break
        time.sleep(0.05)
    child.kill()
    serve(gw, name, service, service.get("image"))
    return False


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def updated(items: str) -> dict[str, str]:
    """--update-env-vars' K=V,K=V as {K: V}."""
    return pairs(items.split(",")) if items else {}


def dispatched(flow: str, inputs: dict[str, str], project: dict) -> dict:
    """A run of the workflow, as GitHub runs it when started by hand with the inputs: its one step's shell with the
    env that step names from the inputs, the repository's variables and its secrets, in a folder of its own, and then
    the file upload-artifact keeps. Gives {"ok": whether the step passed, "artifacts": {name: [file, base64 of it]}}."""
    text = (FLOWS / flow).read_text()
    known = {"inputs": inputs, "vars": project.get("variables", {}), "secrets": project.get("secrets", {})}
    env = {k: known[where].get(name, "") for k, where, name in
           re.findall(r"^\s+(\w+): \$\{\{ (inputs|vars|secrets)\.(\w+) \}\}$", text, re.M)}
    [script] = re.findall(r"^( +)run: \|\n((?:\1  .*\n)+)", text, re.M)
    kept = re.findall(r"uses: actions/upload-artifact@.*\n\s+with:\n\s+name: (\S+)\n\s+path: (\S+)", text)
    with tempfile.TemporaryDirectory() as here:
        step = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script[1]], cwd=here,
                              env={"PATH": os.environ["PATH"]} | env, capture_output=True, stdin=subprocess.DEVNULL)
        return {"ok": step.returncode == 0, "artifacts": {} if step.returncode else {
            name: [path, base64.b64encode((Path(here) / path).read_bytes()).decode()] for name, path in kept}}


def gh(args: list[str], project: dict) -> int:
    """gh as ai_gateway/golive.sh, ai_gateway/golive-dev.sh and tools/dev-gateway.sh call it, signed in as an admin
    of example/estim-os: the repository's name and id, its variables and secrets, the pinned issue, and the runs of a
    workflow started by hand, each a run of dispatched() that the project keeps in "runs"."""
    variables, runs = project.get("variables", {}), project.setdefault("runs", [])
    flags = {a: b for a, b in itertools.pairwise(args) if a.startswith("--")}
    match args:
        case ["repo", "view", *_]:
            print("example/estim-os")
        case ["api", "repos/example/estim-os", *_]:
            print(project["github"])
        case ["variable", "get", name, *_]:
            if name not in variables:
                return fail(f"variable {name} was not found")
            print(variables[name])
        case ["variable", "set", name, *_]:
            project["variables"] = variables | {name: flags["--body"]}
        case ["secret", "set", name, *_]:    # without --body gh takes the secret from stdin, as given
            project["secrets"] = project.get("secrets", {}) | {name: sys.stdin.read()}
        case ["workflow", "run", flow, *_]:
            fields = dict(b.split("=", 1) for a, b in itertools.pairwise(args) if a == "-f")
            runs.append(dispatched(flow, fields, project))
            print(f"https://github.com/example/estim-os/actions/runs/{len(runs)}")
        case ["run", "watch", number, "--exit-status"]:
            return 0 if runs[int(number) - 1]["ok"] else 1
        case ["run", "download", number, *_]:
            if flags["--name"] not in (kept := runs[int(number) - 1]["artifacts"]):
                return fail("no artifact matches any of the names or patterns provided")
            file, data = kept[flags["--name"]]
            (Path(flags["--dir"]) / file).write_bytes(base64.b64decode(data))
        case ["issue", "create", *_]:
            print("https://github.com/example/estim-os/issues/7")
        case ["issue", "pin", *_]:
            pass
        case _:
            return fail(f"gh: no stand-in for {args}")
    return 0


def docker(args: list[str], gw: dict) -> int:
    """docker as ai_gateway/deploy.sh and ai_gateway/try.sh call it: a log-in to Artifact Registry with the access token
    on stdin, kept in $DOCKER_CONFIG as docker keeps it; a build from a tar on stdin; a push to the repository
    ai-gateway, which needs that log-in and the repository. Each says what docker says, the project among it. And a
    container of a built image, started with its settings and its port 8080 at a free port: serve.py from the image's
    files, its address, whether it runs, what it said, and its end."""
    words = [a for a in args if not a.startswith("--")]
    opts = pairs([a.removeprefix("--") for a in args if a.startswith("--")])
    config = Path(os.environ.get("DOCKER_CONFIG") or Path.home() / ".docker") / "config.json"
    match words:
        case ["login", url]:
            token = sys.stdin.read().strip()
            if (gw.get("denied") or opts.get("username") != "oauth2accesstoken" or token != gw["access"]
                    or url != f"https://{HOST}"):
                return fail(f"Error response from daemon: Get \"{url}/v2/\": denied: Unauthenticated request.")
            auth = base64.b64encode(f"oauth2accesstoken:{token}".encode()).decode()
            config.parent.mkdir(parents=True, exist_ok=True)
            config.write_text(json.dumps({"auths": {HOST: {"auth": auth}}}))
            print("Login Succeeded")
        case ["build", "-"]:
            (HERE / "images").mkdir(exist_ok=True)
            files = Path(tempfile.mkdtemp(dir=HERE / "images"))
            with tarfile.open(fileobj=io.BytesIO(sys.stdin.buffer.read())) as tar:
                tar.extractall(files, filter="data")
            given = pairs([opts["build-arg"]]) if "build-arg" in opts else {}
            env = environment((files / "Dockerfile").read_text(), given)
            gw["images"][opts["tag"]] = {"files": str(files), "env": env, "pushed": False}
            print(f"naming to docker.io/library/{opts['tag']} done", file=sys.stderr)
        case ["push", image]:
            print(f"The push refers to repository [{image.rpartition(':')[0]}]")
            if HOST not in json.loads(config.read_text() if config.exists() else "{}").get("auths", {}):
                return fail("unauthorized: authentication failed")
            if image not in gw["images"] or not gw["repository"]:
                return fail(f"name unknown: Repository \"ai-gateway\" not found or {image} not built")
            if not image.startswith(f"{HOST}/{ID}/ai-gateway/"):
                return fail(f"denied: Permission \"artifactregistry.repositories.uploadArtifacts\" denied on {image}")
            gw["images"][image]["pushed"] = True
        case ["run", image] if "detach" in opts and opts.get("publish") == "127.0.0.1::8080":
            if image not in gw["images"]:
                return fail(f"Unable to find image '{image}' locally")
            port = free_port()
            settings = pairs([a.removeprefix("--env=") for a in args if a.startswith("--env=")])
            (HERE / "containers").mkdir(exist_ok=True)
            handle, name = tempfile.mkstemp(dir=HERE / "containers")
            os.close(handle)
            said = Path(name)
            env = {"PATH": "/usr/bin:/bin"} | gw["images"][image]["env"] | settings | {"PORT": str(port)}
            with said.open("w") as out:
                child = subprocess.Popen([sys.executable, "-I", "serve.py"], cwd=gw["images"][image]["files"], env=env,
                                         stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
            gw["pids"].append(child.pid)
            gw.setdefault("containers", {})[said.name] = {"pid": child.pid, "port": port, "said": str(said)}
            print(said.name)
        case ["port", name, "8080"] if name in gw.get("containers", {}):
            print(f"127.0.0.1:{gw['containers'][name]['port']}")
        case ["container", "inspect", name] if opts.get("format") == "{{.State.Running}}" and name in gw.get(
                "containers", {}):
            try:
                os.kill(gw["containers"][name]["pid"], 0)
                print("true")
            except ProcessLookupError:
                print("false")
        case ["logs", name] if name in gw.get("containers", {}):
            print(Path(gw["containers"][name]["said"]).read_text(), end="")
        case ["rm", name] if "force" in opts and name in gw.get("containers", {}):
            with contextlib.suppress(ProcessLookupError):
                os.kill(gw["containers"].pop(name)["pid"], signal.SIGKILL)
            print(name)
        case _:
            return fail(f"docker: no stand-in for {args}")
    return 0


def gateway(args: list[str], project: dict, path: Path) -> int | None:
    """The AI gateways' part of the project, which tests/test_ai_gateway_deploy.py keeps in project["gateway"]:

    services    {name: the Cloud Run service of that name}, each {"settings": its environment as Cloud Run holds it,
                "image": the image it runs, "account": the identity it runs as, "port": where it answers, "pid": the
                code that answers there}; a deploy that makes one gives it a free port
    databases   the names of the project's Firestore databases
    images      {image: {"files": folder, "env": the image's environment, "pushed": bool}}, as docker built them
    pids        all code that ever answered for a service or a container
    repository  whether the repository ai-gateway in Artifact Registry is there
    cleanup     the cleanup rules of that repository as golive.sh sets them, and whether they only try (optional)
    account     whether the account ai-gateway-deploy is there
    access      the access token gcloud gives
    builder     the member that holds roles/run.builder on the project, as the deploy from source left it (optional)
    stuck       true when Cloud Run takes a deploy but its traffic stays where it was (optional)
    down        true when Cloud Run takes a deploy and then nothing answers at the address (optional)
    denied      true when Artifact Registry refuses docker's log-in (optional)

    gcloud's calls on the services, the databases, the repository and the account; docker's and gh's. None for a call
    it does not know, which the project's other cases then take."""
    gw, before = project["gateway"], json.dumps(project)
    head, rest = args[0], args[1:]
    if head == "gh":
        done = gh(rest, project)
    elif head == "docker":
        done = docker(rest, gw)
    else:
        done = cloud_run(args, gw)
    if json.dumps(project) != before:    # only then, as the calls of a pipeline run at once
        path.write_text(json.dumps(project))
    return done


def cloud_run(args: list[str], gw: dict) -> int | None:
    """gcloud's calls on the AI gateways' services and Firestore databases, the repository ai-gateway and the account
    ai-gateway-deploy."""
    words = [a for a in args if not a.startswith("--")]
    opts = pairs([a.removeprefix("--") for a in args if a.startswith("--")])
    match words:    # the service a call names
        case ["run", "services", _, name, *_] | ["run", "deploy", name, *_]:
            pass
        case _:
            name = ""
    service: dict = gw["services"].get(name) or {}
    if name and not service:
        if words[:2] != ["run", "deploy"]:
            return fail(f"ERROR: (gcloud.run.services.{words[2]}) Cannot find service [{name}]")
        if "env-vars-file" not in opts:    # the deploy account may deploy a service, never make one
            return fail(f"ERROR: (gcloud.run.deploy) PERMISSION_DENIED: Permission 'run.services.create' denied on "
                        f"resource 'namespaces/{ID}/services/{name}' (or resource may not exist).")
        service = gw["services"][name] = {"settings": {}, "image": None, "account": opts["service-account"],
                                          "port": free_port(), "pid": None}
    match words:
        case ["run", "services", "describe", _] if opts.get("format") == "value(status.url)":
            print(f"http://127.0.0.1:{service['port']}")
        case ["run", "services", "describe", _] if opts.get("format") == ENV_NAMES:
            print(";".join(service["settings"]))
        case ["run", "services", "describe", _] if opts.get("format") == "json":
            box = {"image": service["image"], "env": [{"name": k, "value": v} for k, v in service["settings"].items()]}
            print(json.dumps({"spec": {"template": {"spec": {"serviceAccountName": service["account"],
                                                             "containers": [box]}}}}))
        case ["run", "deploy", _]:
            image = opts["image"]
            if image != SAMPLE and not gw["images"].get(image, {}).get("pushed"):
                return fail(f"ERROR: (gcloud.run.deploy) Image '{image}' not found.")
            print(f"Deploying container to Cloud Run service [{name}] in project [{ID}] region [{REGION}]",
                  file=sys.stderr)
            if "env-vars-file" in opts:
                service["settings"] = {k: json.loads(v) for k, _, v in (line.partition(": ") for line in
                                       Path(opts["env-vars-file"]).read_text().splitlines())}
            if gw.get("down"):
                serve(gw, name, service, None)
            elif not gw.get("stuck"):
                if not serve(gw, name, service, image):
                    return fail(f"ERROR: (gcloud.run.deploy) Revision '{name}-00002-xyz' is not ready and cannot "
                                "serve traffic. The user-provided container failed to start and listen on the port.")
                service["image"] = image
            print(f"Service [{name}] revision has been deployed and is serving 100 percent of traffic.\n"
                  f"Service URL: http://127.0.0.1:{service['port']}", file=sys.stderr)
        case ["run", "services", "update", _]:
            # A new revision with the settings changed, which takes the traffic only once it starts.
            before, image, service["image"] = service["settings"], service.get("image"), None
            gone = opts.get("remove-env-vars", "").split(",")
            service["settings"] = {k: v for k, v in (before | updated(opts.get("update-env-vars", ""))).items()
                                   if k not in gone}
            if not serve(gw, name, service, image):
                service["settings"], service["image"] = before, image
                serve(gw, name, service, image)
                return fail(f"ERROR: (gcloud.run.services.update) Revision '{name}-00003-xyz' is not ready and "
                            "cannot serve traffic. The user-provided container failed to start and listen on the port.")
            service["image"] = image
        case ["firestore", "databases", "describe"]:
            return 0 if opts["database"] in gw["databases"] else missing(f"databases/{opts['database']}")
        case ["firestore", "databases", "create"]:
            if opts["database"] in gw["databases"]:
                return fail(f"ERROR: (gcloud.firestore.databases.create) Database '{opts['database']}' already exists")
            gw["databases"].append(opts["database"])
        case ["artifacts", "repositories", "describe", "ai-gateway"]:
            return 0 if gw["repository"] else missing("locations/europe-north1/repositories/ai-gateway")
        case ["artifacts", "repositories", "create", "ai-gateway"]:
            if gw["repository"]:
                return fail("ERROR: (gcloud.artifacts.repositories.create) ALREADY_EXISTS")
            gw["repository"] = True
        case ["artifacts", "repositories", "add-iam-policy-binding" | "set-cleanup-policies", "ai-gateway"] if not gw[
                "repository"]:
            return missing("locations/europe-north1/repositories/ai-gateway")
        case ["artifacts", "repositories", "set-cleanup-policies", "ai-gateway"]:
            gw["cleanup"] = {"policies": json.loads(Path(opts["policy"]).read_text()), "dry run": "dry-run" in opts}
        case ["iam", "service-accounts", "describe", name] if name == DEPLOYER:
            return 0 if gw["account"] else missing(f"serviceAccounts/{name}")
        case ["iam", "service-accounts", "create", "ai-gateway-deploy"]:
            gw["account"] = True
        case [*_, "add-iam-policy-binding", name] if DEPLOYER in name + opts.get("member", "") and not gw["account"]:
            return fail(f"ERROR: (gcloud.add-iam-policy-binding) INVALID_ARGUMENT: {DEPLOYER} does not exist")
        case ["projects", "get-iam-policy", _] if opts.get("flatten") == "bindings[].members":
            want = dict(term.split("=", 1) for term in opts.get("filter", "").split(" AND "))
            rows = [{"bindings.role": "roles/run.builder", "bindings.members": gw.get("builder")}]
            for row in rows if gw.get("builder") else []:
                if all(row.get(key) == value for key, value in want.items()):
                    print(row[opts["format"].removeprefix("value(").removesuffix(")")])
        case ["projects", "remove-iam-policy-binding", _] if opts.get("role") == "roles/run.builder":
            if opts.get("member") != gw.get("builder"):
                return fail("ERROR: (gcloud.projects.remove-iam-policy-binding) Policy binding with the specified "
                            "principal, role, and condition not found!")
            gw["builder"] = None
        case ["auth", "print-access-token"]:
            print(gw["access"])
        case _:
            return None
    return 0


def unseen(args: list[str], project: dict, path: Path) -> int | None:
    """A create of an account, noted with the grants that name it Google will refuse; and Google's answer to one of
    those grants. None for any other call, and for a create, which the project's other cases then take."""
    words = [a for a in args if not a.startswith("--")]
    member = pairs([a.removeprefix("--") for a in args if a.startswith("--")]).get("member", "")
    accounts = project.get("accounts", {})
    if words[:3] == ["iam", "service-accounts", "create"]:
        project["accounts"] = accounts | {f"{words[3]}@{ID}.iam.gserviceaccount.com": project.get("lag", 0)}
        path.write_text(json.dumps(project))
        return None
    if "add-iam-policy-binding" not in words:
        return None
    named = (words[-1], member.removeprefix("serviceAccount:"))
    late = next((a for a, left in accounts.items() if left and a in named), None)
    if late is None:
        return None
    accounts[late] -= 1
    path.write_text(json.dumps(project))
    command = ".".join(words[:words.index("add-iam-policy-binding") + 1])
    return fail(f"ERROR: (gcloud.{command}) INVALID_ARGUMENT: Service account {late} does not exist.")


def main(args: list[str]) -> int:
    with (HERE / "calls.jsonl").open("a") as calls:
        calls.write(json.dumps(args) + "\n")
    path = HERE / "project.json"
    project = json.loads(path.read_text())
    if args[:1] == ["curl"]:
        return curl(args[1:], project, path)
    if (refused := unseen(args, project, path)) is not None:
        return refused
    if "gateway" in project and (done := gateway(args, project, path)) is not None:
        return done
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
        case ["run", "services", "describe", name] if name not in project["tokens"]:
            return fail(f"ERROR: (gcloud.run.services.describe) Cannot find service [{name}]")
        case ["run", "services", "describe", name] if opts["format"] == "json":
            env = [{"name": "OTHER", "value": "x"}, {"name": "AI_GATEWAY_TOKEN", "value": project["tokens"][name]}]
            print(json.dumps({"spec": {"template": {"spec": {"containers": [{"env": env}]}}}}))
        case ["run", "services", "describe", name]:
            print(f"https://{name}.invalid")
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
        case ["compute", "addresses", "describe", name] if "format" in opts and name in ADDRESSES:
            print(ADDRESSES[name])
        case ["compute", "disks", "describe", name]:
            return 0 if zone in disks.get(name, {}) else missing(f"zones/{zone}/disks/{name}")
        case ["compute", "disks", "list"]:
            if project["outage"]:
                return fail(project["outage"])
            for disk in [OLD] + [{"name": n, "zone": z} | d for n, zones in disks.items() for z, d in zones.items()]:
                print(value(opts["format"], disk))
        case ["compute", "disks", "add-labels", name]:
            if zone not in disks.get(name, {}):
                return missing(f"zones/{zone}/disks/{name}")
            disks[name][zone]["labels"] |= pairs(opts["labels"].split(","))
            path.write_text(json.dumps(project))
        case ["compute", "instances", "describe", name]:
            return 0 if zone in machines.get(name, {}) else missing(f"zones/{zone}/instances/{name}")
        case ["compute", "disks", "create", name]:
            if zone in disks.get(name, {}):
                return fail(f"ERROR: The resource 'projects/{ID}/zones/{zone}/disks/{name}' already exists")
            disks.setdefault(name, {})[zone] = {"policies": [p for p in opts.get("resource-policies", "").split(",")
                                                             if p], "stamped": False, "labels": {}}
            path.write_text(json.dumps(project))
        case ["compute", "instances", "create", name]:
            disk = pairs(opts["disk"].split(","))["name"]
            if zone not in disks.get(disk, {}):
                return missing(f"zones/{zone}/disks/{disk}")
            disks[disk][zone]["stamped"] = True
            path.write_text(json.dumps(project))
            if project["refuse"]:
                return fail(project["refuse"])
            if zone in project["full"]:
                return fail(FULL.format(zone=zone))
            if zone in machines.get(name, {}):
                return fail(f"ERROR: The resource 'projects/{ID}/zones/{zone}/instances/{name}' already exists")
            if user := next((m for m, zones in machines.items() if zones.get(zone) == disk), None):
                return fail(f"ERROR: The disk resource 'projects/{ID}/zones/{zone}/disks/{disk}' is already being used "
                            f"by 'projects/{ID}/zones/{zone}/instances/{user}'")
            machines.setdefault(name, {})[zone] = disk
            project["ran"].pop(name, None)    # a machine made anew runs no version
            path.write_text(json.dumps(project))
        case ["compute", "ssh" | "scp", *_]:
            return machine(words, opts, project, path)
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
        case ["iam", "service-accounts", "describe", name]:
            return 0 if project["made"] or name in project.get("accounts", {}) else missing(f"serviceAccounts/{name}")
        case ["iam", "service-accounts", "create", "estim-deploy"]:
            deploy["account"] = True
            path.write_text(json.dumps(project))
        case ["iam", "roles", "describe", "estimDeploy"]:
            return 0 if deploy["role"] is not None else missing("roles/estimDeploy")
        case ["iam", "roles", "create", "estimDeploy"]:
            deploy["role"] = opts["permissions"].split(",")
            path.write_text(json.dumps(project))
        case [*_, "add-iam-policy-binding", name] if not named(words, opts, project):
            return fail(f"ERROR: (gcloud.add-iam-policy-binding) INVALID_ARGUMENT: {name}, {opts['member']} or "
                        f"{opts['role']} does not exist")
        case [*_, "describe", _]:
            return 0 if project["made"] else missing(words[-1])
        case _:
            print(f"Updated [{' '.join(words)}].", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
