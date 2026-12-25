"""The Terraform plan rules, run the way the pipeline runs them."""

import json
import subprocess
import sys

import pytest

from ci.plan_check import ROOT, verdict

PLANS = ROOT / "ci" / "samples" / "plans"
BAD = {"bad-open-port": "open to the internet", "bad-public-bucket": "block_public_policy is off",
       "bad-admin": "every action", "bad-rename": "would delete something protected"}  # fmt: skip


def test_a_safe_plan_passes():
    assert verdict(PLANS / "good.json") == {"deny": [], "warn": []}


@pytest.mark.parametrize("name", BAD)
def test_each_bad_plan_is_refused_for_the_right_reason(name):
    deny = verdict(PLANS / f"{name}.json")["deny"]
    assert len(deny) == 1 and BAD[name] in deny[0]


def test_every_sample_is_used():
    assert {p.stem for p in PLANS.glob("*.json")} == {"good", *BAD}


@pytest.mark.parametrize("text", ["{}", "not json", json.dumps({"resource_changes": None})])
def test_a_broken_plan_file_is_refused(tmp_path, text):
    (tmp_path / "plan.json").write_text(text)
    r = subprocess.run(
        [sys.executable, "-m", "ci.plan_check", str(tmp_path / "plan.json")], cwd=ROOT, check=False
    )
    assert r.returncode != 0


def test_state_and_provider_are_locked_down():
    text = (ROOT / "terraform/main/versions.tf").read_text()
    assert "use_lockfile = true" in text and "dynamodb" not in text
    for part in ("bootstrap", "main"):
        lock = (ROOT / "terraform" / part / ".terraform.lock.hcl").read_text()
        assert 'version     = "6.75.0"' in lock
