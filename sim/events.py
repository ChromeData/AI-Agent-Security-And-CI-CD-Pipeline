"""One run, one log. Each line holds the fingerprint of the line before, so an edited log shows."""

import hashlib
import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from .lab import LAB


class Log:
    def __init__(self, name: str):
        self.dir = LAB / "runs" / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{name}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path, self.prev, self.lock, self.t0 = (
            self.dir / "events.jsonl",
            "",
            threading.Lock(),
            time.time(),
        )

    def write(self, src: str, kind: str, **data):
        with self.lock:
            row = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "t": round(time.time() - self.t0, 1),
                   "src": src, "kind": kind, "data": data, "prev": self.prev}  # fmt: skip
            line = json.dumps(row, separators=(",", ":"))
            self.prev = hashlib.sha256(line.encode()).hexdigest()
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")


def intact(path: Path) -> bool:
    prev = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if json.loads(line)["prev"] != prev:
            return False
        prev = hashlib.sha256(line.encode()).hexdigest()
    return True
