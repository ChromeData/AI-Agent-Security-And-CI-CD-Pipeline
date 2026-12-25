"""Rules every workflow in this repo must keep."""

import re

import pytest
import yaml

from ci.gate import JOBS
from ci.pins import ROOT, values

FOLDER = ROOT / ".github" / "workflows"
FLOWS = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in FOLDER.glob("*.yml")}
RISKY = ("pull_request_target", "issue_comment", "issues")


def on(doc):
    return doc[True]  # YAML reads the word "on" as true


def problems(doc) -> list[str]:
    bad = [
        f"runs on {t}" for t in RISKY if t in (on(doc) if isinstance(on(doc), (dict, list)) else [on(doc)])
    ]
    if doc.get("permissions") not in ({}, {"contents": "read"}):
        bad.append("too many rights at the top")
    for name, job in doc["jobs"].items():
        if "uses" not in job and "timeout-minutes" not in job:
            bad.append(f"{name} has no time limit")
        if "continue-on-error" in str(job):
            bad.append(f"{name} hides failures")
        for step in job.get("steps", []):
            if (
                "actions/checkout@" in step.get("uses", "")
                and (step.get("with") or {}).get("persist-credentials") is not False
            ):
                bad.append(f"{name} leaves a token on disk")
            if "${{" in step.get("run", ""):
                bad.append(f"{name} puts outside text in a command")
    return bad


@pytest.mark.parametrize("name", FLOWS)
def test_workflow_is_safe(name):
    assert problems(FLOWS[name]) == []


def test_the_planted_bad_workflow_is_refused():
    bad = problems(yaml.safe_load((ROOT / "ci/samples/bad-workflow/risky.yml").read_text()))
    for word in ("pull_request_target", "too many rights", "no time limit", "token on disk", "outside text"):
        assert any(word in b for b in bad), word


def test_the_gate_waits_for_every_job():
    jobs = FLOWS["check.yml"]["jobs"]
    assert set(jobs["gate"]["needs"]) == set(jobs) - {"gate"} == set(JOBS)
    assert jobs["gate"]["if"] == "always()"


def test_every_test_file_runs_once():
    parts = [m["files"] for m in FLOWS["check.yml"]["jobs"]["tests"]["strategy"]["matrix"]["include"]]
    named = {f for p in parts[:-1] for f in p.split()}
    assert parts[-1].split() == ["tests", *[f"--ignore={f}" for f in sorted(named, reverse=True)]]


def test_releases_and_triage_are_off_unless_switched_on():
    for name in ("checked", "build", "release"):
        rule = FLOWS["release.yml"]["jobs"][name]["if"]
        assert "vars.RELEASES_ON == 'true'" in rule and "refs/heads/main" in rule and "||" not in rule
    assert list(on(FLOWS["release.yml"])) == ["push"] and on(FLOWS["release.yml"])["push"] == {
        "branches": ["main"]
    }
    assert "vars.TRIAGE_ON == 'true'" in FLOWS["ci-triage.yml"]["jobs"]["collect"]["if"]
    assert "vars.RELEASES_ON == 'true'" in FLOWS["app-pipeline.yml"]["jobs"]["release"]["if"]


@pytest.mark.parametrize("name", ["release.yml", "app-pipeline.yml"])
def test_a_release_restores_no_cache(name):
    text = (FOLDER / name).read_text()
    assert "actions/cache" not in text and "cache-from" not in text
    for step in values(FLOWS[name], "steps"):
        for s in step:
            if "setup-uv" in s.get("uses", ""):
                assert s["with"]["enable-cache"] is False
            if "setup-go" in s.get("uses", ""):
                assert s["with"]["cache"] is False


def test_only_the_publishing_job_can_write_and_it_runs_no_repo_code():
    for name in ("release.yml", "app-pipeline.yml"):
        jobs = FLOWS[name]["jobs"]
        writers = [j for j, v in jobs.items() if "write" in str(v.get("permissions"))]
        assert writers == ["release"] and "actions/checkout" not in str(jobs["release"])


def test_an_app_can_not_switch_a_check_off():
    doc = FLOWS["app-pipeline.yml"]
    assert set(on(doc)["workflow_call"]["inputs"]) == {"name", "version", "folder"}
    check = doc["jobs"]["check"]
    assert "if" not in check and doc["jobs"]["release"]["needs"] == "check"
    assert [s for s in check["steps"] if "if" in s] == []
    names = [s.get("name") for s in check["steps"]]
    assert {"Secret scan", "Tests", "Image scan"} <= set(names)
    scan = next(s["run"] for s in check["steps"] if s.get("name") == "Secret scan")
    assert "--ignore-gitleaks-allow" in scan and "--gitleaks-ignore-path /none" in scan


def test_the_ai_job_has_no_rights():
    jobs = FLOWS["ci-triage.yml"]["jobs"]
    assert jobs["suggest"]["permissions"] == {} and "token" not in str(jobs["suggest"]).lower()
    steps = [s.get("run", "") for s in jobs["propose"]["steps"]]
    check = next(i for i, s in enumerate(steps) if "ci.patch_check" in s)
    assert check < next(i for i, s in enumerate(steps) if "git apply" in s) and "pipefail" in steps[check]


def test_the_cloud_and_the_cluster_trust_the_real_release_file():
    """A renamed workflow must break this test, not the first release."""
    admission = (ROOT / "policy/admission/images.yaml").read_text()
    path = re.search(
        r"subject: https://github\.com/(\S+?)/(\.github/workflows/\S+)@refs/heads/main\n", admission
    )
    assert (ROOT / path[2]).exists()
    variables = (ROOT / "terraform/main/variables.tf").read_text()
    assert f'"{path[1]}"' in variables and path[2] in (ROOT / "terraform/main/github.tf").read_text()
    assert FLOWS["release.yml"]["env"]["IMAGE"] == f"ghcr.io/{path[1].lower()}"


def test_only_two_jobs_can_sign_in_to_aws_and_no_aws_key_is_stored():
    found = {
        (name, job)
        for name, doc in FLOWS.items()
        for job, v in doc["jobs"].items()
        if "configure-aws-credentials@" in str(v.get("steps"))
    }
    assert found == {("check.yml", "cloud-plan"), ("release.yml", "release")}
    assert not any("aws-secret-access-key" in p.read_text(encoding="utf-8") for p in FOLDER.glob("*.yml"))


def test_a_copied_repo_never_reaches_the_cloud_job():
    jobs = FLOWS["check.yml"]["jobs"]
    rule = jobs["cloud-plan"]["if"]
    gate = jobs["gate"]["steps"][-1]["env"]["CLOUD"]
    for part in ("vars.AWS_ON == 'true'", "head.repo.full_name == github.repository", "dependabot[bot]"):
        assert part in rule and part in gate
    assert "||" not in rule and jobs["cloud-plan"]["permissions"] == {"contents": "read", "id-token": "write"}
