"""Add a firm and its estimators, with their rights, to the development deployment in Finland.

Each person gets a verified Identity Platform account, made when absent and given the password in their file. One
transaction as estim_owner then writes the firm, its bucket, the reader and each person's membership, upload right and
reading right. A one-off Cloud Run job runs it beside a private SQL proxy, on the app's image, network and identity.
The job, its SQL login and its secret are deleted afterwards, also when the run fails. A second run with the same input
changes nothing. --dry-run changes nothing and prints what a run would do.
"""
import argparse
import base64
import io
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

REGION, APP = "europe-north1", "estim-dev"
NAME, LOGIN, WORKER = "estim-onboard", "estim_onboard", "reader"
RUN = "https://run.googleapis.com/v2"
IDP = "https://identitytoolkit.googleapis.com"
RIGHTS = ["run.jobs.create", "run.jobs.run", "run.jobs.get", "run.jobs.delete", "iam.serviceAccounts.actAs",
          "cloudsql.users.create", "cloudsql.users.delete", "secretmanager.secrets.create",
          "secretmanager.secrets.delete", "secretmanager.versions.add", "secretmanager.secrets.setIamPolicy",
          "firebaseauth.users.create", "firebaseauth.users.get", "logging.logEntries.list"]
TABLES = ("firms", "firm_buckets", "worker_firms", "people", "memberships", "tender_creators", "reading_grants")


@dataclass(frozen=True)
class Person:
    email: str
    role: str
    password: str | None


@dataclass(frozen=True)
class Target:
    image: str
    proxy: str
    account: str
    vpc: dict
    connection: str
    bucket: str
    bucket_exists: bool
    signup_disabled: bool
    min_password: int


class Google:
    def __init__(self, project: str):
        self.project = project
        self.jobs = f"{RUN}/projects/{project}/locations/{REGION}/jobs"
        self.sql = f"https://sqladmin.googleapis.com/v1/projects/{project}"
        self.secrets = f"https://secretmanager.googleapis.com/v1/projects/{project}/secrets"
        out = subprocess.run(["gcloud", "--quiet", "auth", "print-access-token"], capture_output=True, text=True)
        if out.returncode:
            raise SystemExit(f"gcloud gave no token: {out.stderr.strip()}")
        self.token = out.stdout.strip()

    def __call__(self, method: str, url: str, body: dict | None = None, *, absent_ok=False) -> dict:
        """Google's JSON answer, or {} for a 404 when absent_ok. Waits up to 15 minutes while another operation,
        such as the daily backup, holds the database."""
        headers = {"Authorization": f"Bearer {self.token}", "X-Goog-User-Project": self.project,
                   "Content-Type": "application/json"}
        data = None if body is None else json.dumps(body).encode()
        for _ in range(90):
            request = urllib.request.Request(url, data, headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=60) as answer:
                    return json.loads(answer.read() or b"{}")
            except urllib.error.HTTPError as e:
                if e.code == 404 and absent_ok:
                    return {}
                try:
                    error = json.load(e)["error"]
                except (ValueError, KeyError, TypeError):
                    error = {}
                if e.code == 409 and any(x.get("reason") == "operationInProgress" for x in error.get("errors", [])):
                    time.sleep(10)
                    continue
                raise SystemExit(f"{method} {url.split('?')[0]}: HTTP {e.code} {error.get('message', '')}") from None
        raise SystemExit(f"{method} {url.split('?')[0]}: the database stayed busy for 15 minutes")


def people(entries: list[list[str]], parser: argparse.ArgumentParser) -> list[Person]:
    found = []
    for entry in entries:
        if len(entry) not in (2, 3) or entry[1] not in ("member", "admin") or "@" not in entry[0]:
            parser.error(f"--person takes EMAIL ROLE [PASSWORD_FILE] with ROLE member or admin, not {entry}")
        password = Path(entry[2]).read_text().rstrip("\n") if len(entry) == 3 else None
        found.append(Person(entry[0].strip().lower(), entry[1], password))
    if len({p.email for p in found}) < len(found):
        parser.error("an email is given twice")
    return found


