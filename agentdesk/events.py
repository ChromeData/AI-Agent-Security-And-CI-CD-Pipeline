"""One log line format for every service, joined by trace_id.

Logs carry ids, decisions and hashes. Ticket text, tokens and personal details never go in.
"""

import json
import os
import sys
import threading
from datetime import UTC, datetime

FORBIDDEN = {"text", "token", "phone", "secret", "password", "prompt", "body"}
_lock = threading.Lock()
sink: list[dict] | None = None  # tests set this to a list to read events back


def emit(service: str, event: str, trace_id: str = "", severity: str = "info", **fields) -> dict:
    leaked = FORBIDDEN & fields.keys()
    if leaked:
        raise ValueError(f"refusing to log sensitive fields: {sorted(leaked)}")
    row = {
        "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "service": service,
        "event": event,
        "trace_id": trace_id,
        "severity": severity,
        "release": os.getenv("RELEASE", "dev"),
        **{k: v for k, v in fields.items() if v is not None},
    }
    if sink is not None:
        sink.append(row)
        return row
    with _lock:
        print(json.dumps(row, separators=(",", ":")), file=sys.stdout, flush=True)
    return row
