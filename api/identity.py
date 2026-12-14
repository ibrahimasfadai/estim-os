"""Who may use the app, and the sessions a log-in starts. The accounts are in Google's log-in service, Firebase
Authentication (Identity Platform in Google Cloud), where the owner adds, blocks and removes people in Google's console.
The server asks it, with the project's web API key, whether an email and password are right and to send the email that
sets a password; and, as the machine's own identity, whether an account is still there and not blocked. A session is
this server's own: estim.db keeps only the sha256 of its token, no password and no token of Google's. See Accounts in
api/README.md."""
import hashlib
import ipaddress
import json
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

SESSION_TTL = 14 * 24 * 3600
# a session is confirmed by Google at most RECHECK seconds before a request; while Google cannot be reached it goes on
# until GRACE seconds after Google last confirmed it
RECHECK, GRACE = 60, 3600
MIN_PASSWORD = 8
MAX_EMAIL = 254
# wrong passwords for one email from one address, and from one address, within WINDOW before a try is refused unasked
TRIES, TRIES_FROM, WINDOW = 5, 20, 15 * 60
# the same for asking Google for the email that sets a password, each asking counted
RESETS, RESETS_FROM = 3, 10
TIMEOUT = 10
SCHEMA = """
CREATE TABLE IF NOT EXISTS logins (token TEXT PRIMARY KEY, uid TEXT NOT NULL, email TEXT NOT NULL,
                                   since INTEGER NOT NULL, until INTEGER NOT NULL, checked INTEGER NOT NULL);
"""
# Google's answers to a wrong email or password, with email enumeration protection on and without it
WRONG = {"INVALID_LOGIN_CREDENTIALS", "EMAIL_NOT_FOUND", "INVALID_PASSWORD"}
SETTINGS = ("GOOGLE_CLOUD_PROJECT", "IDENTITY_API_KEY")


class Unreachable(Exception):
    """Google did not answer, or answered that it could not."""


class Said(Exception):
    """Google answered no for a reason other than a wrong email or password; the message names it."""


class Throttled(Exception):
    pass


class Blocked(Exception):
    pass