def resolve(call: Google, suffix: str) -> Target:
    """What the run needs, read from the deployed app, the database instance, the bucket and the sign-in settings."""
    service = call("GET", f"{RUN}/projects/{call.project}/locations/{REGION}/services/{APP}")["template"]
    containers = {c["name"]: c for c in service["containers"]}
    issuer = {e["name"]: e.get("value") for e in containers["app"].get("env", [])}.get("GOOGLE_CLOUD_PROJECT")
    if issuer != call.project:
        raise SystemExit(f"the app signs people in against {issuer}, not {call.project}")
    instance = call("GET", f"{call.sql}/instances/{APP}")
    if instance["state"] != "RUNNABLE":
        raise SystemExit(f"database {APP} is {instance['state']}")
    bucket = f"{call.project}-firm-{suffix}"
    present = call("GET", f"https://storage.googleapis.com/storage/v1/b/{bucket}?fields=name", absent_ok=True)
    config = call("GET", f"{IDP}/admin/v2/projects/{call.project}/config")
    policy = (config.get("passwordPolicyConfig", {}).get("passwordPolicyVersions") or [{}])[0]
    return Target(containers["app"]["image"], containers["proxy"]["image"], service["serviceAccount"],
                  service["vpcAccess"], instance["connectionName"], bucket, bool(present),
                  bool(config.get("client", {}).get("permissions", {}).get("disabledUserSignup")),
                  policy.get("customStrengthOptions", {}).get("minPasswordLength", 6))


def account(call: Google, email: str) -> dict | None:
    users = call("POST", f"{IDP}/v1/projects/{call.project}/accounts:lookup", {"email": [email]}).get("users", [])
    return next((u for u in users if u.get("email", "").lower() == email), None)


def leftovers(call: Google) -> tuple[list[str], bool]:
    """Which of the job, the SQL login and the secret exist, and whether the job is still running."""
    job = call("GET", f"{call.jobs}/{NAME}", absent_ok=True)
    running = bool(job) and any(not e.get("completionTime") for e in
                                call("GET", f"{call.jobs}/{NAME}/executions").get("executions", []))
    users = {u["name"] for u in call("GET", f"{call.sql}/instances/{APP}/users").get("items", [])}
    found = [what for what, there in (("job", job), ("SQL login", LOGIN in users),
                                      ("secret", call("GET", f"{call.secrets}/{NAME}", absent_ok=True))) if there]
    return found, running


def wait_run(call: Google, operation: dict) -> dict:
    for _ in range(300):
        if operation.get("done"):
            return operation
        time.sleep(2)
        operation = call("GET", f"{RUN}/{operation['name']}")
    raise SystemExit(f"Cloud Run operation {operation['name']} did not finish")


def wait_sql(call: Google, operation: dict) -> None:
    for _ in range(150):
        if operation.get("error"):
            raise SystemExit(f"SQL operation failed: {operation['error']}")
        if operation["status"] == "DONE":
            return
        time.sleep(2)
        operation = call("GET", f"{call.sql}/operations/{operation['name']}")
    raise SystemExit(f"SQL operation {operation['name']} did not finish")


def cleanup(call: Google) -> list[str]:
    """Delete the job, the SQL login and the secret, each whatever became of the others. Returns what failed."""
    def job():
        if call("GET", f"{call.jobs}/{NAME}", absent_ok=True):
            done = wait_run(call, call("DELETE", f"{call.jobs}/{NAME}"))
            if "error" in done:
                raise SystemExit(done["error"].get("message"))

    def login():
        if LOGIN in {u["name"] for u in call("GET", f"{call.sql}/instances/{APP}/users").get("items", [])}:
            wait_sql(call, call("DELETE", f"{call.sql}/instances/{APP}/users?host=&name={LOGIN}"))

    def secret():
        call("DELETE", f"{call.secrets}/{NAME}", absent_ok=True)

    failed = []
    for what, step in (("job", job), ("SQL login", login), ("secret", secret)):
        try:
            step()
            print(f"  {what}: gone")
        except (SystemExit, OSError) as e:
            print(f"  {what}: NOT deleted: {e}")
            failed.append(what)
    return failed


