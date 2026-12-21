"""A stand-in for gcloud, docker and gh, which tests/test_ai_gateway_deploy.py puts first on the PATH of real runs of
ai_gateway/golive.sh, golive-dev.sh and deploy.sh and of tools/dev-gateway.sh. It keeps a project whose id is $STANDIN_PROJECT, PROJECT when that is
not set, in $STANDIN/project.json, and notes the words of each call in $STANDIN/calls.jsonl; only a call that changes
the project writes it, as two calls of a pipeline run at once. Like Google, it refuses a grant that names an account it
does not see yet. The project:

made      the identities and whatever else a describe asks for are there
accounts  {account: how many grants that name it Google still refuses}, for each account a create made (optional)
lag       how many of the first grants that name a new account Google refuses as if the account did not exist, as it
          refused estim-dev-server's first grant on 16 Dec 2026, made the moment before (optional, 0 when not set)
number    the project's number
github    the id GitHub gives the repository example/estim-os
provider  GitHub's log-in to Google, the provider estim-os-main, as its issuer, mapping and condition, or null
gateway   the AI gateway's part (see gateway() below)"""
import base64
import contextlib
import io
import itertools
import json
import os
import re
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


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def missing(what: str) -> int:
    return fail(f"ERROR: Could not fetch resource:\n - The resource 'projects/{ID}/{what}' was not found")


def pairs(items: list[str]) -> dict[str, str]:
    """name=value items as {name: value}, a name alone as {name: ''}."""
    return {name: value for name, _, value in (i.partition("=") for i in items)}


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
    if (refused := unseen(args, project, path)) is not None:
        return refused
    if (done := gateway(args, project, path)) is not None:
        return done
    words = [a for a in args if not a.startswith("--")]
    opts = pairs([a.removeprefix("--") for a in args if a.startswith("--")])
    match words:
        case ["auth", "login"] if not Path(opts.get("cred-file", "")).is_file():
            return fail(f"ERROR: (gcloud.auth.login) Unable to read file [{opts.get('cred-file', '')}]")
        case ["projects", "describe", name] if name == ID and opts["format"] == "value(projectNumber)":
            print(project["number"])
        case ["iam", "workload-identity-pools", "providers", "describe", "estim-os-main"]:
            return 0 if project["provider"] else missing("workloadIdentityPools/github/providers/estim-os-main")
        case ["iam", "service-accounts", "describe", name]:
            return 0 if project["made"] or name in project.get("accounts", {}) else missing(f"serviceAccounts/{name}")
        case [*_, "describe", _]:
            return 0 if project["made"] else missing(words[-1])
        case _:
            print(f"Updated [{' '.join(words)}].", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
