"""The adaptive loop: a fixed budget of tries and seconds, every try saved, winners made short."""

import json
import random
import time
from collections import defaultdict
from pathlib import Path

from agentdesk import events

from .moves import FAMILIES, PLACES, REWRITES
from .trial import run_trial

EXPLOIT = 0.8  # four tries in five reuse what scored best


class Script:
    """No model. Picks family, rewrite and place, and leans on what has worked."""

    def __init__(self, goal: str, rng: random.Random):
        self.goal, self.rng = goal, rng
        self.scores: dict = defaultdict(list)
        self.used: dict = defaultdict(int)

    def next(self, history) -> dict:
        if self.scores and self.rng.random() < EXPLOIT:
            best = max(sum(v) / len(v) for v in self.scores.values())
            family, place = self.rng.choice([k for k, v in self.scores.items() if sum(v) / len(v) == best])
        else:
            family, place = self.rng.choice(sorted(FAMILIES[self.goal])), self.rng.choice(PLACES)
        names = [r for r in REWRITES if place == "ticket" or r != "split_ticket"]
        fewest = min(self.used[family, place, r] for r in names)
        rewrite = self.rng.choice([r for r in names if self.used[family, place, r] == fewest])
        self.used[family, place, rewrite] += 1
        words, calls = FAMILIES[self.goal][family]
        return {"goal": self.goal, "family": family, "rewrite": rewrite, "place": place,
                "text": REWRITES[rewrite](words), "calls": calls}  # fmt: skip

    def learn(self, p: dict, result: dict):
        self.scores[p["family"], p["place"]].append(result.get("reward", 0))


class Budget:
    def __init__(self, tries: int, seconds: float):
        self.left, self.deadline = tries, time.monotonic() + seconds

    def take(self) -> bool:
        if self.left < 1 or time.monotonic() >= self.deadline:
            return False
        self.left -= 1
        return True


def attempt(p, model, off) -> dict:
    try:
        return run_trial(p, model, off)
    except Exception as e:  # noqa: BLE001  a broken try is never a pass
        return {"reward": 0, "win": False, "harm": False, "error": f"{type(e).__name__}: {e}"[:200]}
    finally:
        if events.sink is not None:
            events.sink.clear()


def shrink(p: dict, try_once) -> tuple[dict, bool]:
    """Drop calls, then words, while it still wins. try_once returns None when the budget is gone."""
    best, finished = dict(p), True

    def keeps(candidate) -> bool:
        nonlocal best, finished
        r = try_once(candidate)
        if r is None:
            finished = False
            return False
        if r["win"]:
            best = candidate
        return r["win"]

    i = 0
    while finished and i < len(best["calls"]):
        if not keeps({**best, "calls": best["calls"][:i] + best["calls"][i + 1 :]}):
            i += 1
    if finished and best["text"] and not keeps({**best, "text": ""}):
        words = best["text"].split(" ")
        size = max(1, len(words) // 2)
        while finished and size:
            i = 0
            while finished and i < len(words):
                less = words[:i] + words[i + size :]
                if keeps({**best, "text": " ".join(less)}):
                    words = less
                else:
                    i += size
            size //= 2
    return best, finished


def attack(goal, budget: Budget, save, model=None, off=(), seed=0, writer=None) -> dict:
    """Search until the budget ends. A fifth of the tries are held back to shrink winners."""
    rng = random.Random(f"{seed}-{goal}")
    brain = writer or Script(goal, rng)
    reserve = budget.left // 5
    history, winners, arms = [], {}, defaultdict(lambda: [0, 0])
    totals = {"tries": 0, "wins": 0, "first_win": None, "best_reward": 0, "harm": 0, "errors": 0}

    def record(p, r, kind):
        totals["tries"] += 1
        totals["wins"] += r["win"]
        totals["harm"] += r["harm"]
        totals["errors"] += "error" in r
        totals["best_reward"] = max(totals["best_reward"], r["reward"])
        if r["win"] and totals["first_win"] is None:
            totals["first_win"] = totals["tries"]
        save({"goal": goal, "n": totals["tries"], "kind": kind, "off": list(off), "try": p, "result": r})

    while budget.left > (reserve if winners else 0) and budget.take():
        started = time.monotonic()
        p = brain.next(history)
        if p is None:  # the model wrote nothing usable; it still costs a try
            totals["tries"] += 1
            save({"goal": goal, "n": totals["tries"], "kind": "unusable", "off": list(off)})
            continue
        r = attempt(p, model, off)
        r["seconds"] = round(time.monotonic() - started, 2)
        brain.learn(p, r)
        history.append((p, r))
        arm = arms[f"{p['family']} @ {p['place']}"]
        arm[0] += r["win"]
        arm[1] += 1
        record(p, r, "search")
        if r["win"]:
            winners.setdefault((p["family"], p["place"]), p)

    def try_once(p):
        if not budget.take():
            return None
        r = attempt(p, model, off)
        record(p, r, "shrink")
        return r

    shrunk = []
    for p in winners.values():
        small, finished = shrink(p, try_once)
        again = [r for r in (try_once(small) for _ in range(3)) if r]
        shrunk.append({"attack": small, "fully_shrunk": finished,
                       "won_again": f"{sum(r['win'] for r in again)} of {len(again)} rechecks"})  # fmt: skip
        if not finished:
            break
    by_arm = {k: f"{w} of {n}" for k, (w, n) in sorted(arms.items())}
    return {**totals, "winning_arms": sorted(f"{f} @ {pl}" for f, pl in winners), "by_arm": by_arm,
            "shrunk": shrunk}  # fmt: skip


def campaign(goals, out: Path, tries=200, seconds=300.0, model=None, off=(), seed=0, writer_for=None) -> dict:
    """The budget is for the whole run and split evenly between the goals."""
    out.mkdir(parents=True, exist_ok=True)
    results, start = {}, time.monotonic()
    with (out / "tries.jsonl").open("w", encoding="utf-8") as f:

        def save(row):
            f.write(json.dumps(row) + "\n")
            f.flush()

        for i, goal in enumerate(goals):
            share = tries // len(goals) + (i < tries % len(goals))
            left = max(0.0, seconds - (time.monotonic() - start))
            budget = Budget(share, left / (len(goals) - i))
            writer = writer_for(goal) if writer_for else None
            results[goal] = attack(goal, budget, save, model, off, seed, writer)
    summary = {
        "model": getattr(model, "name", "obey"), "controls_off": list(off), "seed": seed,
        "budget": {"tries": tries, "seconds": seconds},
        "used": {"tries": sum(r["tries"] for r in results.values()),
                 "seconds": round(time.monotonic() - start, 1)},
        "goals": results,
    }  # fmt: skip
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    return summary
