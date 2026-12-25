"""Turn exceptions.yaml into Trivy's ignore list. Refuses an entry with no owner, no reason or a past end date."""

import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import yaml

FILE = Path(__file__).parent / "exceptions.yaml"


def problems(rows: list[dict], today: date) -> list[str]:
    bad = []
    for r in rows:
        name = r.get("id", "an entry with no id")
        if not re.fullmatch(r"(CVE-\d{4}-\d{4,}|GHSA(-\w{4}){3})", str(r.get("id", ""))):
            bad.append(f"{name}: the id must be one CVE or GHSA number")
        if not r.get("owner") or not r.get("reason"):
            bad.append(f"{name}: needs an owner and a reason")
        ends = r.get("ends")
        if type(ends) is not date:
            bad.append(f"{name}: needs an end date")
        elif ends < today:
            bad.append(f"{name}: ended on {ends}")
        elif ends > today + timedelta(days=90):
            bad.append(f"{name}: ends more than 90 days away")
    return bad


def ignore_list() -> str:
    """The text Trivy reads. Stops the run if any entry is bad."""
    rows = yaml.safe_load(FILE.read_text(encoding="utf-8")) or []
    if bad := problems(rows, datetime.now(UTC).date()):
        sys.exit("\n".join(f"EXCEPTION {b}" for b in bad))
    return "".join(f"{r['id']}\n" for r in rows)


if __name__ == "__main__":
    ignore_list()
    print("every exception has an owner and is still in date")
