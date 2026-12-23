"""The API as the app's page reaches it: over HTTP, with the session cookie once logged in and the page's own origin on
every request."""
import http.client
import json


class Client:
    def __init__(self, port: int, cookie: str | None = None, origin: str | None = None, name: str = "estim_session",
                 headers: dict | None = None):
        """A client of the server on port, sending its session cookie under name and headers with every request."""
        self.port, self.cookie, self.name, self.headers = port, cookie, name, headers or {}
        self.origin = origin or f"http://127.0.0.1:{port}"

    def raw(self, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
        """(status, headers, body) of one request."""
        h = {"Origin": self.origin, **self.headers, **({"Cookie": f"{self.name}={self.cookie}"} if self.cookie else {}),
             **(headers or {})}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request(method, path, body, {k: v for k, v in h.items() if v is not None})
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, r.headers, data

    def __call__(self, method: str, path: str, body=None, headers: dict | None = None):
        return self.raw(method, path, None if body is None else json.dumps(body).encode(), headers)

    def take(self, status: int, headers) -> None:
        """Keep the session cookie a 200 sets."""
        if status == 200 and (set_cookie := headers.get("Set-Cookie", "")).startswith(f"{self.name}="):
            self.cookie = set_cookie.split(";")[0].split("=", 1)[1]

    def login(self, email: str, password: str) -> int:
        """Log in as the page does. The reply names the session, which each request then names too."""
        status, headers, body = self("POST", "/api/login", {"email": email, "password": password})
        self.take(status, headers)
        if status == 200:
            self.headers["X-Estim-Session"] = json.loads(body)["session"]
        return status
