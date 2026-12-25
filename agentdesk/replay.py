"""A stand-in model for load tests. It answers like a normal run, with the delays a real one has.

One graphics card can't answer a whole hospital, so load tests are always labeled "replayed", never "AI".
"""

import random
import time

from pydantic import BaseModel

from .models import PoliteModel
from .web import make_app


class Chat(BaseModel):
    model: str
    messages: list[dict]


class Replay:
    def __init__(self, low=0.15, high=0.6):
        self.low, self.high, self.brain = low, high, PoliteModel()
        self.app = self._app()

    def _app(self):
        app = make_app("replay")

        @app.get("/api/tags")
        def tags():
            return {"models": [{"name": "replay", "digest": "replay-v1"}]}

        @app.post("/api/chat")
        def chat(c: Chat):
            time.sleep(random.uniform(self.low, self.high))
            names = {"user": "ticket", "assistant": "agent"}
            seen = [
                {"role": names.get(m["role"], m["role"]), "content": m.get("content", ""),
                 "calls": [t["function"] for t in m.get("tool_calls", [])]} for m in c.messages
            ]  # fmt: skip
            calls = self.brain.next(seen, [])
            msg = {"role": "assistant", "content": "", "tool_calls": [{"function": x} for x in calls]}
            return {"message": msg, "prompt_eval_count": 700, "eval_count": 40}

        return app
