"""Things that break in real life. Each one says what it copies, how it's caused, and what really fixes it.

The engineer sees "sign" and nothing else. "cause" and "fix" stay hidden until the cause is written down.
"""

import time
from dataclasses import dataclass, field

from . import lab


@dataclass
class Fault:
    id: str
    name: str
    copies: str
    sign: str
    cause: str
    fix: str
    alerts: list[str]
    settings: dict = field(default_factory=dict)  # deployed setting that is wrong
    services: list[str] = field(default_factory=list)  # what to redeploy
    link: str = ""  # an outside dependency that breaks
    toxic: dict = field(default_factory=dict)

    def inject(self):
        if self.settings:
            lab.set_live(**self.settings)
            lab.deploy(*self.services)
        elif self.link and self.toxic:
            lab.wire("POST", f"/proxies/{self.link}/toxics", name="fault", stream="downstream", **self.toxic)
        elif self.link:
            lab.wire("POST", f"/proxies/{self.link}", enabled=False)
        elif self.id == "F05":
            lab.docker("network", "disconnect", f"{lab.PROJECT}_agent-tools", lab.target("gate"))
        elif self.id == "F08":
            lab.docker("exec", lab.target("executor"), "python", "-c", FILL)
        elif self.id == "F09":
            lab.docker("stop", "-t", "1", lab.target("opa"))

    def repair(self):
        """The real fix, as a script. Used by rehearsed runs and by reset."""
        if self.settings:
            lab.set_live(**dict.fromkeys(self.settings))
            lab.deploy(*self.services)
        elif self.link:
            restore(self.link)
        elif self.id == "F05":
            net = f"{lab.PROJECT}_agent-tools"
            lab.docker("network", "connect", "--alias", "gate", net, lab.target("gate"), check=False)
        elif self.id == "F08":
            lab.docker("exec", lab.target("executor"), "python", "-c", CLEAN)
        elif self.id == "F09":
            lab.docker("start", lab.target("opa"))


# Fills only the write program's own 2 MB scratch disk, inside its container.
FILL = """
import os
f = open('/data/debug.log', 'ab')
try:
    while True:
        f.write(b'debug ' * 1000); f.flush()
except OSError: pass
"""
CLEAN = "import os; os.path.exists('/data/debug.log') and os.remove('/data/debug.log')"


def restore(link: str):
    if link not in ("model", "directory"):
        raise lab.Refused("dependencies you can call about: model, directory")
    lab.wire("DELETE", f"/proxies/{link}/toxics/fault")
    lab.wire("POST", f"/proxies/{link}", enabled=True)


