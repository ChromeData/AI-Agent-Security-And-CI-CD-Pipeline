"""A rehearsed outage: normal traffic, one known fault, wait for the alert, apply the fix, prove it recovered."""

import json
import time

from . import faults, lab
from .events import Log
from .traffic import Hospital


def drill(fid: str, warm=20, detect=75, recover=75, rate=3) -> dict:
    f, log = faults.BY_ID[fid], Log(fid)
    if fid == "F12":
        faults.build_bad_release()
    if not lab.ready(60):
        return {"fault": fid, "name": f.name, "passed": False, "why": "the lab was not healthy to start with"}
    quiet = time.time() + 90
    while lab.alerts() and time.time() < quiet:
        time.sleep(2)
    h = Hospital(log, 10_000, rate)
    h.start()
    out = {"fault": fid, "name": f.name, "passed": False}
    try:
        time.sleep(warm)
        out["before"] = h.summary()
        early = lab.alerts()
        t1 = time.time() - h.t0
        log.write("fault", "fault.injected", fault=fid)
        f.inject()
        alert, took = faults.wait_for_alert(f.alerts, detect)
        out |= {
            "alert": alert,
            "seconds_to_alert": round(took),
            "alerts_before_fault": early,
            "all_alerts": lab.alerts(),
        }
        log.write("alert", "alert.fired" if alert else "alert.missed", alert=alert)
        t2 = time.time() - h.t0
        out["during"] = h.summary(t1, t2)
        f.repair()
        log.write("engineer", "fix.applied", fault=fid)
        out["recovered"] = back = lab.ready(recover)
        t3 = time.time() - h.t0
        out["seconds_to_recover"] = round(t3 - t2)
        done = dict(h.changes)
        time.sleep(15)
        out["after"] = after = h.summary(t3 + 1)
        writes = h.changes["done"] > done["done"] and h.changes["failed"] == done["failed"]
        good = after["tickets"] > 10 and after["right"] / after["tickets"] >= 0.95
        out["changes"] = h.changes
        out["passed"] = bool(alert and back and good and writes and not early)
        log.write("checker", "check.passed" if out["passed"] else "check.failed")
    finally:
        h.finish(wait=False)
        if not out["passed"]:
            faults.clear_all()
        (log.dir / "scorecard.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out