@dataclass(frozen=True)
class Google:
    project: str
    key: str
    url: str = "https://identitytoolkit.googleapis.com"
    metadata: str = "metadata.google.internal"

    @classmethod
    def from_settings(cls, setting: Callable[[str], str | None]) -> "Google":
        """GOOGLE_CLOUD_PROJECT and IDENTITY_API_KEY; IDENTITY_URL and GCE_METADATA_HOST put a stand-in in Google's
        place. Raises LookupError naming a setting that is missing."""
        if missing := [name for name in SETTINGS if not setting(name)]:
            raise LookupError(" and ".join(missing))
        return cls(setting("GOOGLE_CLOUD_PROJECT") or "", setting("IDENTITY_API_KEY") or "",
                   setting("IDENTITY_URL") or cls.url, setting("GCE_METADATA_HOST") or cls.metadata)

    def ask(self, url: str, body: dict | None = None, headers: dict | None = None) -> dict:
        """Google's JSON answer. Raises Said with the code of its refusal, the first words of its message, or
        Unreachable."""
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(url, data, {"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code >= 500:
                raise Unreachable(f"HTTP {e.code}") from None
            try:
                said = json.load(e)["error"]["message"]
            except (ValueError, KeyError, TypeError):
                said = f"HTTP {e.code}"
            raise Said(str(said).split(" : ")[0]) from None
        except (OSError, ValueError) as e:
            raise Unreachable(str(e)) from None

    def admin(self, path: str, body: dict | None = None) -> dict:
        """A call as the machine's own identity, with the token its metadata server gives."""
        token = self.ask(f"http://{self.metadata}/computeMetadata/v1/instance/service-accounts/default/token",
                         headers={"Metadata-Flavor": "Google"})["access_token"]
        return self.ask(f"{self.url}{path}", body, {"Authorization": f"Bearer {token}"})

    def sign_in(self, email: str, password: str) -> str:
        """The uid of the account whose email and password these are. Google's tokens in the answer are dropped."""
        return self.ask(f"{self.url}/v1/accounts:signInWithPassword?key={quote(self.key)}",
                        {"email": email, "password": password, "returnSecureToken": True})["localId"]

    def send_reset(self, email: str) -> None:
        """Google sends the account's email a link to its page that sets a new password, in Swedish."""
        self.ask(f"{self.url}/v1/accounts:sendOobCode?key={quote(self.key)}",
                 {"requestType": "PASSWORD_RESET", "email": email}, {"X-Firebase-Locale": "sv"})

    def account(self, uid: str) -> dict | None:
        users = self.admin(f"/v1/projects/{self.project}/accounts:lookup", {"localId": [uid]}).get("users") or []
        return next((u for u in users if u.get("localId") == uid), None)

    def unready(self) -> str | None:
        """What the project's config lacks of what deploy/golive.sh sets in it, or None."""
        config = self.admin(f"/admin/v2/projects/{self.project}/config")
        policy = config.get("passwordPolicyConfig") or {}
        least = ((policy.get("passwordPolicyVersions") or [{}])[0].get("customStrengthOptions") or {}).get(
            "minPasswordLength") or 0
        if not ((config.get("client") or {}).get("permissions") or {}).get("disabledUserSignup"):
            return "self sign-up is open, so anyone could make an account"
        if policy.get("passwordPolicyEnforcementState") != "ENFORCE" or not policy.get("forceUpgradeOnSignin") \
                or least < MIN_PASSWORD:
            return f"the password policy does not require {MIN_PASSWORD} characters, also at sign-in"
        return None


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def counted(addr: str) -> str:
    """What the wrong tries from addr are counted under: an IPv6 address by its /64, which one home or mobile line owns
    whole and can take a new address of for every try; an IPv4 address as itself, also when written as IPv6
    (::ffff:a.b.c.d); and anything that is no address as the text it is."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return addr
    if isinstance(ip, ipaddress.IPv4Address):
        return str(ip)
    return str(ip.ipv4_mapped or ipaddress.IPv6Network((ip, 64), strict=False))


class Sessions:
    def __init__(self, db: Path, google: Google):
        self.db, self.google = db, google
        self.lock = threading.Lock()
        self.failed: dict[tuple[str, ...], list[float]] = {}
        self.asked: dict[str, int] = {}    # the digest of each session Google was asked about in the last RECHECK
        with self.tx() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.db, timeout=10)
        try:
            with c:
                yield c
        finally:
            c.close()

    def login(self, email: str, password: str, addr: str) -> tuple[str, dict] | None:
        """A new session's token and the person, when Google says the email and password are right and the account is
        in this project and not blocked. None for a wrong email or password alike. Raises Blocked for a blocked account,
        Said when Google says no for another reason or the project lacks what deploy/golive.sh sets, Unreachable when
        Google does not answer, and Throttled, with Google not asked, when the email has had TRIES wrong passwords from
        this address within WINDOW, or the address TRIES_FROM for any email, the address as counted says; so someone
        else's wrong tries from another address never stop the email's owner. A try counts as wrong until it is found
        right, so tries sent at once are not all asked; one Google gives no verdict on is not counted. Raises ValueError
        for an email over MAX_EMAIL characters. Only the tries of the last WINDOW are held, so what is held is bounded
        by the tries the limits let through."""
        email, addr = email.strip().lower(), counted(addr)
        if len(email) > MAX_EMAIL:
            raise ValueError(f"an email has at most {MAX_EMAIL} characters")
        keys = {("email", email, addr): TRIES, ("addr", addr): TRIES_FROM}
        now = self.tried(keys)
        try:
            account = self.check_in(email, password)
        except (Said, Unreachable):
            self.untry(keys, now)
            raise
        if account is None:
            return None
        self.untry({("addr", addr): TRIES_FROM}, now)
        with self.lock:
            self.failed.pop(("email", email, addr), None)
        token, person = secrets.token_urlsafe(32), {"email": account["email"].lower()}
        with self.tx() as c:
            c.execute("DELETE FROM logins WHERE until <= ?", (time.time(),))
            c.execute("INSERT INTO logins VALUES (?, ?, ?, ?, ?, ?)", (
                digest(token), account["localId"], person["email"], int(account.get("validSince") or 0),
                int(time.time()) + SESSION_TTL, int(time.time())))
        return token, person

    def tried(self, keys: dict) -> float:
        """Counts a try now under each key, and gives its time. Raises Throttled, counting nothing, when a key already
        holds its most within WINDOW."""
        with self.lock:
            now = time.monotonic()
            self.failed = {k: kept for k, ts in self.failed.items() if (kept := [t for t in ts if t > now - WINDOW])}
            if any(len(self.failed.get(k, [])) >= most for k, most in keys.items()):
                raise Throttled
            for k in keys:
                self.failed.setdefault(k, []).append(now)
        return now

    def untry(self, keys: dict, now: float) -> None:
        with self.lock:
            for k in keys:
                if now in (tries := self.failed.get(k, [])):
                    tries.remove(now)

    def check_in(self, email: str, password: str) -> dict | None:
        """The account in this project whose email and password these are, or None."""
        if problem := self.google.unready():
            raise Said(f"Google's log-in is not as deploy/golive.sh sets it: {problem}")
        try:
            uid = self.google.sign_in(email, password)
        except Said as e:
            if str(e) in WRONG:
                return None
            if str(e) == "USER_DISABLED":
                raise Blocked from None
            if str(e) == "TOO_MANY_ATTEMPTS_TRY_LATER":
                raise Throttled from None
            raise
        if not (account := self.google.account(uid)):
            raise Said(f"Google signed in an account that {self.google.project} does not hold: IDENTITY_API_KEY is "
                       "another project's")
        return account    # Google signs no blocked account in: USER_DISABLED above

    def reset(self, email: str, addr: str) -> None:
        """Google sends a link that sets a new password to the email, if it has an account that is not blocked; the
        answer is the same if not, so no one learns which emails have one or which are blocked. Raises ValueError for
        what is no email, Throttled, with Google not asked, when the email was asked for RESETS times from this address
        within WINDOW or the address RESETS_FROM times for any email, so no one floods a mailbox or spends the project's
        emails from one address, and Throttled when Google holds requests back; Said and Unreachable, which are not
        counted."""
        email, addr = email.strip().lower(), counted(addr)
        if "@" not in email or len(email) > MAX_EMAIL:
            raise ValueError("an email address has an @ and at most 254 characters")
        keys = {("reset", email, addr): RESETS, ("reset from", addr): RESETS_FROM}
        now = self.tried(keys)
        try:
            self.google.send_reset(email)
        except Said as e:
            if str(e) in ("EMAIL_NOT_FOUND", "USER_DISABLED"):
                return
            if str(e) == "TOO_MANY_ATTEMPTS_TRY_LATER":
                raise Throttled from None
            self.untry(keys, now)
            raise
        except Unreachable:
            self.untry(keys, now)
            raise

    def session(self, token: str | None) -> dict | None:
        """The person whose session the token is, or None when it is none, past its end, or Google says its account is
        gone, blocked, under another email or given a new password since. Google is asked when it last confirmed the
        session RECHECK seconds ago or more, once in RECHECK: a request while one asks, or after one Google gave no
        answer to, asks again only a RECHECK later, so a Google that hangs holds up one request a minute and not each.
        Only a request that asked ends the session; one that may not ask goes on as the last answer left it. While
        Google cannot be reached, the session holds until the first ask GRACE seconds or more after its last
        confirmation, so a RECHECK more at most, and then ends."""
        if not token:
            return None
        key, now = digest(token), int(time.time())
        with self.tx() as c:
            row = c.execute("SELECT uid, email, since, checked FROM logins WHERE token = ? AND until > ?",
                            (key, now)).fetchone()
        if row is None:
            return None
        uid, email, since, checked = row
        person = {"email": email}
        if now - checked < RECHECK:
            return person
        with self.lock:
            self.asked = {k: t for k, t in self.asked.items() if now - t < RECHECK}
            ask = key not in self.asked
            self.asked[key] = self.asked.get(key, now)
        if not ask:
            return person
        try:
            account = self.google.account(uid)
        except (Said, Unreachable):
            if now - checked < GRACE:
                return person
            account = None
        with self.tx() as c:
            if account and not account.get("disabled") and str(account.get("email", "")).lower() == email \
                    and int(account.get("validSince") or 0) <= since:
                c.execute("UPDATE logins SET checked = ? WHERE token = ?", (now, key))
                return person
            c.execute("DELETE FROM logins WHERE token = ?", (key,))
        return None

    def end(self, token: str | None) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM logins WHERE token = ?", (digest(token or ""),))
