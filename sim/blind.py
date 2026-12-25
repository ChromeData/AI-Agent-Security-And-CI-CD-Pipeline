"""Blind mode. The PC picks the fault, the minute and whether there's a fault at all, and seals it first.

The seal is a fingerprint of the hidden plan. It's printed before anything happens, and the plan is only shown
after the engineer writes a cause, so anyone can check that the answer wasn't changed.
"""

import hashlib
import json
import secrets
import subprocess
import sys
import time

from . import faults, lab
from .events import Log
from .traffic import Hospital

STATE = lab.LAB / "blind.json"


def seal(plan: dict, salt: str) -> str:
    return hashlib.sha256((json.dumps(plan, sort_keys=True) + salt).encode()).hexdigest()


def make_plan(low: int, high: int) -> dict:
    pick = secrets.SystemRandom()
    fault = None if pick.random() < 0.2 else pick.choice(faults.ALL).id
    return {"fault": fault, "after_seconds": pick.randint(low, high)}


def start(low: int, high: int, rate: float):
    STATE.unlink(missing_ok=True)
    flags = (
        subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    )
    subprocess.Popen([sys.executable, "-m", "sim", "director", str(low), str(high), str(rate)], cwd=lab.ROOT,
                     creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    for _ in range(300):
        if STATE.exists():
            return json.loads(STATE.read_text())
        time.sleep(0.2)
    raise RuntimeError("the director did not start")


def director(low: int, high: int, rate: float, longest=4 * 3600):
    """Runs in the background. The plan lives only in this process until the cause is written."""
    faults.build_bad_release()
    plan, salt = make_plan(low, high), secrets.token_hex(32)
    log = Log("blind")
    s = {"seal": seal(plan, salt), "run": str(log.dir), "started": time.time()}
    STATE.write_text(json.dumps(s), encoding="utf-8")
    log.write("director", "run.sealed", seal=s["seal"])
    h = Hospital(log, longest, rate)
    h.start()
    answer = log.dir / "cause.json"
    injected, paged, end = None, None, time.time() + longest
    try:
        while time.time() < end and not answer.exists():
            now = time.time()
            if injected is None and now - s["started"] > plan["after_seconds"]:
                injected = now
                if plan["fault"]:
                    faults.BY_ID[plan["fault"]].inject()
            firing = lab.alerts()
            if firing and paged is None:
                paged = now
                log.write("alert", "alert.fired", alerts=firing)
            time.sleep(1)
        t = injected - h.t0 if injected else None
        out = {"plan": plan, "salt": salt, "injected_at": injected, "paged_at": paged, "answered_at": time.time(),
               "impact": h.summary(t) if t else h.summary()}  # fmt: skip
        (log.dir / "reveal.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        log.write("director", "run.revealed", plan=plan)
    finally:
        h.finish(wait=False)


def cause(text: str, fault: str):
    s = json.loads(STATE.read_text())
    from pathlib import Path

    run = Path(s["run"])
    f = run / "cause.json"
    if f.exists():
        raise SystemExit("a cause is already written for this run")
    f.write_text(json.dumps({"text": text, "class": fault, "at": time.time()}), encoding="utf-8")


def reveal() -> dict:
    from pathlib import Path

    s = json.loads(STATE.read_text())
    run = Path(s["run"])
    if not (run / "cause.json").exists():
        raise SystemExit('write your cause first: python -m sim cause "..." --class F04 (or none)')
    for _ in range(60):
        if (run / "reveal.json").exists():
            break
        time.sleep(0.5)
    r, c = json.loads((run / "reveal.json").read_text()), json.loads((run / "cause.json").read_text())
    truth = r["plan"]["fault"]
    said = None if c["class"].lower() == "none" else c["class"].upper()
    since = r["injected_at"]
    return {
        "seal_matches": seal(r["plan"], r["salt"]) == s["seal"], "you_said": said, "it_was": truth, "correct": said == truth,
        "what_happened": faults.BY_ID[truth].cause if truth else "nothing was broken",
        "right_fix": faults.BY_ID[truth].fix if truth else "leave it alone",
        "seconds_until_alert": round(r["paged_at"] - since) if since and r["paged_at"] and truth else None,
        "seconds_until_cause": round(c["at"] - since) if since and truth else None, "impact": r["impact"],
    }  # fmt: skip
