"""Makes docs/tickets/index.html: the completed tickets by chapter, with video thumbnails and filters.

build.py calls make(). A ticket's thumbnail is docs/videos/<clip>.jpg if you add one, or else its topic's picture.
"""

import html
import re
from pathlib import Path


def options(first: str, pairs: list[tuple[str, str]]) -> str:
    rest = "".join(f'<option value="{v}">{html.escape(t)}</option>' for v, t in pairs)
    return f'<option value="">{first}</option>{rest}'


def table_row(x: dict, c: dict, lesson: dict, video: dict | None) -> str:
    title = html.escape(x["title"])
    watch = ""
    if video:
        watch = (
            f'<button class="play" aria-expanded="false" aria-label="Play the video: {title}" data-clip="{video["clip"]}">'
            f'<img src="{video["picture"]}" alt="" width="54" height="36" loading="lazy"><i></i></button>'
            f"<small>{video['length']}</small>"
        )
    star = '<span class="star" role="img" aria-label="Main ticket">\u2605</span>' if x["star"] else ""
    return (
        f'<tr data-chapter="{c["link"]}" data-topic="{lesson["link"]}"{" data-star" * x["star"]}{" data-video" * bool(video)}>'
        f'<td class="name">{star}<b>{title}</b></td>'
        f'<td class="top"><a href="watch/{lesson["link"]}/">{html.escape(lesson["title"])}</a></td>'
        f'<td class="vid">{watch}</td></tr>'
    )


def make(
    page: str, chapters: list, done: dict, videos: dict, site: str, name: str, who: str, docs: Path
) -> str:
    """page is the finished main page, done maps "1-2" to that topic's completed tickets."""
    rows, used, topics = "", [], []
    for c in chapters:
        count = sum(len(done[f"{c['n']}-{i}"]) for i, _ in enumerate(c["lessons"], 1))
        if count:
            used.append((c["link"], c["title"]))
            rows += (
                f'<tr class="group" data-group="{c["link"]}"><th colspan="3" scope="colgroup">'
                f"{html.escape(c['title'])}<span>{count}</span></th></tr>"
            )
        for i, lesson in enumerate(c["lessons"], 1):
            mine = sorted(done[f"{c['n']}-{i}"], key=lambda x: not x["star"])
            if mine:
                topics.append((lesson["link"], lesson["title"], c["link"]))
            for x in mine:
                video = videos.get(x["id"])
                if video:
                    own = f"videos/{video['clip']}.jpg"
                    video = {
                        **video,
                        "picture": own if (docs / own).exists() else f"thumbs/{lesson['thumb']}.jpg",
                    }
                rows += table_row(x, c, lesson, video)
    total = sum(map(len, done.values()))
    text = f"{total} completed ticket{'s' * (total != 1)}. Pick one with a video to watch it."
    if not videos:
        text = f"{total} completed ticket{'s' * (total != 1)}."
    if not total:
        text = "Every ticket I close goes here, with its video."
    heads = '<th class="name">Ticket</th><th class="top">Topic</th><th class="vid">Video</th>'
    filters = ""
    if total:
        picks = "".join(
            f'<option value="{v}" data-chapter="{c}">{html.escape(t)}</option>' for v, t, c in topics
        )
        filters = (
            '<form class="filters" role="search"><input type="search" id="find" placeholder="Search tickets" aria-label="Search tickets">'
            f'<select id="chapter" aria-label="Chapter">{options("All chapters", used)}</select>'
            f'<select id="topic" aria-label="Topic"><option value="">All topics</option>{picks}</select>'
            '<label><input type="checkbox" id="star">\u2605 Main tickets</label>'
            '<label><input type="checkbox" id="video">With video</label>'
            '<button type="reset">Clear</button><output id="count"></output></form>'
        )
    empty = "No tickets match. Press Clear to see them all." if total else "No tickets are posted here yet."
    body = (
        f'{filters}<table><thead><tr>{heads}</tr></thead><tbody>{rows}<tr class="none"{" hidden" * bool(total)}>'
        f'<td colspan="3">{empty}</td></tr></tbody></table>'
    )
    head, rest = page.split("<main>", 1)
    foot = re.search(r"<footer>.*?</footer>", rest, re.DOTALL)[0]
    code = re.search(r'<nav>.*?(<a href="https://github.com/.*?</a>)</nav>', head, re.DOTALL)[1]
    top = f'<header><div><h1>All Tickets</h1><p>{text}</p></div><nav><a href="./">Back To The Lab</a>{code}</nav></header>'
    head = re.sub(r"<header>.*?</header>", lambda m: top, head, flags=re.DOTALL)
    head = re.sub(
        r'(<meta (?:name|property)="(?:og:)?description" content=")[^"]*', lambda m: m[1] + text, head
    )
    for old, new in (
        ('<meta charset="utf-8">', '<meta charset="utf-8"><base href="../">'),
        (f"<title>{name}</title>", f"<title>All Tickets | {who}</title>"),
        (f'og:title" content="{name}"', 'og:title" content="All Tickets"'),
        (f'og:url" content="{site}"', f'og:url" content="{site}tickets/"'),
        ("</style>", CSS + "</style>"),
    ):
        assert head.count(old) == 1, old
        head = head.replace(old, new)
    return f"{head}<main>{body}</main>{foot}</div>{JS if total else ''}</body></html>\n"


