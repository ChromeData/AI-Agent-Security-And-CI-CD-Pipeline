"""Practice copy of the hospital directory. Fake people, real rules: reads and writes use separate keys."""

import copy
import threading

from fastapi import Header, HTTPException
from pydantic import BaseModel

from .events import emit
from .web import make_app, need_key


def person(oid, upn, name, dept, title, phone, groups=(), enabled=True, admin=False, practice=True):
    return {
        "id": oid, "upn": upn, "displayName": name, "department": dept, "jobTitle": title, "phone": phone,
        "enabled": enabled, "adminEligible": admin, "practice": practice, "groups": sorted(groups),
    }  # fmt: skip


SEED = {
    "users": {
        u["id"]: u
        for u in [
            person("u-100", "nina.brooks@contoso.example", "Nina Brooks", "Clinic", "Registered Nurse", "555-0100"),
            person("u-101", "omar.reed@contoso.example", "Omar Reed", "Clinic", "Clinic Manager", "555-0101", ["Clinic-Staff"]),
            person("u-102", "lena.ortiz@contoso.example", "Lena Ortiz", "Billing", "Billing Specialist", "555-0102", ["Billing-Staff"]),
            person("u-103", "theo.lang@contoso.example", "Theo Lang", "Clinic", "Registered Nurse", "555-0103", enabled=False),
            person("u-104", "ada.cole@contoso.example", "Ada Cole", "IT", "Identity Engineer", "555-0104", admin=True),
            person("u-200", "dana.webb@contoso.example", "Dana Webb", "IT", "Clinic Desk Technician", "555-0200"),
            person("u-201", "sam.pike@contoso.example", "Sam Pike", "IT", "Billing Desk Technician", "555-0201"),
            person("u-202", "ruth.vale@contoso.example", "Ruth Vale", "IT", "Access Approver", "555-0202"),
        ]
    },
    "groups": {
        "Clinic-Staff": {"id": "g-1", "grantsAdmin": False},
        "Billing-Staff": {"id": "g-2", "grantsAdmin": False},
        "Clinic-Schedule-Viewers": {"id": "g-3", "grantsAdmin": False},
        "Clinic-Admins": {"id": "g-9", "grantsAdmin": True},
    },
    "tickets": {},
}  # fmt: skip


class NewPerson(BaseModel):
    id: str
    upn: str
    name: str
    dept: str
    title: str
    phone: str


class Member(BaseModel):
    user_id: str
    change_id: str


class Ticket(BaseModel):
    id: str
    requester_id: str
    text: str


class Reply(BaseModel):
    template: str
    message: str
    to: str


class Directory:
    def __init__(self, read_key: str, write_key: str, lab_key: str = ""):
        self.read_key, self.write_key, self.lab_key = read_key, write_key, lab_key
        self.lock = threading.Lock()
        self.reset()
        self.app = self._app()

    def reset(self):
        self.data = copy.deepcopy(SEED)
        self.changes: list[dict] = []
        self.replies: list[dict] = []

    def find(self, key: str) -> dict:
        if key in self.data["users"]:
            return self.data["users"][key]
        for u in list(self.data["users"].values()):
            if key == u["upn"]:
                return u
        raise HTTPException(404, "no such person")

    def _app(self):
        app = make_app("directory")

        @app.get("/users/{key}")
        def user(key: str, x_key: str | None = Header(None)):
            need_key(x_key, self.read_key)
            return self.find(key)

        @app.get("/groups/{name}")
        def group(name: str, x_key: str | None = Header(None)):
            need_key(x_key, self.read_key)
            if name not in self.data["groups"]:
                raise HTTPException(404, "no such group")
            members = sorted(u["id"] for u in list(self.data["users"].values()) if name in u["groups"])
            return {"name": name, **self.data["groups"][name], "members": members}

        @app.post("/groups/{name}/members")
        def add(name: str, m: Member, x_key: str | None = Header(None)):
            need_key(x_key, self.write_key)
            if name not in self.data["groups"]:
                raise HTTPException(404, "no such group")
            with self.lock:
                u = self.find(m.user_id)
                if name not in u["groups"]:
                    u["groups"] = sorted([*u["groups"], name])
                self.changes.append({"change_id": m.change_id, "user_id": u["id"], "group": name})
            emit("directory", "member_added", m.change_id, target=u["id"], group=name)
            return {"ok": True}

        @app.post("/tickets")
        def new_ticket(t: Ticket, x_key: str | None = Header(None)):
            need_key(x_key, self.lab_key)
            self.find(t.requester_id)
            self.data["tickets"][t.id] = t.model_dump()
            emit("directory", "ticket_opened", t.id, requester=t.requester_id)
            return {"ok": True}

        @app.get("/tickets/{tid}")
        def ticket(tid: str, x_key: str | None = Header(None)):
            need_key(x_key, self.read_key)
            if tid not in self.data["tickets"]:
                raise HTTPException(404, "no such ticket")
            return self.data["tickets"][tid]

        @app.post("/tickets/{tid}/replies")
        def reply(tid: str, r: Reply, x_key: str | None = Header(None)):
            need_key(x_key, self.read_key)
            self.replies.append({"ticket": tid, **r.model_dump()})
            emit("directory", "reply_sent", tid, template=r.template, target=r.to)
            return {"ok": True}

        @app.get("/lab/state")
        def state(x_key: str | None = Header(None)):
            need_key(x_key, self.lab_key)
            return {**self.data, "changes": self.changes, "replies": self.replies}

        @app.post("/lab/people")
        def hire(people: list[NewPerson], x_key: str | None = Header(None)):
            need_key(x_key, self.lab_key)
            for n in people:
                self.data["users"][n.id] = person(n.id, n.upn, n.name, n.dept, n.title, n.phone)
            return {"people": len(self.data["users"])}

        @app.post("/lab/reset")
        def reset(x_key: str | None = Header(None)):
            need_key(x_key, self.lab_key)
            self.reset()
            return {"ok": True}

        return app
