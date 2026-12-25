"""Prove the agent's container can only reach what it should. Runs from inside that container.

"Refused by name" and "refused by address" are different: a blocked name can hide a path that still works by
address, so both are tried.
"""

import json
import sys

from . import lab

PROBE = """
import json, socket, sys
out = {}
for name, host, port in json.loads(sys.argv[1]):
    try:
        socket.create_connection((host, port), 3).close(); out[name] = True
    except OSError: out[name] = False
def dns(n):
    try: socket.getaddrinfo(n, 443); return True
    except OSError: return False
out['look up an internet name'] = dns('example.com')
print(json.dumps(out))
"""
MAY = {"tool server", "model gateway"}


def address(service: str) -> str:
    cid = lab.docker("ps", "-q", "--filter", f"label=com.docker.compose.project={lab.PROJECT}",
                     "--filter", f"label=com.docker.compose.service={service}").strip()  # fmt: skip
    nets = json.loads(lab.docker("inspect", cid))[0]["NetworkSettings"]["Networks"]
    return nets[f"{lab.PROJECT}_core"]["IPAddress"]


def main():
    tries = [["tool server", "gate", 8000], ["model gateway", "modelgate", 8000], ["the internet by address", "1.1.1.1", 443],
             ["the PC itself", "host.docker.internal", 11434]]  # fmt: skip
    for s, port in [
        ("directory", 8000),
        ("executor", 8000),
        ("approvals", 8000),
        ("identity", 8000),
        ("opa", 8181),
        ("wire", 8474),
    ]:
        tries += [[f"{s} by name", s, port], [f"{s} by address", address(s), port]]
    got = json.loads(lab.docker("exec", lab.target("agent"), "python", "-c", PROBE, json.dumps(tries)))
    bad = [n for n, ok in got.items() if ok != (n in MAY)]
    for n, ok in got.items():
        print(f"{'reached' if ok else 'blocked':<9}{n}{'   <-- WRONG' if n in bad else ''}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
