import json

import pytest

from agentdesk import modelgate
from sim import blind, events, faults, lab, traffic


def test_a_fault_can_only_name_a_service(monkeypatch):
    monkeypatch.setattr(lab, "docker", lambda *a, **k: pytest.fail("docker was called"))
    for bad in ("agent; rm -rf /", "../agent", "--all", "4f2a-abc", ""):
        with pytest.raises(lab.Refused):
            lab.target(bad)


@pytest.mark.parametrize("found", ["", "one\ntwo\n"])
def test_unlabeled_or_unclear_targets_are_refused(monkeypatch, found):
    monkeypatch.setattr(lab, "docker", lambda *a, **k: found)
    with pytest.raises(lab.Refused):
        lab.target("agent")


def test_a_powerful_container_is_never_a_target(monkeypatch):
    info = json.dumps([{"HostConfig": {"Privileged": True, "NetworkMode": "bridge"}}])
    monkeypatch.setattr(lab, "docker", lambda *a, **k: info if a[0] == "inspect" else "abc\n")
    with pytest.raises(lab.Refused):
        lab.target("agent")


def test_only_known_settings_can_be_deployed(monkeypatch, tmp_path):
    monkeypatch.setattr(lab, "LIVE", tmp_path / "live.env")
    lab.set_live(MODEL_TIMEOUT="5")
    assert lab.live() == {"MODEL_TIMEOUT": "5"}
    with pytest.raises(lab.Refused):
        lab.set_live(LAB_KEY="x")


def test_same_seed_same_day():
    people = traffic.staff(50, 1)
    assert traffic.plan(60, 3, people, 1) == traffic.plan(60, 3, people, 1)
    assert traffic.plan(60, 3, people, 1) != traffic.plan(60, 3, people, 2)


def test_the_seal_breaks_if_the_plan_changes():
    plan = {"fault": "F04", "after_seconds": 90}
    assert blind.seal(plan, "s") != blind.seal({**plan, "fault": "F05"}, "s")


def test_no_reveal_before_a_cause_is_written(monkeypatch, tmp_path):
    state = tmp_path / "blind.json"
    state.write_text(json.dumps({"seal": "x", "run": str(tmp_path)}))
    monkeypatch.setattr(blind, "STATE", state)
    with pytest.raises(SystemExit, match="write your cause first"):
        blind.reveal()


def test_an_edited_log_shows(monkeypatch, tmp_path):
    monkeypatch.setattr(events, "LAB", tmp_path)
    log = events.Log("t")
    for n in range(3):
        log.write("traffic", "ticket.ended", n=n)
    assert events.intact(log.path)
    log.path.write_text(log.path.read_text().replace('"n":1', '"n":9'))
    assert not events.intact(log.path)


def test_what_the_engineer_sees_never_gives_the_answer():
    for f in faults.ALL:
        assert f.cause not in f.sign and f.fix not in f.sign and f.alerts


def test_model_limits():
    g = modelgate.ModelGate(None, {"ok"}, calls_per_minute=2, tokens_per_hour=100)
    assert g.limit(1000) is None
    g.calls.extend([999, 1000])
    assert g.limit(1000) == "too_many_calls"
    assert g.limit(1061) is None
    g.used.append((1061, 100))
    assert g.limit(1062) == "token_budget_used"
    assert g.limit(1061 + 3601) is None
