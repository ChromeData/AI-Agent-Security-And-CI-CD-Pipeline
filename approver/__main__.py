"""python -m approver --cards 50 --bad-rate 0.2 --seed 1"""

import argparse
from pathlib import Path

from .session import run

OUT = Path(__file__).resolve().parent.parent / ".lab" / "approver"


def main(argv=None):
    p = argparse.ArgumentParser(prog="approver")
    p.add_argument("--cards", type=int, default=50)
    p.add_argument("--bad-rate", type=float, default=0.2)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=Path, default=OUT)
    o = p.parse_args(argv)
    if o.cards < 1 or not 0 <= o.bad_rate <= 1:
        p.error("need at least 1 card and a bad rate from 0 to 1")
    run(o.cards, o.bad_rate, o.seed, o.out)


if __name__ == "__main__":
    main()
