"""The AI part. Reads the broken build's log and writes one patch file. It has no token and one address to call."""

import json
import urllib.request
from pathlib import Path

ASK = "Suggest a fix for this broken build. Answer with a unified diff only, or nothing.\n\n"


def main():
    # The log is a stranger's text. Nothing here trusts it, and nothing here could act on it anyway.
    log = Path("/in/log.txt").read_text(encoding="utf-8", errors="replace")[-100_000:]
    body = {"model": "triage", "stream": False, "messages": [{"role": "user", "content": ASK + log}]}
    req = urllib.request.Request("http://model:8000/api/chat", json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=300) as r:
        answer = json.load(r)["message"]["content"]
    Path("/out/fix.patch").write_text(answer, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
