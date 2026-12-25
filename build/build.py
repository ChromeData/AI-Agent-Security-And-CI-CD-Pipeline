"""Builds docs/ (the site) and README.md. Usage: python build/build.py

The words come from build/chapters.json and the test numbers from build/results.json.
Every topic has a "link": docs/watch/<link>/ opens the site on it, with its own title and picture.
To add a video to a topic, give it "clip" (a file name in docs/videos/, no extension), "length" ("6:10")
and four lines: "asked", "found", "did", "proof".
build/tickets.json holds every ticket. The All Tickets page and the "to do" counts both come from it.
"""

import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REPO = "https://github.com/ChromeData/AI-Agent-Security-And-CI-CD-Pipeline"
SITE = "https://chromedata.github.io/AI-Agent-Security-And-CI-CD-Pipeline/"
NAME = "AI Agent Security And CI/CD Pipeline: A Help Desk AI That Can Ask But Can't Act"
BUTTONS = {
    "prompt-injection": "Prompt Injection",
    "agent-identity": "AI Agent Identity",
    "github-actions": "GitHub Actions",
    "terraform-aws": "Terraform",
    "argo-cd": "Argo CD",
}


# Only for the All Tickets page. Everything else comes from the template.
TICKETS_CSS = """main{display:block}header nav{align-self:end}section{border-top:1px solid var(--line);padding:18px 0 10px}section h2{margin:0 0 4px}section>p{margin:0 0 14px;color:var(--soft)}
.topics{columns:2;column-gap:44px}.topic{break-inside:avoid;padding:6px 10px 12px;margin-inline:-10px;border-radius:8px;scroll-margin-top:16px}.topic:target{background:color-mix(in srgb,var(--ink) 8%,transparent)}
.topic h3{display:flex;justify-content:space-between;align-items:baseline;gap:14px;margin:0;font-size:16px;font-weight:700;color:var(--ink)}.topic h3 a{padding:8px 0}.topic small{flex:none;font-size:14px;font-weight:500;color:var(--soft)}
.topic ul{list-style:none;margin:0;padding:0}.topic li{display:grid;grid-template-columns:20px minmax(0,1fr) auto;gap:4px;padding:4px 0;line-height:1.35}.star{color:light-dark(#11713f,#8ff0bd)}
footer{margin-top:14px;border-top:1px solid var(--line);padding-top:14px}@media(max-width:760px){.topics{columns:1}}
"""


def read(name: str):
    return json.loads((ROOT / "build" / name).read_text(encoding="utf-8"))


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def js(x) -> str:
    return json.dumps(x, ensure_ascii=False).replace("</", "<\\/")


def swap(page: str, pairs: list[tuple[str, str]]) -> str:
    for old, new in pairs:
        assert page.count(old) == 1, f"{old!r} is there {page.count(old)} times, wanted 1"
        page = page.replace(old, new)
    return page


def check(d: dict):
    topics = [t for c in d["chapters"] for t in c["lessons"]]
    links = [x["link"] for x in topics + d["chapters"]]
    assert len(set(links)) == len(links), "two pages share a link"
    assert set(BUTTONS) <= set(links), "a button points nowhere"
    for t in [d["start"], *topics]:
        assert (DOCS / "thumbs" / f"{t['thumb']}.jpg").exists(), t["thumb"]
        if t.get("clip"):
            assert (DOCS / "videos" / f"{t['clip']}.mp4").exists(), t["clip"]
    for c in d["chapters"]:
        for k in c["code"]:
            assert (ROOT / k["folder"]).is_dir(), k["folder"]


def by_topic(d: dict, tickets: list[dict]) -> dict[str, list[dict]]:
    out = {f"{c['n']}-{i}": [] for c in d["chapters"] for i in range(1, len(c["lessons"]) + 1)}
    for t in tickets:
        out[t["topic"]].append(t)
    assert all(out.values()), "a topic has no tickets"
    return out


