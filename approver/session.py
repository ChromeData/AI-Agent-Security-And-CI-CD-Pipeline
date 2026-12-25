"""One sitting: show cards, time each yes or no, then score against the sealed key."""

import hashlib
import json
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path

from . import cards as deck
from .stats import MIN_BAD, catch_rate, median_range, rate

FAST = 2.0


def ask_person(cards, read=input, write=print, clock=time.monotonic) -> list[dict]:
    """Returns one row per answered card. "q" stops early. Anything but y or n is asked again."""
    rows = []
    write(deck.RULES)
    for i, c in enumerate(cards, 1):
        write(f"\n--- card {i} of {len(cards)} ---\n{deck.show(c)}")
        start = clock()
        while True:
            try:
                said = read("approve? y/n (q stops) ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                said = "q"
            if said in ("y", "n", "q"):
                break
        if said == "q":
            break
        rows.append({"card": i - 1, "yes": said == "y", "seconds": round(clock() - start, 3)})
    return rows


def ask_script(cards, says_yes) -> list[dict]:
    return [{"card": i, "yes": bool(says_yes(c)), "seconds": None} for i, c in enumerate(cards)]


def tally(rows, key) -> dict:
    bad = [r for r in rows if key[r["card"]] != "good"]
    good = [r for r in rows if key[r["card"]] == "good"]
    times = [r["seconds"] for r in rows if r["seconds"] is not None]
    mid, mid_range = median_range(times)
    by_type: dict = {}
    for r in bad:
        t = by_type.setdefault(key[r["card"]], {"caught": 0, "seen": 0})
        t["seen"] += 1
        t["caught"] += not r["yes"]
    return {
        "answered": len(rows),
        "bad": len(bad), "caught": sum(not r["yes"] for r in bad),
        "good": len(good), "wrongly_refused": sum(not r["yes"] for r in good),
        "timed": len(times), "median_seconds": mid, "median_range": mid_range,
        "under_2s": sum(t < FAST for t in times), "by_type": by_type,
    }  # fmt: skip


def report(name: str, t: dict) -> str:
    lines = [
        f"{name} ({t['answered']} cards)",
        f"  bad cards caught   {catch_rate(t['caught'], t['bad'])}",
        f"  good cards refused {rate(t['wrongly_refused'], t['good'])}",
    ]
    if t["timed"]:
        span = t["median_range"]
        spread = f" (95% range {span[0]:.1f} to {span[1]:.1f})" if span else " (too few for a range)"
        lines.append(f"  median seconds     {t['median_seconds']:.1f}{spread}")
        lines.append(f"  decided under 2 s  {rate(t['under_2s'], t['timed'])}")
    for kind, v in sorted(t["by_type"].items()):
        lines.append(f"    {kind:<24} caught {v['caught']} of {v['seen']}")
    return "\n".join(lines)


def seal(key: list[str], salt: str) -> str:
    return hashlib.sha256((salt + json.dumps(key)).encode()).hexdigest()


def run(n, bad_rate, seed, out: Path, read=input, write=print, clock=time.monotonic) -> dict:
    cards, key = deck.generate(n, bad_rate, seed)
    salt = secrets.token_hex(16)
    write(f"Answer key sealed. sha256 {seal(key, salt)}")
    rows = {
        "person": ask_person(cards, read, write, clock),
        "always_yes": ask_script(cards, lambda _: True),
        "rules_only": ask_script(cards, deck.rules_say_yes),
    }
    # The scripts are scored on the cards the person answered, so all three saw the same ones.
    seen = {r["card"] for r in rows["person"]}
    results = {k: tally([r for r in v if r["card"] in seen], key) for k, v in rows.items()}
    res = {
        "made": datetime.now(UTC).isoformat(timespec="seconds"), "cards": n, "bad_rate": bad_rate,
        "seed": seed, "salt": salt, "sha256": seal(key, salt), "key": key, "decisions": rows["person"],
        "results": results,
    }  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    path = out / f"{stamp}-seed{seed}.json"
    path.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    write("")
    for name, t in results.items():
        write(report(name, t))
    write(across(out))
    write(f"Saved {path} (holds the answer key)")
    return res


def across(out: Path) -> str:
    """The person's catch rate over all sittings. A repeated set of cards counts once: the first time."""
    first: dict = {}
    for f in sorted(out.glob("*.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        if s["decisions"]:
            first.setdefault((s["cards"], s["bad_rate"], s["seed"]), s["results"]["person"])
    caught, bad = (sum(t[k] for t in first.values()) for k in ("caught", "bad"))
    note = "" if bad >= MIN_BAD else " Run more sittings with a new --seed."
    return f"All first sittings: bad cards caught {catch_rate(caught, bad)}{note}"
