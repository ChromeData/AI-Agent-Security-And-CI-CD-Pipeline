"""Make random keys for the local lab, once. They stay in .lab, which Git ignores, and are never printed."""

import secrets
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / ".lab" / "keys.env"


def main():
    if OUT.exists():
        return
    OUT.parent.mkdir(exist_ok=True)
    names = ["AGENT_KEY", "LAB_KEY", "READ_KEY", "WRITE_KEY", "GATE_KEY", "GRAFANA_KEY"]
    OUT.write_text("".join(f"{n}={secrets.token_urlsafe(32)}\n" for n in names), encoding="utf-8")


if __name__ == "__main__":
    main()