CSS = """main{display:block}header nav{align-self:end}[hidden]{display:none!important}.sr{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.filters{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px;font-size:14px}
.filters input[type=search],.filters select,.filters button,.filters label{font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);border-radius:6px;height:36px;padding:0 10px}
.filters input[type=search]{flex:1 1 170px;max-width:240px}.filters select{max-width:210px}.filters button,.filters label{cursor:pointer}.filters label{display:flex;align-items:center;gap:7px;white-space:nowrap}.filters label:has(:checked){border-color:var(--ink)}.filters label input{margin:0;accent-color:var(--ink)}
#count{margin-inline-start:auto;color:var(--soft);font-variant-numeric:tabular-nums}
table{width:100%;table-layout:fixed;border-collapse:collapse;font-size:14px;line-height:1.3;border:1px solid var(--line)}
th,td{text-align:start;padding:5px 10px;border:solid var(--line);border-width:0 0 1px 1px}th{position:sticky;top:0;z-index:1;background:color-mix(in srgb,var(--ink) 7%,var(--bg));font-size:13px;font-weight:700}
.vid{width:128px}td.vid{white-space:nowrap}.top{width:29%}td.name{position:relative;padding-inline-start:32px}th.name{padding-inline-start:32px}.name b{font-weight:600}.star{position:absolute;inset-inline-start:11px;color:light-dark(#11713f,#8ff0bd)}
.group th{position:static;padding:16px 10px 7px;font-size:16px;background:none}.group span{margin-inline-start:9px;color:var(--soft);font-weight:400;font-size:14px;font-variant-numeric:tabular-nums}
tr[data-topic]{height:46px}tr[data-topic] td{padding-block:4px}tr[data-video]{cursor:pointer}tbody tr[data-topic]:hover,tr.on{background:color-mix(in srgb,var(--ink) 6%,transparent)}
.play{position:relative;display:inline-block;vertical-align:middle;padding:0;border:0;border-radius:4px;overflow:hidden;background:#0b0b0b;cursor:pointer;width:54px;height:36px}.play img{display:block;width:100%;height:100%;object-fit:cover}
.play i{position:absolute;inset:0;margin:auto;width:20px;height:20px;border-radius:50%;background:#000b}.play i::after{content:"";position:absolute;inset:5px 0 0 7px;width:0;height:0;border:solid transparent;border-width:5px 0 5px 8px;border-left-color:#fff}
.play[aria-expanded=true] i::after{inset:6px;width:8px;height:8px;border:0;background:#fff}.vid small{margin-inline-start:9px;font-size:13px;font-variant-numeric:tabular-nums}
.none td{padding:44px 16px;text-align:center;font-size:16px;color:var(--soft)}.open td{padding:12px}.open .stage{max-width:900px;margin:auto}
footer{margin-top:20px;border-top:1px solid var(--line);padding-top:14px}
@media(max-width:760px){.filters input[type=search]{max-width:none;flex-basis:100%}.filters select{flex:1 1 45%;max-width:none}.filters>*{height:44px!important}#count{height:auto!important}
thead{display:none}tr[data-topic]{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:1px 12px;align-content:center;height:80px;padding:0 10px 0 0;border-bottom:1px solid var(--line)}tr[data-topic] td{border:0;padding-block:0;width:auto}
.group,.group th,.open,.open td,.none,.none td{display:block}tr[data-topic] .vid{grid-area:1/2/3/3;align-self:center;text-align:center;padding:0}tr[data-topic] .vid small{display:block;margin:2px 0 0}.name{grid-area:1/1}tr[data-topic] .top{grid-area:2/1;padding-inline-start:32px}.top a{color:var(--soft)}.name b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}.open td{padding:8px}}
"""
JS = """<script>
const $=i=>document.getElementById(i),rows=[...document.querySelectorAll('tr[data-topic]')],groups=document.querySelectorAll('.group'),none=document.querySelector('.none');
const close=()=>{document.querySelector('.open')?.remove();document.querySelector('tr.on')?.classList.remove('on');document.querySelector('.play[aria-expanded=true]')?.setAttribute('aria-expanded',false)};
const show=()=>{const q=$('find').value.trim().toLowerCase(),c=$('chapter').value;let n=0;
for(const o of $('topic').options)o.hidden=o.disabled=!!(c&&o.value&&o.dataset.chapter!==c);
if($('topic').selectedOptions[0].disabled)$('topic').value='';const t=$('topic').value;
for(const r of rows){r.hidden=!((!c||r.dataset.chapter===c)&&(!t||r.dataset.topic===t)&&(!$('star').checked||'star' in r.dataset)&&(!$('video').checked||'video' in r.dataset)&&(!q||r.textContent.toLowerCase().includes(q)));n+=!r.hidden}
for(const g of groups){const k=rows.filter(r=>!r.hidden&&r.dataset.chapter===g.dataset.group).length;g.hidden=!k;g.querySelector('span').textContent=k}
if(document.querySelector('tr.on')?.hidden)close();none.hidden=n>0;$('count').textContent=n+' of '+rows.length};
const f=document.querySelector('.filters');f.oninput=show;f.onsubmit=e=>e.preventDefault();f.onreset=()=>setTimeout(show);
// The lab page links here as tickets/#topic.
const spot=()=>{const h=location.hash.slice(1);if([...$('topic').options].some(o=>o.value&&o.value===h)){f.reset();$('topic').value=h}show()};addEventListener('hashchange',spot);spot();
// Pressing a ticket opens its video under it and plays it. Pressing it again, or another one, closes it.
document.querySelector('tbody').onclick=e=>{const r=e.target.closest('tr[data-video]');if(!r||e.target.closest('a'))return;const was=r.classList.contains('on');close();if(was)return;
const b=r.querySelector('.play'),o=document.createElement('tr'),d=document.createElement('td'),s=document.createElement('div'),v=document.createElement('video');
o.className='open';d.colSpan=3;s.className='stage';Object.assign(v,{src:'videos/'+b.dataset.clip+'.mp4',poster:b.firstChild.src,controls:true,playsInline:true});v.setAttribute('aria-label',r.querySelector('.name b').textContent);
s.append(v);d.append(s);o.append(d);r.after(o);r.classList.add('on');b.setAttribute('aria-expanded',true);v.play().catch(()=>{});s.scrollIntoView({block:'nearest'})};
</script>"""
