"""Fresh Python processes do not inherit pytest's network guard. Check each URL before DNS, including redirects."""
import runpy
import sys
from pathlib import Path
from urllib.parse import urlsplit


def loopback(event: str, args: tuple):
    if event == "urllib.Request":
        host = urlsplit(args[0]).hostname
    elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        host = args[0]
    elif event == "socket.connect" and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if host not in ("127.0.0.1", "::1"):
        raise AssertionError("a replica asked the network")


if __name__ == "__main__":
    sys.addaudithook(loopback)
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "api/serve.py"), run_name="__main__")