def rows(d: dict, tickets: dict[str, list[dict]]) -> list[dict]:
    out = [{**d["start"], "id": "start", "ch": 0}]
    for c in d["chapters"]:
        for i, t in enumerate(c["lessons"], 1):
            r = {**t, "id": f"{c['n']}-{i}", "ch": c["n"]}
            r["total"] = len(tickets[r["id"]])
            r["todo"] = sum(not x["done"] for x in tickets[r["id"]])
            if t.get("clip"):
                r["four"] = [t[k] for k in ("asked", "found", "did", "proof")]
            out.append(r)
    return out


def tickets_page(page: str, d: dict, tickets: dict[str, list[dict]]):
    """Every ticket by name, under its topic. Starred ones are on video and come first."""
    body = ""
    for c in d["chapters"]:
        body += (
            f'<section><h2>{html.escape(c["title"])}</h2><p>{html.escape(c["line"])}</p><div class="topics">'
        )
        for i, t in enumerate(c["lessons"], 1):
            mine = sorted(tickets[f"{c['n']}-{i}"], key=lambda x: not x["star"])
            left = sum(not x["done"] for x in mine)
            body += f'<div class="topic" id="{t["link"]}"><h3><a href="watch/{t["link"]}/">{html.escape(t["title"])}</a>'
            body += f"<small>{f'{left} to do' if left else 'Done'}</small></h3><ul>"
            for x in mine:
                star = (
                    '<span class="star" role="img" aria-label="On video">★</span>'
                    if x["star"]
                    else "<span></span>"
                )
                done = "<small>Done</small>" if x["done"] else ""
                body += f"<li>{star}<span>{html.escape(x['title'])}</span>{done}</li>"
            body += "</ul></div>"
        body += "</div></section>"
    everything = [x for mine in tickets.values() for x in mine]
    text = f"{len(everything)} tickets, sorted by chapter and topic."
    if any(x["star"] for x in everything):
        text += " A star marks the ones on video."
    head, rest = page.split("<main>", 1)
    foot = re.search(r"<footer>.*?</footer>", rest, re.DOTALL)[0]
    code = re.search(r'<nav>.*?(<a href="https://github.com/.*?</a>)</nav>', head, re.DOTALL)[1]
    header = f'<header><div><h1>All Tickets</h1><p>{text}</p></div><nav><a href="./">Back To The Lab</a>{code}</nav></header>'
    head = re.sub(r"<header>.*?</header>", lambda m: header, head, flags=re.DOTALL)
    head = re.sub(
        r'(<meta (?:name|property)="(?:og:)?description" content=")[^"]*', lambda m: m[1] + text, head
    )
    head = swap(
        head,
        [
            ('<meta charset="utf-8">', '<meta charset="utf-8"><base href="../">'),
            (
                f"<title>{NAME}</title>",
                "<title>All Tickets | Michael Williams, AI Security And CI/CD Lab</title>",
            ),
            (f'og:title" content="{NAME}"', 'og:title" content="All Tickets"'),
            (f'og:url" content="{SITE}"', f'og:url" content="{SITE}tickets/"'),
            ("</style>", TICKETS_CSS + "</style>"),
        ],
    )
    write(DOCS / "tickets" / "index.html", f"{head}<main>{body}</main>{foot}</div></body></html>\n")


