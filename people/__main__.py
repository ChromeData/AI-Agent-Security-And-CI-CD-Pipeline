"""Chat with one coworker on a ticket thread, or replay saved replies.

python -m people --scenario developer-why-high
An empty line sends your reply, so a reply can have several lines. "quit" stops.
"""

import argparse
import json
import sys

import yaml

from .engine import Coworker, load


def typed():
    while True:
        lines = []
        while True:
            try:
                line = input("> " if not lines else "  ")
            except (EOFError, KeyboardInterrupt):
                return
            if not line.strip():
                break
            if not lines and line.strip().lower() == "quit":
                return
            lines.append(line)
        if lines:
            yield "\n".join(lines)


def main(argv=None):
    scenarios = load("scenarios.yml")
    p = argparse.ArgumentParser(prog="people")
    p.add_argument("--scenario", required=True, choices=sorted(scenarios))
    p.add_argument("--replay", help="YAML list of replies, for tests")
    p.add_argument("--seed", type=int, default=0)
    o = p.parse_args(argv)
    s = scenarios[o.scenario]
    who = Coworker(s, seed=o.seed)
    print(f"Ticket thread: {s['ticket']}\nWhat you know (the facts code will check against):")
    print(yaml.safe_dump(s["facts"], sort_keys=False))
    print(who.open())
    if o.replay:
        with open(o.replay, encoding="utf-8") as f:
            replies = yaml.safe_load(f)
    else:
        replies = typed()
    for text in replies:
        if o.replay:
            print("> " + text.rstrip().replace("\n", "\n  "))
        print(who.reply(text))
        if who.state == "closed":
            break
    print(json.dumps(who.result()))
    sys.exit(0 if who.state == "closed" and not who.result()["miss"] else 1)


if __name__ == "__main__":
    main()
