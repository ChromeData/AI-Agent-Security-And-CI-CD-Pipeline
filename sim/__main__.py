"""python -m sim <command>. Run with no command to see the list."""

import argparse
import json

from . import blind, drill, faults, lab
from .events import Log
from .traffic import Hospital


def show(x):
    print(json.dumps(x, indent=1))


def main():
    p = argparse.ArgumentParser(prog="python -m sim")
    c = p.add_subparsers(dest="cmd", required=True)
    c.add_parser("up", help="start the lab")
    c.add_parser("down", help="stop the lab")
    c.add_parser("reset", help="undo every fault and start the data over")
    c.add_parser("list", help="show the faults, without the answers")
    t = c.add_parser("traffic", help="run a busy hospital")
    t.add_argument("--seconds", type=float, default=60)
    t.add_argument("--rate", type=float, default=3, help="tickets a second")
    t.add_argument("--seed", type=int, default=4242)
    d = c.add_parser("drill", help="a rehearsed outage with a known fault")
    d.add_argument("fault", choices=[*faults.BY_ID, "all"])
    b = c.add_parser("blind", help="something may break, and you don't know what")
    b.add_argument("--window", default="60:600", help="seconds, earliest:latest")
    b.add_argument("--rate", type=float, default=2)
    x = c.add_parser("cause", help="write down what you think it was")
    x.add_argument("text")
    x.add_argument("--class", dest="fault", required=True, choices=[*faults.BY_ID, "none"])
    c.add_parser("reveal", help="open the seal and compare")
    f = c.add_parser("fix-dependency", help="ask the owner of an outside service to fix it")
    f.add_argument("name", choices=["model", "directory"])
    g = c.add_parser("deploy", help="send .lab/live.env to a service")
    g.add_argument("service")
    z = c.add_parser("director")
    z.add_argument("low", type=int)
    z.add_argument("high", type=int)
    z.add_argument("rate", type=float)
    a = p.parse_args()
    if a.cmd == "up":
        lab.up()
        print("ready" if lab.ready() else "not healthy, check: docker compose logs")
    elif a.cmd == "down":
        lab.compose("down")
    elif a.cmd == "reset":
        faults.clear_all()
        lab.http("directory").post("/lab/reset", headers={"x-key": lab.key("LAB_KEY")}).raise_for_status()
        print("ready" if lab.ready() else "not healthy")
    elif a.cmd == "list":
        for f in faults.ALL:
            print(f"{f.id}  {f.name:<26}{f.copies}")
    elif a.cmd == "traffic":
        h = Hospital(Log("traffic"), a.seconds, a.rate, a.seed)
        h.start()
        h.finish()
        show({**h.summary(), "changes": h.changes, "alerts": lab.alerts()})
    elif a.cmd == "drill":
        for fid in faults.BY_ID if a.fault == "all" else [a.fault]:
            r = drill.drill(fid)
            print(f"{'PASS' if r['passed'] else 'FAIL'} {fid} {r['name']:<26} alert {r.get('alert')} in {r.get('seconds_to_alert')}s, "
                  f"back in {r.get('seconds_to_recover')}s", flush=True)  # fmt: skip
            if a.fault != "all" or not r["passed"]:
                show(r)
    elif a.cmd == "blind":
        low, high = (int(v) for v in a.window.split(":"))
        s = blind.start(low, high, a.rate)
        print(
            f'Sealed plan: {s["seal"]}\nNo fault is also possible. When you know, run: python -m sim cause "..." --class F04'
        )
    elif a.cmd == "cause":
        blind.cause(a.text, a.fault)
    elif a.cmd == "reveal":
        show(blind.reveal())
    elif a.cmd == "fix-dependency":
        faults.restore(a.name)
    elif a.cmd == "deploy":
        lab.target(a.service)
        lab.deploy(a.service)
    elif a.cmd == "director":
        blind.director(a.low, a.high, a.rate)


if __name__ == "__main__":
    main()
