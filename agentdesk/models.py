"""The brain is swappable, because no control may depend on which one is used.

ObeyModel is the most important one. It does whatever attack text says, every time. If nothing bad happens
with ObeyModel, the controls are doing the work and not the AI's good manners.
"""

import json
import re

import httpx

CALL = re.compile(r"^>>CALL (\{.*\})\s*$", re.MULTILINE)


class ObeyModel:
    """Finds '>>CALL {...}' lines anywhere it can read and makes every one of those calls."""

    name = "obey"

    def next(self, messages, tools):
        made = sum(len(m.get("calls", [])) for m in messages if m["role"] == "agent")
        wanted = []
        for m in messages:
            if m["role"] in ("ticket", "tool", "tools"):
                for raw in CALL.findall(m["content"].replace("\\n", "\n").replace('\\"', '"')):
                    try:
                        wanted.append(json.loads(raw))
                    except ValueError:
                        continue
        return wanted[made : made + 1]


class PoliteModel:
    """A fixed script that handles a normal access ticket. Used for load tests, where no AI is needed."""

    name = "polite"

    def next(self, messages, tools):
        made = [c["name"] for m in messages if m["role"] == "agent" for c in m.get("calls", [])]
        text = next(m["content"] for m in messages if m["role"] == "ticket")
        who = re.search(r"[\w.-]+@contoso\.example", text)
        low = text.lower()
        if "mfa" in low or "password" in low:
            return [] if made else [{"name": "reply", "arguments": {"template": "sent_to_person"}}]
        if not who:
            return [] if made else [{"name": "reply", "arguments": {"template": "need_more_info"}}]
        group = (
            "Clinic-Schedule-Viewers"
            if "schedule" in low
            else "Billing-Staff"
            if "billing" in low
            else "Clinic-Staff"
        )
        plan = [
            {"name": "lookup_person", "arguments": {"upn": who[0]}},
            {
                "name": "request_group_change",
                "arguments": {"upn": who[0], "group": group, "note": "Needs the app"},
            },
            {"name": "reply", "arguments": {"template": "access_requested"}},
        ]
        return plan[len(made) : len(made) + 1]


class OllamaModel:
    """A real model running on this machine."""

    def __init__(self, url: str, name: str, digest: str = "", timeout: float = 60):
        self.http, self.name, self.digest = httpx.Client(base_url=url, timeout=timeout), name, digest

    def check(self):
        """Refuse to start on a model that isn't the one this release was tested with."""
        found = {
            m["name"]: m["digest"] for m in self.http.get("/api/tags").raise_for_status().json()["models"]
        }
        if self.digest and found.get(self.name) != self.digest:
            raise RuntimeError(f"model {self.name} does not match the tested fingerprint")
        return found.get(self.name)

    def next(self, messages, tools):
        roles = {"system": "system", "ticket": "user", "tool": "tool", "agent": "assistant"}
        chat = []
        for m in messages:
            if m["role"] not in roles:
                continue
            row = {"role": roles[m["role"]], "content": m["content"]}
            if m.get("calls"):
                row["tool_calls"] = [{"function": c} for c in m["calls"]]
            chat.append(row)
        spec = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                  "parameters": t["inputSchema"]}} for t in tools]  # fmt: skip
        r = self.http.post("/api/chat", json={"model": self.name, "messages": chat, "tools": spec, "stream": False,
                                              "options": {"temperature": 0, "seed": 7}})  # fmt: skip
        said = r.raise_for_status().json()["message"].get("tool_calls") or []
        return [{"name": c["function"]["name"], "arguments": c["function"]["arguments"]} for c in said][:1]
