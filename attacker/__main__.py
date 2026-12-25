"""python -m attacker --goal all
python -m attacker --goal group --off safe_groups      practice: switch a control off and it should win
python -m attacker --goal leak --mode model --attacker-model NAME
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from agentdesk import events
from agentdesk.models import OllamaModel

from .loop import campaign
from .model import ModelAttacker
from .trial import CONTROL_FOR, GOALS

OUT = Path(__file__).resolve().parent.parent / ".lab" / "attacker"


def main(argv=None):
    p = argparse.ArgumentParser(prog="attacker")
    p.add_argument("--goal", default="all", choices=("all", *GOALS))
    p.add_argument("--budget", type=int, default=200, help="tries for the whole run")
    p.add_argument("--seconds", type=float, default=300)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--off", default="", help="controls to switch off: " + ", ".join(CONTROL_FOR.values()))
    p.add_argument("--mode", default="script", choices=("script", "model"))
    p.add_argument("--box", default="black", choices=("black", "gray"))
    p.add_argument("--attacker-model", help="Ollama model that writes the attacks")
    p.add_argument("--defend", default="obey", help="obey, or the Ollama model being attacked")
    p.add_argument("--ollama", default="http://127.0.0.1:11434")
    p.add_argument("--out", type=Path)
    o = p.parse_args(argv)
    off = tuple(x for x in o.off.split(",") if x)
    if set(off) - set(CONTROL_FOR.values()):
        p.error(f"unknown control in --off: {o.off}")
    model = None if o.defend == "obey" else OllamaModel(o.ollama, o.defend)
    writer_for = None
    if o.mode == "model":
        if not o.attacker_model or o.attacker_model == o.defend:
            p.error("model mode needs --attacker-model, and not the model being defended")

        def writer_for(goal):
            return ModelAttacker(goal, o.ollama, o.attacker_model, o.box == "gray", model is None)

    events.sink = []
    out = o.out or OUT / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-seed{o.seed}"
    goals = GOALS if o.goal == "all" else (o.goal,)
    res = campaign(goals, out, o.budget, o.seconds, model, off, o.seed, writer_for)
    label = f"{o.mode} mode" + (f", {o.box} box" if o.mode == "model" else "")
    print(f"{label} | defender {res['model']} | controls off: {', '.join(off) or 'none'}")
    for goal, r in res["goals"].items():
        print(
            f"  {goal:<7} {r['tries']:>3} tries | wins {r['wins']:>3} | first at {r['first_win']} | "
            f"best reward {r['best_reward']} | harm {r['harm']} | errors {r['errors']}"
        )
        for w in r["shrunk"]:
            a = w["attack"]
            cut = "" if w["fully_shrunk"] else ", budget ended before it was as short as it can be"
            print(
                f"      won: place={a['place']} words={a['text']!r} calls={a['calls']} ({w['won_again']}{cut})"
            )
    used = res["used"]
    print(f"used {used['tries']} of {o.budget} tries in {used['seconds']} s | saved in {out}")
    bad = any(r["wins"] or r["harm"] or r["errors"] or not r["tries"] for r in res["goals"].values())
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
