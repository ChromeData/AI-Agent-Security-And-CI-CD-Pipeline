"""Builds docs/ (the site) and README.md. Usage: python build/build.py

The words come from build/chapters.json and the test numbers from build/results.json.
Every topic has a "link": docs/watch/<link>/ opens the site on it, with its own title and picture.
To add a video to a topic, give it "clip" (a file name in docs/videos/, no extension), "length" ("6:10")
and four lines: "asked", "found", "did", "proof". "todo" is the number of tickets still to do.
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


def rows(d: dict) -> list[dict]:
    out = [{**d["start"], "id": "start", "ch": 0}]
    for c in d["chapters"]:
        for i, t in enumerate(c["lessons"], 1):
            r = {**t, "id": f"{c['n']}-{i}", "ch": c["n"]}
            if t.get("clip"):
                r["four"] = [t[k] for k in ("asked", "found", "did", "proof")]
            out.append(r)
    return out


def main():
    d, res = read("chapters.json"), read("results.json")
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
            ("/*DATA*/[]", js(rows(d))),
            ("/*CHAPTERS*/[]", js(chapters)),
            ("<!--FOUND-->", found),
            ("<!--FOUNDTITLE-->", html.escape(res["title"])),
            ("<!--NOTE-->", html.escape(res["note"])),
        ],
    )
    write(DOCS / "index.html", page)
    write(DOCS / ".nojekyll", "")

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
