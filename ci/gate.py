"""The one required check. Every job must pass, and a skipped job is only fine if the change didn't need it."""

import json
import os
import sys

# Which area each job belongs to. "always" jobs may never be skipped.
JOBS = {
    "changes": "always",
    "secrets": "always",
    "lint": "python",
    "tests": "python",
    "attacks": "python",
    "image": "image",
    "terraform": "terraform",
    "cloud-plan": "cloud",
    "go": "go",
    "workflows": "workflows",
    "codeql": "public",
}


def problems(needs: dict, public: bool, cloud: bool = True) -> list[str]:
    bad = [f"{j} is missing from the gate" for j in JOBS if j not in needs]
    bad += [f"{j} is not known to the gate" for j in needs if j not in JOBS]
    areas = needs.get("changes", {}).get("outputs") or {}
    for job, area in JOBS.items():
        result = needs.get(job, {}).get("result")
        if area == "always":
            wanted = True
        elif area == "public":
            wanted = public
        elif area == "cloud":
            wanted = cloud and areas.get("terraform") != "false"
        else:
            wanted = areas.get(area) != "false"  # no answer counts as wanted
        if result == "success" or result is None:
            continue
        if result == "skipped" and not wanted:
            continue
        bad.append(f"{job} ended as {result}")
    return bad


def main():
    bad = problems(
        json.loads(os.environ["NEEDS"]), os.environ.get("PUBLIC") == "true", os.environ.get("CLOUD") == "true"
    )
    print("\n".join(f"FAIL {b}" for b in bad) or "every needed job passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
