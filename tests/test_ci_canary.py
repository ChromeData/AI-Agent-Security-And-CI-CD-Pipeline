"""Feeds made-up traffic to the real Prometheus and checks what the release would do."""

import re
import subprocess

import pytest
import yaml

from ci.pins import ROOT, values

TEMPLATE = yaml.safe_load((ROOT / "deploy/k8s/base/analysis.yaml").read_text())
METRICS = {m["name"]: m for m in TEMPLATE["spec"]["metrics"]}
PROM = next(
    i
    for i in values(yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8")), "image")
    if i.startswith("prom/")
)


def traffic(job, ok, failed=0, slow=False):
    """Counts per 10 seconds, for 5 minutes. Slow means every answer takes 2.5 to 5 seconds."""
    base = f'job="{job}",route="/run"'
    rows = [
        (f'desk_requests_total{{{base},status="200"}}', ok),
        (f'desk_requests_total{{{base},status="503"}}', failed),
    ]
    n = ok + failed
    rows += [(f'desk_request_seconds_bucket{{{base},le="{le}"}}', n if not slow or le in ("5", "+Inf") else 0) for le in ("0.5", "1", "2.5", "5", "+Inf")]  # fmt: skip
    return [{"series": s, "values": f"0+{step}x30"} for s, step in rows if step or "bucket" in s]


CASES = {
    "healthy": (traffic("agent-stable", 40) + traffic("agent-canary", 10), set()),
    "failing": (traffic("agent-stable", 40) + traffic("agent-canary", 8, 2), {"few-failures"}),
    "slow": (
        traffic("agent-stable", 40) + traffic("agent-canary", 10, slow=True),
        {"not-slower-than-the-old-one"},
    ),
    "too few": (traffic("agent-stable", 40) + traffic("agent-canary", 1), {"enough-tickets"}),
    "no numbers": ([], set(METRICS)),
    "no tickets": (traffic("agent-stable", 40) + traffic("agent-canary", 0), set(METRICS)),
}


def passes(condition, result):
    """The same three pieces Argo Rollouts reads, in Python."""
    assert re.fullmatch(r"len\(result\) == 1 && result\[0\] (>=|<=) [\d.]+", condition)
    return eval(condition.replace("&&", "and"), {"len": len, "result": result})


def ask(tmp_path, series, query):
    """Ask Prometheus' own test tool. It fails on purpose and its message holds the answer."""
    test = {"evaluation_interval": "10s", "tests": [{"interval": "10s", "input_series": series, "promql_expr_test": [
        {"expr": query, "eval_time": "5m", "exp_samples": [{"labels": "wrong", "value": -1}]}]}]}  # fmt: skip
    (tmp_path / "t.yml").write_text(yaml.safe_dump(test))
    tmp_path.chmod(0o755)
    cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{tmp_path}:/t:ro",
        "--entrypoint=promtool",
        PROM,
        "test",
        "rules",
        "/t/t.yml",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    got = re.search(r"got: (.*)", r.stdout + r.stderr)
    assert got, r.stdout + r.stderr
    return [] if got[1].strip() == "nil" else [float(v.split()[-1]) for v in got[1].split(", {")]


@pytest.mark.parametrize("name", CASES)
def test_the_right_check_stops_the_release(tmp_path, name):
    series, want = CASES[name]
    failed = {m for m, spec in METRICS.items() if not passes(spec["successCondition"], ask(tmp_path, series, spec["provider"]["prometheus"]["query"]))}  # fmt: skip
    assert failed == want


def test_only_a_passing_rule_is_written():
    for m in METRICS.values():
        assert "failureCondition" not in m and "inconclusiveLimit" not in m
        assert m["failureLimit"] == 0 and m["consecutiveErrorLimit"] == 0 and m["count"] >= 2


def test_steps_are_20_then_50_with_a_check_after_each():
    rollout = next(yaml.safe_load_all((ROOT / "deploy/k8s/base/agent.yaml").read_text()))
    steps = rollout["spec"]["strategy"]["canary"]["steps"]
    assert [next(iter(s)) for s in steps] == ["setWeight", "pause", "analysis"] * 2
    assert [s["setWeight"] for s in steps if "setWeight" in s] == [20, 50]
    look_back = max(int(n) for n in re.findall(r"\[(\d+)m\]", str(METRICS)))
    assert all(int(s["pause"]["duration"].rstrip("m")) > look_back for s in steps if "pause" in s)