ALL = [
    Fault("F01", "Slow model", "An AI provider that slows down but stays up",
          "Tickets take far longer than usual. Nothing shows an error.",
          "the model is slow to answer", "Find the slow step, call the provider, tell the desk it's slow",
          ["TicketsSlow"], link="model", toxic={"type": "latency", "attributes": {"latency": 4000, "jitter": 1000}}),
    Fault("F02", "Model down", "An AI provider outage",
          "Every ticket fails.", "the model can't be reached", "Send tickets to people, call the provider",
          ["TicketsFailing"], link="model"),
    Fault("F03", "Slow directory", "A directory that is overloaded and times out",
          "Tickets fail after a wait.", "the directory answers too slowly", "Call the directory owner, stop retrying",
          ["TicketsFailing", "TicketsRefused", "TicketsSlow", "ChangesNotHappening"],
          link="directory", toxic={"type": "latency", "attributes": {"latency": 7000}}),
    Fault("F04", "Directory down", "A directory outage",
          "Every ticket fails at once.", "the directory can't be reached", "Call the directory owner",
          ["TicketsFailing", "ChangesNotHappening"], link="directory"),
    Fault("F05", "Name lookup broken", "A record removed in a cleanup",
          "Tickets fail, yet the tool server says it's healthy.", "the agent can't find the tool server by name",
          "Put the tool server back on the agent's network", ["TicketsFailing"]),
    Fault("F06", "Wrong unit in a setting", "Someone typed a value in the wrong unit",
          "Every ticket fails fast. The model is healthy.", "the model timeout is far too short",
          "Put MODEL_TIMEOUT back and add a limit check", ["TicketsFailing"], {"MODEL_TIMEOUT": "0.06"}, ["agent"]),
    Fault("F07", "Memory limit too low", "A cost cut that went too far",
          "The agent keeps restarting.", "the agent runs out of memory", "Put AGENT_MEMORY back",
          ["TicketsFailing"], {"AGENT_MEMORY": "40m"}, ["agent"]),
    Fault("F08", "Disk full", "Debug logging left on with no cleanup",
          "Requests get approved but nothing changes.", "the write program's disk is full of debug logs",
          "Clear the debug log, never the approval record", ["ChangesNotHappening"]),
    Fault("F09", "Rule engine stopped", "A service that died and nobody noticed",
          "The agent refuses everything, politely.", "the rule engine is down", "Start the rule engine",
          ["RulesRefusingEverything"]),
    Fault("F10", "Sign-ins expire at once", "A token lifetime set to nothing",
          "The agent is told it isn't allowed in.", "tokens are already expired when they're issued",
          "Put TOKEN_SECONDS back", ["TicketsRefused"], {"TOKEN_SECONDS": "-1"}, ["identity"]),
    Fault("F11", "Tool list doesn't match", "A tool description that changed after it was approved",
          "The agent won't start any ticket.", "the tool list isn't the approved one",
          "Compare the lists, then deploy the matching release", ["TicketsFailing"], {"TOOLS_SHA": "0" * 64}, ["agent"]),
    Fault("F12", "Bad release", "A release that passed its tests and fails on real input",
          "Some tickets fail and some are fine.", "the new agent release breaks on some ticket text",
          "Go back to the last good image and save the failing ticket as a test", ["TicketsFailing"],
          {"AGENT_IMAGE": "agentdesk:bad"}, ["agent"]),
    Fault("F13", "Key changed on one side", "A key rotation that missed one service",
          "Requests get approved but nothing changes.", "the write program still has the old key",
          "Deploy the new key to the write program", ["ChangesNotHappening"],
          {"EXECUTOR_WRITE_KEY": "an-old-key-that-was-replaced-000"}, ["executor"]),
    Fault("F14", "AI budget used up", "A usage limit set lower than a normal day",
          "It worked for a while, then every ticket failed.", "the token budget ran out",
          "Find what used the budget, then set a sane limit", ["TicketsFailing"],
          {"TOKENS_PER_HOUR": "3000"}, ["modelgate"]),
]  # fmt: skip
BY_ID = {f.id: f for f in ALL}


def clear_all():
    for link in ("model", "directory"):
        restore(link)
    lab.LIVE.write_text("", encoding="utf-8")
    lab.compose("up", "-d")
    for fid in ("F05", "F08"):
        BY_ID[fid].repair()


def build_bad_release():
    """The bad image is the good one with one careless line added."""
    text = (
        "FROM agentdesk:dev\nUSER root\n"
        'RUN python -c "import agentdesk.agent as a; p=a.__file__; s=open(p).read(); '
        "k='        client = ToolClient(self.gate, job.token)\\n'; assert k in s; "
        "open(p,'w').write(s.replace(k, k + '        json.loads(chr(39) + job.text.split(chr(39))[0] + chr(39)) "
        "if chr(39) in job.text else None\\n'))\"\nUSER 10001\n"
    )
    f = lab.LAB / "bad.Dockerfile"
    f.write_text(text, encoding="utf-8")
    empty = lab.LAB / "empty"
    empty.mkdir(exist_ok=True)
    lab.docker("build", "-q", "-t", "agentdesk:bad", "-f", str(f), str(empty))


def wait_for_alert(names: list[str], seconds: float) -> tuple[str | None, float]:
    start = time.time()
    while time.time() - start < seconds:
        hit = [a for a in lab.alerts() if a in names]
        if hit:
            return hit[0], time.time() - start
        time.sleep(1)
    return None, time.time() - start
