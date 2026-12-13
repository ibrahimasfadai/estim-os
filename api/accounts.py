"""The firm's accounts, the links that set a password and the sessions a log-in starts, in estim.db beside changes and
pins. A password is kept only as its scrypt hash, and a link or a session only as the sha256 of its token, so the
database holds nothing a person could log in with. See api/README.md."""
import hashlib
import hmac
import ipaddress
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

LINK_TTL = 24 * 3600
SESSION_TTL = 14 * 24 * 3600
MIN_PASSWORD = 12
MAX_EMAIL = 254
# wrong passwords for one email from one address, and from one address, within WINDOW before a try is refused unchecked
TRIES, TRIES_FROM, WINDOW = 5, 20, 15 * 60
SCRYPT = {"n": 1 << 14, "r": 8, "p": 1}
SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (email TEXT PRIMARY KEY, name TEXT NOT NULL, password TEXT);
CREATE TABLE IF NOT EXISTS links (token TEXT PRIMARY KEY, email TEXT NOT NULL, until INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, email TEXT NOT NULL, until INTEGER NOT NULL);
"""


class Throttled(Exception):
    pass


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hashed(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${h.hex()}"


def matches(password: str, stored: str) -> bool:
    _, n, r, p, salt, h = stored.split("$")
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    return hmac.compare_digest(got, bytes.fromhex(h))


# checked in place of a password for an email with none, so a wrong email takes as long as a wrong password
NOBODY = hashed(secrets.token_urlsafe())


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


class Accounts:
    def __init__(self, db: Path):
        self.db = db
        self.lock = threading.Lock()
        self.failed: dict[tuple[str, ...], list[float]] = {}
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

    def add(self, email: str, name: str) -> str:
        """Make the account, or keep it under this name, and return the token of a new link that sets its password once
        within LINK_TTL. Its earlier links stop working; its password works until the link sets another."""
        email, name = email.strip().lower(), name.strip()
        if "@" not in email or any(ch.isspace() for ch in email) or len(email) > MAX_EMAIL or not name:
            raise ValueError("an account is an email address and a name")
        token = secrets.token_urlsafe(32)
        with self.tx() as c:
            c.execute("INSERT INTO accounts (email, name) VALUES (?, ?) ON CONFLICT (email) DO UPDATE SET name = ?",
                      (email, name, name))
            c.execute("DELETE FROM links WHERE email = ?", (email,))
            c.execute("INSERT INTO links VALUES (?, ?, ?)", (digest(token), email, int(time.time()) + LINK_TTL))
        return token

    def remove(self, email: str) -> bool:
        """Delete the account, its links and its sessions. False when there is no such account."""
        email = email.strip().lower()
        with self.tx() as c:
            c.execute("DELETE FROM sessions WHERE email = ?", (email,))
            c.execute("DELETE FROM links WHERE email = ?", (email,))
            return c.execute("DELETE FROM accounts WHERE email = ?", (email,)).rowcount == 1

    def set_password(self, token: str, password: str) -> tuple[str, dict] | None:
        """Spend the link and give its account this password: every session of the person ends and a new one starts.
        Returns the new session's token and the person, or None when the link is unknown, spent or past its time.
        Raises ValueError for a password shorter than MIN_PASSWORD, and the link stays good. No password is hashed for a
        link that is not good, so an open route spends no time or memory on a made-up one."""
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"a password has at least {MIN_PASSWORD} characters")
        with self.tx() as c:
            row = c.execute("SELECT email FROM links WHERE token = ? AND until > ?", (digest(token), time.time()))
            email = (row.fetchone() or [None])[0]
        if email is None:
            return None
        stored = hashed(password)
        with self.tx() as c:                                # of requests sent at once with one link, one spends it
            if c.execute("DELETE FROM links WHERE token = ? AND until > ?", (digest(token), time.time())).rowcount != 1:
                return None
            c.execute("UPDATE accounts SET password = ? WHERE email = ?", (stored, email))
            c.execute("DELETE FROM sessions WHERE email = ?", (email,))
            return self.start(c, email)

    def login(self, email: str, password: str, addr: str) -> tuple[str, dict] | None:
        """A new session's token and the person when the password is the account's. None for a wrong email or a wrong
        password alike, in the same time. Raises Throttled, with no password checked, when the email has had TRIES
        wrong passwords from this address within WINDOW, or the address TRIES_FROM for any email, the address as
        counted says; so someone else's wrong tries from another address never stop the email's owner. A try counts
        as wrong until it is found right, so tries sent at once are not all checked. Raises ValueError for an email
        over MAX_EMAIL characters. Only the tries of the last WINDOW are held, so what is held is bounded by the tries
        the limits let through."""
        email, addr = email.strip().lower(), counted(addr)
        if len(email) > MAX_EMAIL:
            raise ValueError(f"an email has at most {MAX_EMAIL} characters")
        keys = {("email", email, addr): TRIES, ("addr", addr): TRIES_FROM}
        with self.lock:
            now = time.monotonic()
            self.failed = {k: kept for k, ts in self.failed.items() if (kept := [t for t in ts if t > now - WINDOW])}
            if any(len(self.failed.get(k, [])) >= most for k, most in keys.items()):
                raise Throttled
            for k in keys:
                self.failed.setdefault(k, []).append(now)
        with self.tx() as c:
            row = c.execute("SELECT password FROM accounts WHERE email = ?", (email,)).fetchone()
        stored = row[0] if row and row[0] else None
        if not (matches(password, stored or NOBODY) and stored):
            return None
        with self.lock:
            self.failed.pop(("email", email, addr), None)
            if now in (tries := self.failed.get(("addr", addr), [])):
                tries.remove(now)
        with self.tx() as c:
            c.execute("DELETE FROM sessions WHERE until <= ?", (time.time(),))
            return self.start(c, email)

    def start(self, c: sqlite3.Connection, email: str) -> tuple[str, dict]:
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions VALUES (?, ?, ?)", (digest(token), email, int(time.time()) + SESSION_TTL))
        name = c.execute("SELECT name FROM accounts WHERE email = ?", (email,)).fetchone()[0]
        return token, {"email": email, "name": name}

    def session(self, token: str | None) -> dict | None:
        """The person whose session the token is, or None when it is no session or one past its end."""
        if not token:
            return None
        with self.tx() as c:
            row = c.execute("SELECT a.email, a.name FROM sessions s JOIN accounts a ON a.email = s.email "
                            "WHERE s.token = ? AND s.until > ?", (digest(token), time.time())).fetchone()
        return {"email": row[0], "name": row[1]} if row else None

    def end(self, token: str | None) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM sessions WHERE token = ?", (digest(token or ""),))

    def names(self) -> dict[str, str]:
        with self.tx() as c:
            return dict(c.execute("SELECT email, name FROM accounts").fetchall())
