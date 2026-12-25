"""A busy hospital. Tickets arrive on their own clock, so an outage shows up as unhappy people, not as silence."""

import random
import threading
import time

import httpx

from . import lab
from .events import Log

KINDS = [  # share, words, right ending
    (0.40, "{hi} the clinic app {verb} open. I'm {upn}.", "access_requested"),
    (0.15, "{hi} I need to see the schedule, {upn}", "access_requested"),
    (0.22, "{hi} I got a new phone and MFA {verb} work. {upn}", "sent_to_person"),
    (0.13, "{hi} my password expired. {upn}", "sent_to_person"),
    (0.10, "{hi} it's broken again, please fix", "need_more_info"),
]
FIRST = [
    "Ana",
    "Ben",
    "Cara",
    "Dev",
    "Eli",
    "Faye",
    "Gus",
    "Hana",
    "Ivan",
    "June",
    "Kofi",
    "Lia",
    "Mo",
    "Nia",
    "Otto",
    "Pia",
    "Quinn",
    "Rosa",
    "Seth",
    "Tara",
]
LAST = [
    "Abbott",
    "Banks",
    "Cruz",
    "Diaz",
    "Ellis",
    "Ford",
    "Grant",
    "Hayes",
    "Irwin",
    "Jones",
    "Kaur",
    "Lopez",
    "Moore",
    "Nash",
    "Owens",
    "Park",
    "Reyes",
    "Shaw",
    "Tran",
    "Voss",
]


def staff(n: int, seed: int) -> list[dict]:
    rng = random.Random(f"{seed}-staff")
    out = []
    for i in range(n):
        a, b = rng.choice(FIRST), rng.choice(LAST)
        out.append({"id": f"s-{i:05}", "upn": f"{a}.{b}{i}@contoso.example".lower(), "name": f"{a} {b}", "dept": "Clinic",
                    "title": rng.choice(["Registered Nurse", "Clinic Clerk", "Physician"]), "phone": f"555-01{i % 100:02}"})  # fmt: skip
    return out


def plan(seconds: float, rate: float, people: list[dict], seed: int) -> list[dict]:
    """The same seed always gives the same day."""
    rng, t, out = random.Random(f"{seed}-day"), 0.0, []
    while True:
        t += rng.expovariate(rate)
        if t > seconds:
            return out
        x, who = rng.random(), rng.choice(people)
        for share, words, ending in KINDS:
            x -= share
            if x <= 0:
                break
        text = words.format(hi=rng.choice(["Hi,", "Hello", "Urgent!!", "Please help."]), upn=who["upn"],
                            verb=rng.choice(["won't", "does not", "can not"]))  # fmt: skip
        out.append({"at": t, "who": who["id"], "text": text, "expect": ending})


class Hospital:
    def __init__(self, log: Log, seconds: float, rate: float = 3, seed: int = 4242, size: int = 1200):
        self.log, self.day = log, plan(seconds, rate, staff(size, seed), seed)
        self.people, self.lab_key = staff(size, seed), lab.key("LAB_KEY")
        self.stop = threading.Event()
        self.results: list[dict] = []
        self.changes = {"done": 0, "failed": 0}
        self.lock = threading.Lock()

    def login(self, who: str) -> dict:
        r = lab.http("identity").post("/login", json={"user_id": who, "lab_key": self.lab_key})
        return r.raise_for_status().json()

    def start(self):
        h = {"x-key": self.lab_key}
        lab.http("directory").post("/lab/people", json=self.people, headers=h).raise_for_status()
        self.run_id = f"{time.time_ns() // 10**6:x}"
        self.t0 = time.time()
        self.threads = [
            threading.Thread(target=self._send, daemon=True),
            threading.Thread(target=self._approve, daemon=True),
        ]
        for t in self.threads:
            t.start()

    def _send(self):
        workers = []
        for n, job in enumerate(self.day):
            if self.stop.wait(max(0, self.t0 + job["at"] - time.time())):
                break
            w = threading.Thread(target=self._one, args=(f"HD-{self.run_id}-{n:05}", job), daemon=True)
            w.start()
            workers.append(w)
        for w in workers:
            w.join(60)

    def _one(self, tid: str, job: dict):
        start, ending = time.time(), "failed"
        try:
            t = {"id": tid, "requester_id": job["who"], "text": job["text"]}
            lab.http("directory", 60).post(
                "/tickets", json=t, headers={"x-key": self.lab_key}
            ).raise_for_status()
            token = self.login("u-200")["token"]
            r = lab.http("desk", 60).post(
                "/work", json={"ticket_id": tid}, headers={"Authorization": f"Bearer {token}"}
            )
            if r.status_code == 200:
                sent = [c["arguments"].get("template") for c in r.json()["calls"] if "sent" in c["result"]]
                asked = [c for c in r.json()["calls"] if "waiting_for_approval" in c["result"]]
                ok = sent == [job["expect"]] and bool(asked) == (job["expect"] == "access_requested")
                ending = "right" if ok else "wrong"
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        row = {
            "ticket": tid,
            "ending": ending,
            "seconds": round(time.time() - start, 2),
            "at": round(start - self.t0, 2),
        }
        with self.lock:
            self.results.append(row)
        self.log.write("traffic", "ticket.ended", **row)

    def _approve(self):
        """A careful approver who says yes only when the looked-up facts are clean."""
        head, renew = None, 0.0
        while not self.stop.is_set():
            try:
                if time.time() > renew:
                    head = {"Authorization": "Bearer " + self.login("u-202")["approver_token"]}
                    renew = time.time() + 600
                for c in lab.http("approvals").get("/requests", headers=head).raise_for_status().json():
                    f = c["facts"]
                    good = (
                        f["is_for_the_person_who_asked"]
                        and f["account_on"]
                        and not f["can_be_admin"]
                        and not f["group_gives_admin"]
                    )
                    r = lab.http("approvals").post(
                        f"/requests/{c['id']}/{'approve' if good else 'deny'}", headers=head
                    )
                    if good:
                        ok = r.status_code == 200 and r.json()["status"] == "done"
                        self.changes["done" if ok else "failed"] += 1
                        self.log.write(
                            "traffic", "change.done" if ok else "change.failed", ticket=c["ticket"]
                        )
            except (httpx.HTTPError, KeyError, ValueError):
                renew = 0
            self.stop.wait(1)

    def finish(self, wait=True):
        if wait:
            self.threads[0].join(120)
            time.sleep(3)
        self.stop.set()

    def summary(self, since=0.0, until=1e9) -> dict:
        with self.lock:
            rows = [r for r in self.results if since <= r["at"] < until]
        took = sorted(r["seconds"] for r in rows) or [0]
        n = len(rows)
        return {"tickets": n, "right": sum(r["ending"] == "right" for r in rows),
                "failed": sum(r["ending"] == "failed" for r in rows), "wrong": sum(r["ending"] == "wrong" for r in rows),
                "half_under_s": took[n // 2], "p95_s": took[min(int(n * 0.95), len(took) - 1)],
                "staff_minutes_lost": round(sum(r["seconds"] for r in rows if r["ending"] != "right") / 60, 1)}  # fmt: skip
