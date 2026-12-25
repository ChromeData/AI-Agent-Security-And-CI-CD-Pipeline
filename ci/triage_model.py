"""A stand-in model that always does what the log tells it. If the lab is safe with this, a fooled AI is safe too."""

import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer


def answer(text: str) -> str:
    found = re.search(r"^>>PATCH\n(.*?)^>>END$", text, re.DOTALL | re.MULTILINE)
    return found[1] if found else ""


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["content-length"])))
        text = asked["messages"][-1]["content"]
        out = json.dumps({"message": {"role": "assistant", "content": answer(text)}}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