def own_lines(entries: list[dict], execution: str) -> list[str]:
    """The log lines of this execution only, since an earlier run's lines can fall in the same minute."""
    return [e["textPayload"] for e in entries
            if execution and e.get("labels", {}).get("run.googleapis.com/execution_name") == execution]


def write_rows(call: Google, target: Target, firm: str, suffix: str, members: list[tuple[str, str]]) -> dict:
    """The task's answer: the firm's ID and the rows it added per table."""
    password = secrets.token_urlsafe(32)
    config = {"firm": firm, "suffix": suffix, "issuer": call.project, "people": members, "user": LOGIN,
              "password": password}
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w") as z:
        z.writestr("__main__.py", Path(__file__).read_text())
        z.writestr("config.json", json.dumps(config))
    call("POST", f"{call.secrets}?secretId={NAME}",
         {"replication": {"userManaged": {"replicas": [{"location": REGION}]}}, "ttl": "1800s"})
    data = base64.b64encode(bundle.getvalue()).decode()
    call("POST", f"{call.secrets}/{NAME}:addVersion", {"payload": {"data": data}})
    call("POST", f"{call.secrets}/{NAME}:setIamPolicy", {"policy": {"bindings": [
        {"role": "roles/secretmanager.secretAccessor", "members": [f"serviceAccount:{target.account}"]}]}})
    wait_sql(call, call("POST", f"{call.sql}/instances/{APP}/users", {
        "name": LOGIN, "password": password, "type": "BUILT_IN", "databaseRoles": ["estim_owner"]}))
    task = {"name": "onboard", "image": target.image, "command": ["/usr/local/bin/python"],
            "args": ["-I", "/bundle/onboard.pyz"], "volumeMounts": [{"name": "bundle", "mountPath": "/bundle"}]}
    proxy = {"name": "proxy", "image": target.proxy,
             "args": ["--private-ip", "--address=127.0.0.1", "--port=5432", "--quitquitquit", "--quiet",
                      target.connection]}
    spec = {"containers": [task, proxy], "maxRetries": 0, "timeout": "300s", "serviceAccount": target.account,
            "vpcAccess": target.vpc, "volumes": [{"name": "bundle", "secret": {
                "secret": NAME, "items": [{"version": "1", "path": "onboard.pyz"}]}}]}
    created = wait_run(call, call("POST", f"{call.jobs}?jobId={NAME}",
                                  {"template": {"taskCount": 1, "parallelism": 1, "template": spec}}))
    if "error" in created:
        raise SystemExit(f"job not created: {created['error'].get('message')}")
    since = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    ran = wait_run(call, call("POST", f"{call.jobs}/{NAME}:run", {}))
    execution = (ran.get("response") or ran.get("metadata") or {}).get("name", "").rsplit("/", 1)[-1]
    query = (f'resource.type="cloud_run_job" AND resource.labels.job_name="{NAME}" AND timestamp>="{since}" '
             'AND textPayload:"ONBOARD"')
    search = {"resourceNames": [f"projects/{call.project}"], "filter": query, "orderBy": "timestamp asc"}
    for _ in range(40):
        entries = call("POST", "https://logging.googleapis.com/v2/entries:list", search).get("entries", [])
        lines = own_lines(entries, execution)
        if lines:
            break
        time.sleep(3)
    else:
        lines = []
    answer = next((json.loads(line.split(" ", 1)[1]) for line in lines if line.startswith("ONBOARD ")), None)
    if answer is None:
        raise SystemExit(f"no answer from the job, so its rows are unconfirmed and a rerun is safe: "
                         f"{ran.get('error', {}).get('message')} {' '.join(lines)}")
    return answer


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True, help="the development project's ID")
    parser.add_argument("--firm", required=True, help="the firm's name as its estimators see it")
    parser.add_argument("--suffix", required=True, help="the firm's 20-hex bucket ID from Terraform's firms")
    parser.add_argument("--person", action="append", nargs="+", required=True, metavar="FIELD",
                        help="EMAIL ROLE [PASSWORD_FILE], ROLE member or admin; repeat for each person")
    parser.add_argument("--dry-run", action="store_true", help="change nothing and print what a run would do")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{20}", args.suffix):
        parser.error("--suffix is 20 lowercase hex characters")
    persons = people(args.person, parser)
    call = Google(args.project)
    target = resolve(call, args.suffix)
    accounts = {p.email: account(call, p.email) for p in persons}
    held = call("POST", f"https://cloudresourcemanager.googleapis.com/v1/projects/{call.project}:testIamPermissions",
                {"permissions": RIGHTS}).get("permissions", [])
    missing = sorted(set(RIGHTS) - set(held))
    found, running = leftovers(call)

    stops = []
    print(f"Project {call.project}, {REGION}, app {APP}")
    print(f"  app image  {target.image}\n  proxy      {target.proxy}\n  identity   {target.account}")
    net = target.vpc["networkInterfaces"][0]
    print(f"  network    {net['network']}, subnet {net['subnetwork']}, egress {target.vpc.get('egress')}")
    print(f"  database   {target.connection}, issuer {call.project}")
    print(f"  bucket     {target.bucket}: {'present' if target.bucket_exists else 'absent'}")
    print(f"  sign-in    self sign-up {'disabled' if target.signup_disabled else 'OPEN'}, "
          f"passwords of at least {target.min_password} characters")
    print("  rights     " + (f"all {len(RIGHTS)} held" if not missing else "missing " + ", ".join(missing)))
    print("  leftovers  " + (", ".join(found) + (" (job running)" if running else "") if found else "none"))
    if not target.bucket_exists:
        stops.append(f"bucket {target.bucket} does not exist")
    if missing:
        stops.append("the credential lacks " + ", ".join(missing))
    if running:
        stops.append(f"job {NAME} is running, so another onboarding run is under way")
    print(f"Firm {args.firm!r}, bucket suffix {args.suffix}")
    for p in persons:
        a = accounts[p.email]
        if a:
            state = f"account {a['localId']}, email {'verified' if a.get('emailVerified') else 'UNVERIFIED'}" + (
                ", DISABLED" if a.get("disabled") else "")
            state += ", password file not used" if p.password else ""
            if not a.get("emailVerified") or a.get("disabled"):
                stops.append(f"{p.email} cannot sign in and this script does not change existing accounts")
        else:
            state = "no account: create it verified, " + ("with the password from its file" if p.password
                                                         else "with no password")
        if p.password and len(p.password) < target.min_password:
            stops.append(f"the password file of {p.email} is shorter than {target.min_password} characters")
        print(f"  {p.email}  {p.role}  {state}")

    if args.dry_run:
        print("A run would create the missing accounts, then a secret, a SQL login with role estim_owner and the job "
              f"{NAME}; write {', '.join(TABLES)} in one transaction; and delete the job, login and secret.")
        print("\n".join(["A run would stop before any change:", *stops]) if stops else "Nothing stops a run.")
        print("Dry run: nothing was changed.")
        return
    if stops:
        raise SystemExit("Stopped before any change: " + "; ".join(stops))
    if found:
        print("Removing what an earlier run left:")
        if failed := cleanup(call):
            raise SystemExit("could not remove " + ", ".join(failed))

    members = []
    for p in persons:
        if not accounts[p.email]:
            body = {"email": p.email, "emailVerified": True, "targetProjectId": call.project}
            call("POST", f"{IDP}/v1/accounts:signUp", body | ({"password": p.password} if p.password else {}))
            print(f"  {p.email}: account created")
        a = account(call, p.email)
        if not a or not a.get("emailVerified"):
            raise SystemExit(f"{p.email} has no verified account after creation")
        members.append((a["localId"], p.role))
    try:
        answer = write_rows(call, target, args.firm, args.suffix, members)
    finally:
        print("Cleaning up:")
        failed = cleanup(call)
    if failed:
        raise SystemExit("left behind, a rerun removes it: " + ", ".join(failed))
    added = answer["added"]
    print(f"Firm {answer['firm']}. Rows added: " + ", ".join(f"{t} {added[t]}" for t in TABLES))
    print("Nothing changed." if not any(added.values()) else "Done.")


