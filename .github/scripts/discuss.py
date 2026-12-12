"""The two plain steps of .github/workflows/discuss.yml, around Claude's answer.

thread: writes .discussion/thread.md, the issue and its comments, keeping only what the owner and the two bots wrote.
attack: sends that thread and Claude's answer to the second opinion through the AI gateway (ai_gateway/README.md) and
writes .discussion/attack.md. The second opinion sees no code, on purpose: it judges the answer, not the repository."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(".discussion")
ASK = """I want a second opinion from someone who has not seen the work. Below is a discussion from a project's issue \
tracker, and after it the answer a colleague gave after reading the code. You have not seen the code, and that is on \
purpose.

Attack the answer. Name the input, the case or the constraint that breaks it. Say what you would cut. Say what the \
owner should ask before deciding. Do not restate the answer and do not agree to be polite; where a part holds, say so \
in one line.

Answer briefly. Lead with what you would do. Label what is a guess."""


def thread(issue: dict, comments: list[dict], authors: set[str]) -> str:
    """The issue and its comments as one text, without anything written by someone outside authors."""
    if issue["user"]["login"] not in authors:
        raise SystemExit("the issue was not opened by the owner")
    said = [f"# {issue['title']}\n\n{issue.get('body') or ''}"]
    said += [f"## {c['user']['login']}, {c['created_at']}\n\n{c['body']}" for c in comments
             if c["user"]["login"] in authors]
    return "\n\n".join(said) + "\n"


def attack(told: str, answer: str, url: str, token: str, model: str, run: str, patience: float = 3600) -> str:
    """One request through the AI gateway. Its plain 429 with Retry-After means requests under way hold the room: wait
    that long and ask again, for up to `patience` seconds in all. Its refusal and every other failure end the step with
    its own text."""
    body = {"contents": [{"role": "user", "parts": [{"text": f"{ASK}\n\nTHE DISCUSSION\n\n{told}\n\nTHE ANSWER\n\n"
                                                           f"{answer}"}]}],
            "generationConfig": {"maxOutputTokens": 32768, "thinkingConfig": {"thinkingLevel": "high"}}}
    req = urllib.request.Request(f"{url.rstrip('/')}/generate/{model}", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                          "X-Run": run, "X-Step": "second-opinion"})
    waited = 0.0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                out = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            said = e.read().decode(errors="ignore").replace(token, "***")[:400]
            wait = e.headers.get("Retry-After") or ""
            if e.code != 429 or e.headers.get("X-AI-Gateway") or not wait.isdigit() or waited + int(wait) > patience:
                raise SystemExit(f"HTTP {e.code}: {said}") from None
            time.sleep(int(wait))
            waited += int(wait)
    parts = ((out.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text") or "" for p in parts if not p.get("thought")).strip()
    if not text:
        raise SystemExit("the second opinion gave no text")
    return f"{text}\n\n*{model}, thinking high. It saw this thread and the answer above, and no code.*\n"


def gh(path: str) -> list | dict:
    out = subprocess.run(["gh", "api", "--paginate", path], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def main(step: str) -> None:
    repo, number = os.environ["GITHUB_REPOSITORY"], os.environ["ISSUE"]
    if step == "thread":
        authors = {os.environ["OWNER"], "claude[bot]", os.environ.get("SECOND") or "claude[bot]"}
        HERE.mkdir(exist_ok=True)
        (HERE / "thread.md").write_text(thread(gh(f"repos/{repo}/issues/{number}"),  # pyright: ignore[reportArgumentType]
                                               gh(f"repos/{repo}/issues/{number}/comments"), authors))  # pyright: ignore[reportArgumentType]
    elif step == "attack":
        answer = HERE / "answer.md"
        if not answer.is_file():
            raise SystemExit("Claude wrote no .discussion/answer.md, so there is nothing to attack")
        env = os.environ
        (HERE / "attack.md").write_text(attack((HERE / "thread.md").read_text(), answer.read_text(),
                                               env["AI_GATEWAY_URL"], env["AI_GATEWAY_TOKEN"], env["MODEL"],
                                               f"discuss/{number}"))
    else:
        raise SystemExit(f"no step {step}")


if __name__ == "__main__":
    main(sys.argv[1])