def main():
    d, res = read("chapters.json"), read("results.json")
    tickets = by_topic(d, read("tickets.json"))
    check(d)
    found = "".join(f"<div><dt>{html.escape(a)}</dt><dd>{html.escape(b)}</dd></div>" for a, b in res["rows"])
    chapters = [
        {k: c[k] for k in ("n", "title", "why", "tools")}
        | {"code": [{"title": k["title"], "url": f"{REPO}/tree/main/{k['folder']}"} for k in c["code"]]}
        for c in d["chapters"]
    ]
    page = swap(
        (ROOT / "build" / "template.html").read_text(encoding="utf-8"),
        [
            ("/*DATA*/[]", js(rows(d, tickets))),
            ("/*CHAPTERS*/[]", js(chapters)),
            ("<!--FOUND-->", found),
            ("<!--FOUNDTITLE-->", html.escape(res["title"])),
            ("<!--NOTE-->", html.escape(res["note"])),
        ],
    )
    write(DOCS / "index.html", page)
    write(DOCS / ".nojekyll", "")
    tickets_page(page, d, tickets)

    # One address per topic and per chapter, to send with a resume. Same page, opened on that spot.
    shutil.rmtree(DOCS / "watch", ignore_errors=True)
    spots = []
    for c in d["chapters"]:
        spots.append((c["link"], f"{c['n']}-1", c["title"], c["line"], c["lessons"][0]["thumb"]))
        for i, t in enumerate(c["lessons"], 1):
            spots.append((t["link"], f"{c['n']}-{i}", t["title"], t["show"], t["thumb"]))
    for link, spot, title, text, thumb in spots:
        name = html.escape(f"{title} | Michael Williams, AI Security And CI/CD Lab")
        p = swap(
            page,
            [
                ('<meta charset="utf-8">', '<meta charset="utf-8"><base href="../../">'),
                (f"<title>{NAME}</title>", f"<title>{name}</title>"),
                (f'og:title" content="{NAME}"', f'og:title" content="{name}"'),
                (f'og:url" content="{SITE}"', f'og:url" content="{SITE}watch/{link}/"'),
                (f"{SITE}player.jpg", f"{SITE}thumbs/{thumb}.jpg"),
                ('const START="start"', f'const START="{spot}"'),
            ],
        )
        words = html.escape(text)
        p = re.sub(
            r'(<meta (?:name|property)="(?:og:)?description" content=")[^"]*', lambda m, w=words: m[1] + w, p
        )
        write(DOCS / "watch" / link / "index.html", p)

    readme(d, res)
    print(len(d["chapters"]), "chapters,", len(spots) - len(d["chapters"]), "topics")


def readme(d: dict, res: dict):
    seen = "\n\n".join(
        f"**[{c['title']}]({SITE}watch/{c['link']}/)**<br>\n"
        + ", ".join(t["label"] for t in c["lessons"])
        + f"<br>\n*{c['tools']}*"
        for c in d["chapters"]
    )
    quick = "\n".join(
        f'<a href="{SITE}watch/{k}/"><img src="docs/buttons/{k}.png" alt="{v}" height="40"></a>'
        for k, v in BUTTONS.items()
    )
    code = "\n".join(f"- [{k['title']}]({k['folder']})" for c in d["chapters"] for k in c["code"])
    found = "\n".join(f"- **{a}** {b}" for a, b in res["rows"])
    write(
        ROOT / "README.md",
        f"""# {NAME}

**Michael Williams** · AI Security · CI/CD · Identity And Access Management (IAM) · **Open to remote roles**<br>
**Certified:** SC-300 · Security+ · Network+ · AWS Machine Learning Engineer<br>
[LinkedIn](https://www.linkedin.com/in/michael-williams-21938325a) · [michaelladorian@outlook.com](mailto:michaelladorian@outlook.com)

[![It asks for access. Who says no? Watch the lab.](docs/player.jpg)]({SITE})

{quick}

## The Lab

I'm Michael. This is an AI help desk agent I designed for a simulated hospital, and the pipeline that tests and releases it. The AI can **ask** for a change, but it can't **make** one. Rules check every request, a person approves it, and one small program holds the only write access.

Each video takes one ticket: what broke, how I fixed it, and the proof it worked.

## What You'll See

{seen}

Every ticket is listed on the [All Tickets page]({SITE}tickets/).

## The Code

{code}

## {res["title"]}

{found}

{res["note"]}

## Run It

You need Docker, Python 3.12 or newer, and uv.

```
uv sync
uv run python scripts/tools.py
docker build -t agentdesk:dev .
uv run python -m sim up
```

- **Attack it:** `uv run python -m attacks.score`
- **Switch a control off and watch it fail:** `uv run python -m attacks.score --off safe_groups`
- **Check the AI is locked in:** `uv run python -m sim.locked_in`
- **Break something on purpose:** `uv run python -m sim drill F08`
- **Break something you don't know about:** `uv run python -m sim blind`

## How I Built It

I made the design decisions and built it with an AI coding assistant.
""",
    )


if __name__ == "__main__":
    main()
