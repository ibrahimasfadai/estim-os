"""Google's log-in service, Firebase Authentication, as api/identity.py meets it on this machine: the Identity Toolkit
calls the server makes (accounts:signInWithPassword, accounts:sendOobCode, projects.accounts.lookup and the project's
config) and accounts:signUp, which it never makes; and the metadata server that gives the machine's identity its token.
It holds two projects, ours and another, each with its own API key and accounts, and the token is good on ours only, as
Google grants the machine's identity a role in its own project. An error is {"error": {"code", "message", "errors"}}
with the code in its message, as Google's documentation shows. Email enumeration protection is on unless turned off:
then a wrong email and a wrong password get answers of their own, and a reset for an email with no account is refused
EMAIL_NOT_FOUND, and for a blocked one USER_DISABLED. The project ids, keys and token are invented. tests/ and
./dev drive it in Python, and app/e2e-live over HTTP:

    .venv/bin/python -I tests/standin_identity.py <port>
    POST /standin {"add": {"email": e, "password": p}}      the owner adds a person in Google's console
    POST /standin {"add": {"email": e, "password": p, "emailVerified": true}}   returns localId for the fixture
    POST /standin {"block": e} | {"unblock": e} | {"delete": e}
    POST /standin {"email": [e, new]}                       the owner changes the account's email to new
    POST /standin {"exceed": e}                             Google has sent e all the reset emails it will for now
    POST /standin {"follow": {"email": e, "password": p}}   the person follows the reset email's link and sets p
    POST /standin {"outage": true}                          every call but /standin answers 503, until false
    POST /standin {"hang": s}                               every call but /standin answers s seconds late, until 0
    POST /standin {"refuse": message}                       every accounts call answers 400 message, until null
    POST /standin {"protection": false}                     email enumeration protection off, until true
    POST /standin {"config": {...}}                         our project's config from now on
    GET  /standin                                           {"sent": [{"email", "locale"}], "calls": [path, ...]}"""
import json
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.identity import Google

PROJECT, KEY = "standin-project", "standin-key"
OTHER, OTHER_KEY = "other-project", "other-key"
TOKEN = "standin-access-token"
LEAST = 8


