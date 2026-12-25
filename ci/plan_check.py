"""Check a Terraform plan against policy/plan: python -m ci.plan_check plan.json

Make the file with: terraform show -json plan.tfplan > plan.json
"""

import json
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPA = ROOT / ".lab" / "bin" / ("opa.exe" if platform.system() == "Windows" else "opa")


def verdict(plan: Path) -> dict:
    r = subprocess.run(
        [OPA, "eval", "--format=raw", "--strict-builtin-errors", "-d", ROOT / "policy/plan/plan.rego", "-i", plan,
         '{"deny": sort(data.plan.deny), "warn": sort(data.plan.warn)}'],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    if r.returncode != 0 or not r.stdout.strip():
        sys.exit(f"the rules could not run, so the plan is refused\n{r.stderr}")
    return json.loads(r.stdout)


def main():
    v = verdict(Path(sys.argv[1]))
    print("\n".join([f"DENY {d}" for d in v["deny"]] + [f"LOOK {w}" for w in v["warn"]]) or "plan allowed")
    sys.exit(1 if v["deny"] else 0)


if __name__ == "__main__":
    main()