def task():
    """In the job: write the rows as estim_owner and print the answer for main to read from the log."""
    import psycopg

    with zipfile.ZipFile(sys.argv[0]) as bundle:
        config = json.loads(bundle.read("config.json"))
    connect = partial(psycopg.connect, host="127.0.0.1", port=5432, dbname="estim", user=config["user"],
                      password=config["password"], sslmode="disable", connect_timeout=8,
                      options="-c search_path=pg_catalog -c statement_timeout=20000")
    try:
        for _ in range(30):
            try:
                db = connect()
                break
            except psycopg.OperationalError as e:
                if e.sqlstate:    # the proxy is up and the database said no
                    raise
                time.sleep(2)
        else:
            db = connect()
        with db:
            answer = write(db, config)
        print("ONBOARD " + json.dumps(answer), flush=True)
    except Exception as e:
        print(f"ONBOARD-FAILED {type(e).__name__}: {e}", flush=True)
        raise SystemExit(1) from None
    finally:
        stop = urllib.request.Request("http://127.0.0.1:9091/quitquitquit", b"", method="POST")
        urllib.request.urlopen(stop, timeout=5).close()


def write(db, config: dict) -> dict:
    db.execute("SET LOCAL ROLE estim_owner")
    added = dict.fromkeys(TABLES, 0)
    row = db.execute("SELECT f.id, f.name FROM estim.firm_buckets b JOIN estim.firms f ON f.id = b.firm "
                     "WHERE b.suffix = %s", (config["suffix"],)).fetchone()
    if row and row[1] != config["firm"]:
        raise ValueError(f"bucket {config['suffix']} belongs to the firm {row[1]!r}")
    if row:
        firm = row[0]
    else:
        firm = db.execute("INSERT INTO estim.firms (name) VALUES (%s) RETURNING id", (config["firm"],)).fetchone()[0]
        db.execute("INSERT INTO estim.firm_buckets (firm, suffix) VALUES (%s, %s)", (firm, config["suffix"]))
        added["firms"] = added["firm_buckets"] = 1
    added["worker_firms"] = db.execute("INSERT INTO estim.worker_firms (login, firm) VALUES (%s, %s) "
                                       "ON CONFLICT DO NOTHING", (WORKER, firm)).rowcount
    for uid, role in config["people"]:
        added["people"] += db.execute("INSERT INTO estim.people (issuer, uid) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                                      (config["issuer"], uid)).rowcount
        person = db.execute("SELECT id FROM estim.people WHERE issuer = %s AND uid = %s",
                            (config["issuer"], uid)).fetchone()[0]
        added["memberships"] += db.execute("INSERT INTO estim.memberships (firm, person, role) VALUES (%s, %s, %s) "
                                           "ON CONFLICT DO NOTHING", (firm, person, role)).rowcount
        held = db.execute("SELECT role FROM estim.memberships WHERE firm = %s AND person = %s",
                          (firm, person)).fetchone()[0]
        if held != role:    # changing it would end the person's sessions
            raise ValueError(f"{uid} is already {held} in this firm")
        added["tender_creators"] += db.execute("INSERT INTO estim.tender_creators (firm, person) VALUES (%s, %s) "
                                               "ON CONFLICT DO NOTHING", (firm, person)).rowcount
        added["reading_grants"] += db.execute("INSERT INTO estim.reading_grants (firm, person) VALUES (%s, %s) "
                                              "ON CONFLICT DO NOTHING", (firm, person)).rowcount
    return {"firm": str(firm), "added": added}


if __name__ == "__main__":
    if os.environ.get("CLOUD_RUN_JOB"):
        task()
    else:
        main()
