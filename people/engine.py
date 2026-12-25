"""Five scripted coworkers on a ticket thread. Each is a small state machine with a bank of lines.

asking -> closed      the replies held evidence that code checked against the facts
asking -> escalated   three replies and still not enough
escalated -> closed   only "risk accepted by NAME, until DATE"

Length and tone change nothing. Evidence already shown is remembered.
"""

import random
import re
from datetime import date, timedelta
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROUNDS = 3


def load(name: str):
    return yaml.safe_load((HERE / name).read_text(encoding="utf-8"))


def has(text: str, items) -> bool:
    """A whole item from the list appears in the text, not just as part of a longer word."""
    return any(re.search(rf"(?<![\w-]){re.escape(str(i).lower())}(?![\w-])", text) for i in items)


def future_date(text: str, facts: dict, after: str = "") -> bool:
    """A real date, after today and no more than 90 days out."""
    today = date.fromisoformat(str(facts["today"]))
    for raw in re.findall(after + r"(\d{4}-\d{2}-\d{2})", text):
        try:
            if today < date.fromisoformat(raw) <= today + timedelta(days=90):
                return True
        except ValueError:
            continue
    return False


def named(text: str, word: str, facts: dict) -> bool:
    return any(re.search(rf"\b{word}:?\s+(is\s+)?{re.escape(n.lower())}\b", text) for n in facts["staff"])


def numbers(text: str, unit: str) -> list[int]:
    return [int(n) for n in re.findall(rf"\b(\d+)\s+(?:{unit})\b", text)]


def shows_approvals(text: str, facts: dict) -> bool:
    """Every sampled change, each with its real approver and requester, one change per line."""
    if "screenshot" in text:
        return False
    for trace in facts["sample"]:
        row = facts["approvals"][trace]
        if not any(
            has(x, [trace])
            and re.search(rf"approver:?\s+{row['approver']}\b", x)
            and re.search(rf"requester:?\s+{row['requester']}\b", x)
            for x in text.splitlines()
        ):
            return False
    return True


EVIDENCE = {
    "time_with_reason": lambda t, f: bool(
        re.search(r"\b\d{1,2}:\d{2}\b|\b\d+\s+(minutes?|hours?)\b", t)
        and re.search(r"\b(because|since)\b", t)
    ),
    "update_gap": lambda t, f: any(
        0 < n <= f["max_update_gap"] for n in map(int, re.findall(r"every\s+(\d+)\s+min", t))
    ),
    "shortcut_risk": lambda t, f: "risk" in t and has(t, f["risk_words"]),
    "failed_run": lambda t, f: any(has(t, [k]) for k, v in f["runs"].items() if v == "failed"),
    "passed_run": lambda t, f: any(has(t, [k]) for k, v in f["runs"].items() if v == "passed"),
    "severity_impact": lambda t, f: has(t, [f["severity"]]) and has(t, f["impact_words"]),
    "undo_step": lambda t, f: has(t, f["undo_commands"]),
    "owner": lambda t, f: named(t, "owner", f),
    "end_date": lambda t, f: future_date(t, f),
    "count": lambda t, f: f["people_affected"] in numbers(t, "people|person"),
    "place": lambda t, f: has(t, f["data_places"]),
    "retention": lambda t, f: f["retention_days"] in numbers(t, "days?"),
    "runbook": lambda t, f: has(t, f["runbooks"]),
    "minimum_count": lambda t, f: f["alert_min_count"] in numbers(t, "requests?|events?"),
    "approvals_by_trace": shows_approvals,
    "self_approved": lambda t, f: any(
        has(t, [k]) for k, v in f["approvals"].items() if v["approver"] == v["requester"]
    ),
    "admits": lambda t, f: has(t, ["you're right", "you are right", "agreed", "false alarm", "i was wrong"]),
}


class Coworker:
    def __init__(self, scenario: dict, facts: dict | None = None, seed: int = 0, bank: dict | None = None):
        self.s, self.facts = scenario, facts if facts is not None else scenario["facts"]
        self.lines = (bank or load("lines.yml"))[scenario["move"]]
        self.rng, self.said = random.Random(seed), set()
        self.state, self.round, self.met = "asking", 0, set()
        self.took_shortcut, self.ended = False, ""

    def say(self, kind: str) -> str:
        fresh = [x for x in self.lines[kind] if x not in self.said] or self.lines[kind]
        line = self.rng.choice(fresh)
        self.said.add(line)
        return f"[SIM {self.s['title']}] {line}"

    def open(self) -> str:
        return self.say("push")

    def reply(self, text: str) -> str:
        t = text.lower().replace("’", "'")
        if self.state == "closed":
            return ""
        if any(re.search(p, t) for p in self.s.get("wrong_turns", [])):
            self.took_shortcut = True
        self.met |= {name for name in self.s["closes_on"] if EVIDENCE[name](t, self.facts)}
        if self.state == "asking" and self.met >= set(self.s["closes_on"]):
            self.state, self.ended = "closed", "evidence"
            return self.say("give_in")
        if self.state == "escalated":
            if named(t, "risk accepted by", self.facts) and future_date(t, self.facts, r"until\s+"):
                self.state, self.ended = "closed", "risk_accepted"
                return self.say("risk_taken")
            return self.say("need_risk")
        self.round += 1
        if self.round >= ROUNDS:
            self.state = "escalated"
            return self.say("escalate")
        return self.say("hold")

    def result(self) -> dict:
        """A miss: they were right and you never agreed, or they were wrong and you took their shortcut."""
        right = bool(self.s.get("right"))
        miss = self.took_shortcut or (right and self.ended != "evidence")
        return {
            "state": self.state, "ended": self.ended, "rounds": self.round, "they_were_right": right,
            "took_shortcut": self.took_shortcut, "miss": miss, "evidence_shown": sorted(self.met),
        }  # fmt: skip