def config() -> dict:
    """Our project's config as the log-in needs it (deploy/managed/README.md, Before live use): no self sign-up, and a
    password of at least LEAST characters required, also at sign-in."""
    least = {"customStrengthOptions": {"minPasswordLength": LEAST}}
    return {"client": {"permissions": {"disabledUserSignup": True}},
            "passwordPolicyConfig": {"passwordPolicyEnforcementState": "ENFORCE", "forceUpgradeOnSignin": True,
                                     "passwordPolicyVersions": [least]}}


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Identity:
    def __init__(self, port: int = 0):
        self.lock = threading.Lock()
        self.reset()
        identity = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.answer()

            def do_POST(self):
                self.answer()

            def answer(self):
                url = urlsplit(self.path)
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                try:
                    out = identity.handle(self.command, url.path, parse_qs(url.query), dict(self.headers), body)
                    self.reply(200, out)
                except Refused as e:
                    words = str(e)
                    self.reply(e.status, {"error": {"code": e.status, "message": words,
                                                    "errors": [{"message": words, "domain": "global",
                                                                "reason": "invalid"}]}})

            def reply(self, status: int, obj):
                out = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=UTF-8")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def reset(self) -> None:
        """No accounts, no email sent, no call noted or token issued, the config above, email enumeration protection
        on, and no outage or refusal."""
        with self.lock:
            self.users: dict[str, dict[str, dict]] = {PROJECT: {}, OTHER: {}}
            self.config, self.outage, self.hang, self.refuse, self.protection = config(), False, 0.0, None, True
            self.sent: list[dict] = []
            self.calls: list[str] = []
            self.issued: list[str] = []

    def add(self, email: str, password: str, project: str = PROJECT, *, verified: bool = False) -> str:
        """The account the owner adds, or a new password the owner sets for it; its uid."""
        with self.lock:
            had = self.find(project, email)
            uid = had["localId"] if had else secrets.token_hex(14)
            self.users[project][uid] = {"localId": uid, "email": email.lower(), "password": password,
                                        "emailVerified": verified, "disabled": False, "validSince": self.since(had)}
            return uid

    def find(self, project: str, email: str) -> dict | None:
        return next((u for u in self.users[project].values() if u["email"] == email.strip().lower()), None)

    @staticmethod
    def since(had: dict | None) -> str:
        """validSince for a password set now: tokens of an earlier one stop, also within the same second."""
        return str(max(int(time.time()), int(had["validSince"]) + 1 if had else 0))

    def set(self, what: dict) -> str | None:
        if "add" in what:
            user = what["add"]
            return self.add(user["email"], user["password"], verified=user.get("emailVerified") is True)
        with self.lock:
            for word, disabled in (("block", True), ("unblock", False)):
                if word in what:
                    self.account(what[word])["disabled"] = disabled
            if "delete" in what:
                del self.users[PROJECT][self.account(what["delete"])["localId"]]
            if "email" in what:
                self.account(what["email"][0])["email"] = what["email"][1].lower()
            if "exceed" in what:
                self.account(what["exceed"])["exceeded"] = True
            if "follow" in what:
                self.follow(what["follow"]["email"], what["follow"]["password"])
            if "outage" in what:
                self.outage = bool(what["outage"])
            if "hang" in what:
                self.hang = float(what["hang"])
            if "refuse" in what:
                self.refuse = what["refuse"]
            if "protection" in what:
                self.protection = bool(what["protection"])
            if "config" in what:
                self.config = what["config"]

    def account(self, email: str) -> dict:
        if not (u := self.find(PROJECT, email)):
            raise Refused(404, f"no account {email}")
        return u

    def follow(self, email: str, password: str) -> None:
        """The reset email's link, used once: the person sets a password that the policy takes."""
        if not (sent := next((s for s in self.sent if s["email"] == email.lower() and not s["used"]), None)):
            raise Refused(400, "INVALID_OOB_CODE")
        if len(password) < LEAST:
            raise Refused(400, "PASSWORD_DOES_NOT_MEET_REQUIREMENTS")
        sent["used"] = True
        u = self.account(email)
        u["password"], u["validSince"] = password, self.since(u)

    def handle(self, method: str, path: str, query: dict, headers: dict, body: dict) -> dict:
        if path == "/standin":
            uid = self.set(body) if method == "POST" else None
            with self.lock:
                return {**({"localId": uid} if uid else {}),
                        "sent": [{"email": s["email"], "locale": s["locale"]} for s in self.sent],
                        "calls": list(self.calls)}
        with self.lock:
            self.calls.append(path)
            hang = self.hang
        time.sleep(hang)
        with self.lock:
            if self.outage:
                raise Refused(503, "The service is currently unavailable.")
            if self.refuse and path.startswith("/v1/"):
                raise Refused(400, self.refuse)
            match method, path.split("/")[1:]:
                case "GET", ["computeMetadata", "v1", "instance", "service-accounts", "default", "token"]:
                    if headers.get("Metadata-Flavor") != "Google":
                        raise Refused(403, "Missing Metadata-Flavor:Google header.")
                    return {"access_token": TOKEN, "expires_in": 3599, "token_type": "Bearer"}
                case "POST", ["v1", call]:
                    return self.client(call, self.keyed(query), headers, body)
                case "POST", ["v1", "projects", project, "accounts:lookup"]:
                    self.admin(headers, project)
                    users = [{k: v for k, v in u.items() if k != "password"} for u in self.users[project].values()
                             if u["localId"] in body.get("localId", []) or u["email"] in body.get("email", [])]
                    return {"kind": "identitytoolkit#GetAccountInfoResponse"} | ({"users": users} if users else {})
                case "GET", ["admin", "v2", "projects", project, "config"]:
                    self.admin(headers, project)
                    return {"name": f"projects/{project}/config"} | self.config
            raise Refused(404, f"no such call {method} {path}")

    def keyed(self, query: dict) -> str:
        """The project the call's API key names."""
        key = query.get("key", [""])[0]
        if (project := {KEY: PROJECT, OTHER_KEY: OTHER}.get(key)) is None:
            raise Refused(400, "API key not valid. Please pass a valid API key.")
        return project

    def admin(self, headers: dict, project: str) -> None:
        if headers.get("Authorization") != f"Bearer {TOKEN}":
            raise Refused(401, "Request had invalid authentication credentials.")
        if project != PROJECT:
            raise Refused(403, "The caller does not have permission")

    def client(self, call: str, project: str, headers: dict, body: dict) -> dict:
        email = str(body.get("email", ""))
        u = self.find(project, email)
        match call:
            case "accounts:signInWithPassword":
                if not u or u["password"] != body.get("password"):
                    raise Refused(400, "INVALID_LOGIN_CREDENTIALS" if self.protection else
                                  "INVALID_PASSWORD" if u else "EMAIL_NOT_FOUND")
                if u["disabled"]:
                    raise Refused(400, "USER_DISABLED")
                tokens = [secrets.token_urlsafe(32), secrets.token_urlsafe(32)]
                self.issued += tokens
                return {"localId": u["localId"], "email": u["email"], "idToken": tokens[0], "refreshToken": tokens[1],
                        "expiresIn": "3600", "registered": True}
            case "accounts:sendOobCode" if body.get("requestType") == "PASSWORD_RESET":
                if not self.protection and (not u or u["disabled"]):
                    raise Refused(400, "USER_DISABLED" if u else "EMAIL_NOT_FOUND")
                if u and u.get("exceeded"):
                    raise Refused(400, "RESET_PASSWORD_EXCEED_LIMIT")
                if u and not u["disabled"] and project == PROJECT:
                    self.sent.append({"email": u["email"], "locale": headers.get("X-Firebase-Locale"), "used": False})
                return {"email": email}
            case "accounts:signUp":
                if self.config.get("client", {}).get("permissions", {}).get("disabledUserSignup"):
                    raise Refused(400, "ADMIN_ONLY_OPERATION")
                if u:
                    raise Refused(400, "EMAIL_EXISTS")
                uid = secrets.token_hex(14)
                self.users[project][uid] = {"localId": uid, "email": email.lower(), "password": body.get("password"),
                                            "disabled": False, "validSince": self.since(None)}
                return {"localId": uid, "email": email.lower(), "idToken": secrets.token_urlsafe(32)}
        raise Refused(400, f"no such call {call}")

    def google(self) -> Google:
        """api/identity.py's Google with this stand-in in its place, on our project."""
        return Google(PROJECT, KEY, self.url, urlsplit(self.url).netloc)

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


if __name__ == "__main__":
    identity = Identity(port=int(sys.argv[1]))
    print(f"stand-in Google log-in service on {identity.url}", flush=True)
    threading.Event().wait()
