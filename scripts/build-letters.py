#!/usr/bin/env python3
"""Build it's still love after all -- the letters labyrinth.

One file per letter, demo/letters/NNNN.md (sealed: see scripts/seal-letters.py),
with front matter:

  no:        0001                    the letter's number (also its filename)
  addressee: ███                     who it's to; usually redacted
  status:    ADDRESS UNKNOWN         UNSENT | RETURNED | READ, NO REPLY | ADDRESS UNKNOWN
  postmark:  2026-11-23 03:14        when it was written (time optional)
  distance:  2 years                 free text: how long since you last spoke
  hub:       unnamed-i               a slug from demo/letters/_hubs.json
  see-also:  [0002, 0007]            other letters, written or not yet
  note:      found folded in a…      optional framing line above the letter
  signoff:   — anonymous             optional line below it
  voice:     https://…               optional voice note (until R2 exists)
  hidden:    true                    optional: kept out of every listing

A hidden letter should have a non-numeric filename (so its URL can't be
guessed); it is still built, at /itsstillloveafterall/<filename>/, and see-also
links still reach it. Files starting with "_" are config, not letters; the
drafts/ folder is never read here.

Everything under /itsstillloveafterall/ is generated (and gitignored): CI runs
this after the blog, so committing a sealed letter is enough to publish it.

Outputs, all under itsstillloveafterall/:
  index.html                 the board index
  NNNN/index.html            one letter
  to/<hub>/index.html        one hub
  register/index.html        everyone ever addressed, folded by hub
  random/index.html          a random letter (JS), or the full list
  deadletteroffice/          ADDRESS UNKNOWN and RETURNED
  guidelines/                demo/letters/_guidelines.md
  doesnt-exist-yet/          where links to unwritten letters land
  letters.json, hubs.json    for the terminal, the random pick and the Worker
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from letters_redact import BLOCK, unsealed  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "demo" / "letters"
OUT = ROOT / "itsstillloveafterall"
BASE = "/itsstillloveafterall"
TEMPLATE = ROOT / "demo" / "template.html"
ART = ROOT / "demo" / "art" / "itsstillloveafterall.m.generated.html"

SECTION = "it's still love after all"
STATUSES = ("UNSENT", "RETURNED", "READ, NO REPLY", "ADDRESS UNKNOWN")
DEAD = ("ADDRESS UNKNOWN", "RETURNED")

esc = html.escape


# ------------------------------------------------------------------ reading

def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Same flat `key: value` reading as scripts/build-musings-index.py."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    data: dict[str, str] = {}
    for line in text[3:end].strip().splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        key, _, value = line.partition(":")
        data[key.strip()] = value.strip().strip('"').strip("'")
    body = text[end + 4:].lstrip("\n")
    return data, body


def parse_list(raw: str) -> list[str]:
    inner = (raw or "").strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    return [t.strip().strip('"').strip("'") for t in inner.split(",") if t.strip()]


def load_hubs() -> list[dict]:
    hubs = json.loads((SRC / "_hubs.json").read_text(encoding="utf-8"))
    for h in hubs:
        if not re.fullmatch(r"[a-z0-9-]+", h["slug"]):
            sys.exit(f"letters: hub slug {h['slug']!r} must be lowercase letters, digits and -")
    return hubs


def load_letters(hub_slugs: set[str]) -> list[dict]:
    letters, problems = [], []
    for path in sorted(SRC.glob("*.md")):
        if path.name.startswith("_"):
            continue
        text = path.read_text(encoding="utf-8")
        # The safety net for true redaction: a letter that still has a
        # `-word-` in it was committed without `make seal`, and building it
        # would publish what was meant to be gone.
        left = unsealed(text)
        if left:
            problems.append(f"{path.name}: unsealed redaction(s) {left[:3]} -- run `make seal`, "
                            r"or write \- for a literal hyphen")
            continue
        meta, body = parse_front_matter(text)
        slug = path.stem
        status = meta.get("status", "UNSENT").upper()
        if status not in STATUSES:
            problems.append(f"{path.name}: status {status!r} is not one of {', '.join(STATUSES)}")
        hub = meta.get("hub", "")
        if hub not in hub_slugs:
            problems.append(f"{path.name}: hub {hub!r} is not in demo/letters/_hubs.json")
        hidden = meta.get("hidden", "").lower() in ("true", "yes", "1")
        no = meta.get("no", slug)
        if not hidden and not re.fullmatch(r"\d{4}", slug):
            problems.append(f"{path.name}: a listed letter's filename is its number, e.g. 0001.md")
        letters.append({
            "slug": slug,
            "no": no,
            "addressee": meta.get("addressee", "") or BLOCK * 3,
            "status": status,
            "postmark": meta.get("postmark", ""),
            "distance": meta.get("distance", ""),
            "hub": hub,
            "see_also": parse_list(meta.get("see-also", "")),
            "note": meta.get("note", ""),
            "signoff": meta.get("signoff", ""),
            "voice": meta.get("voice", ""),
            "hidden": hidden,
            "body": body,
        })
    if problems:
        sys.exit("letters: not building --\n  " + "\n  ".join(problems))
    return letters


# ---------------------------------------------------------------- rendering

PANDOC_IN = "markdown+hard_line_breaks-raw_html-raw_attribute-yaml_metadata_block-smart"


def prepare(text: str) -> str:
    """Owner markdown, ready for pandoc.

    HTML comments go (raw_html is off, so pandoc would print them). Leading
    spaces become no-break spaces, so verse indentation survives and four of
    them don't turn a line into a code block.
    """
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return re.sub(r"(?m)^( +)", lambda m: " " * len(m.group(1)), text)


UNSAFE_URL = re.compile(r'(href|src)="\s*(?:javascript|vbscript|data):[^"]*"', re.I)


def pandoc(text: str, to: str = "html") -> str:
    out = subprocess.run(
        ["pandoc", "-f", PANDOC_IN, "-t", to, "--wrap=none"],
        input=prepare(text), capture_output=True, text=True, check=True,
    ).stdout
    # raw_html is off, but markdown links can still carry a script URL. These
    # are the owner's letters, yet a letter may one day be pasted in from
    # elsewhere: such a link keeps its text and loses its target.
    return UNSAFE_URL.sub(r'\1="#"', out) if to == "html" else out


def bars(fragment: str) -> str:
    """Wrap each run of blocks so it reads as one redaction, not as glyphs."""
    return re.sub(
        BLOCK + "+",
        lambda m: f'<span class="x" role="img" aria-label="redacted">{m.group(0)}</span>',
        fragment,
    )


LIGHTS_SCRIPT = (
    "<script>(function () { var t = 'dark';"
    " try { if (localStorage.getItem('atimetowait:letters-theme') === 'light') t = 'light'; } catch (e) {}"
    " document.documentElement.setAttribute('data-letters-theme', t); })();</script>"
)


def page(title: str, body: str, *, summary: str = "", private: bool = False) -> str:
    """A fragment inside demo/template.html (for the head, fonts and theme
    script shared with the rest of the site), minus its Site Guide."""
    args = [
        "pandoc", "-s", "-f", "markdown", "--template", str(TEMPLATE),
        "--css", "/src/reset.css", "--css", "/src/index.css", "--css", "/src/letters.css",
        "-M", "title=atimetowait",
        "-M", "subtitle=freya langley // aCadogan",
        "-M", "lang=en",
        "-M", "toc-title=Site Guide",
        "-M", f"page-title={title}",
        "-M", "bare-header=true",
        "-M", "mood=chasm",
        "-V", "bodyclass=letters-page",
        "-V", f'header-includes=<script src="/src/letters.js" defer></script>',
        # The section's own light/dark, dark unless the reader switched it
        # (the "lights" button, src/letters.js). Applied before first paint so
        # a light choice doesn't flash dark first.
        "-V", "header-includes=" + LIGHTS_SCRIPT,
    ]
    if summary:
        args += ["-M", f"summary={summary}"]
    if private:
        args += ["-M", "no-description=true"]
    if ART.exists():
        args += [f"--include-before-body={ART}"]
    shell = subprocess.run(args, input="LETTERSBODYSLOT", capture_output=True, text=True, check=True).stdout
    if "<p>LETTERSBODYSLOT</p>" not in shell:
        sys.exit("letters: demo/template.html no longer wraps $body$ the way this expects")
    # The section stands on its own: the site's Site Guide is taken off these
    # pages (the wiki sidebar is the navigation here, with one small way home).
    shell, n = re.subn(r'<details class="toc-dropdown" id="site-guide".*?</details>\n?', "", shell, flags=re.S)
    if n != 1:
        sys.exit("letters: couldn't find the Site Guide in demo/template.html to remove it")
    return shell.replace("<p>LETTERSBODYSLOT</p>", wiki(body, title))


# ------------------------------------------------------- the abandoned wiki
#
# The section presents as a wiki nobody tends any more: a sidebar with a
# broken header image, a page-tools footer whose links mostly lead nowhere,
# and a "last edited" stamp years older than the letters on the page. None of
# it is maintained, as far as a visitor can tell; the depth is in going past it.

def stale(key: str) -> tuple[int, str]:
    """A page's revision count and last-edited stamp: old, fixed per page
    (hashed from its title, so rebuilds don't change it), never updated."""
    h = int.from_bytes(hashlib.sha1(key.encode("utf-8")).digest()[:8], "big")
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    year = 2008 + h % 6
    month = months[(h >> 8) % 12]
    day = 1 + (h >> 12) % 28
    hour, minute = (h >> 20) % 24, (h >> 28) % 60
    return 2 + (h >> 36) % 37, f"{day:02d} {month} {year} {hour:02d}:{minute:02d}"


def missing(page_name: str) -> str:
    return f"{BASE}/doesnt-exist-yet/?page={esc(page_name, quote=True)}"


def sidebar() -> str:
    nav = [
        (f"{BASE}/", "main page"),
        (f"{BASE}/register/", "the register"),
        (f"{BASE}/random/", "random letter"),
        (f"{BASE}/#recent", "recent changes"),
        (f"{BASE}/deadletteroffice/", "dead letter office"),
    ]
    old = [
        (missing("forum"), "forum (archived)"),
        (missing("sandbox"), "sandbox"),
        (missing("members"), "members"),
    ]
    tools = [
        (f"{BASE}/doesnt-exist-yet/", "write a letter"),
        (f"{BASE}/guidelines/", "guidelines"),
        (missing("what links here"), "what links here"),
    ]
    block = lambda title, links: (  # noqa: E731
        f'<div class="side-block"><div class="side-heading">{title}</div><ul>'
        + "".join(f'<li><a href="{u}">{esc(t)}</a></li>' for u, t in links)
        + "</ul></div>"
    )
    return (
        '<aside class="wiki-side">'
        '<button type="button" class="lights" data-lights hidden>lights on</button>'
        '<span class="broken-img" title="chasm_header.gif">chasm_header.gif</span>'
        + block("navigation", nav) + block("old", old) + block("toolbox", tools)
        + '<p class="side-home">« <a href="/">atimetowait</a></p>'
        + "</aside>"
    )


def toolbar(key: str) -> str:
    rev, edited = stale(key)
    links = [
        (missing("edit"), "edit"), (missing("history"), "history"),
        ("#replies", "discuss (0)"), (missing("files"), "files"),
        (missing("print"), "print"), (missing("site tools"), "site tools"),
    ]
    items = " | ".join(f'<a href="{u}">{t}</a>' for u, t in links)
    return (
        f'<div class="page-tools">{items} | <a href="{missing("options")}">+ options</a></div>'
        f'<div class="page-info">page revision: {rev}, last edited: {edited}</div>'
    )


def wiki(body: str, key: str) -> str:
    return (
        f'<div class="wiki"><div class="wiki-main">\n{body}\n{toolbar(key)}\n</div>'
        f"{sidebar()}</div>"
    )


def write(rel: str, content: str) -> None:
    path = OUT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def href(letter: dict) -> str:
    return f"{BASE}/{letter['slug']}/"


def label(letter: dict) -> str:
    return f"№ {esc(letter['no'])}" if not letter["hidden"] else "№ ????"


def unwritten(no: str) -> str:
    return f"{BASE}/doesnt-exist-yet/?no={esc(no, quote=True)}"


def crumbs(*parts: str) -> str:
    trail = [f'<a href="{BASE}/">{esc(SECTION)}</a>', *parts]
    return f'<p class="crumbs">{" » ".join(trail)}</p>'


def masthead(sub: str = "") -> str:
    line = f'<p class="masthead-sub">{sub}</p>' if sub else ""
    return f'<header class="masthead"><h1><a href="{BASE}/">{esc(SECTION)}</a></h1>{line}</header>'


def ways() -> str:
    """The way back, as an old wiki gave it: one small link, easy to miss.
    (The real wayfinding is the sidebar.)"""
    return f'<p class="ways">« <a href="{BASE}/">back to main page</a></p>'


def fold(show: str, hide: str, inner: str, cls: str = "", extra: str = "") -> str:
    """SCP's collapsible block: "+ show" / "- hide" as bare text links."""
    return (
        f'<details class="fold {cls}"{extra}>'
        f'<summary><span class="fold-show">+ {show}</span>'
        f'<span class="fold-hide">- {hide}</span></summary>\n{inner}\n</details>'
    )


def docket(letter: dict, hub_name: str) -> str:
    voice = "1 voice note" if letter["voice"] else "—"
    rows = [
        ("letter", label(letter), "postmark", esc(letter["postmark"]) or "—"),
        ("addressed to", bars(esc(letter["addressee"])), "distance", esc(letter["distance"]) or "—"),
        ("status", esc(letter["status"]), "enclosed", voice),
    ]
    cells = [f"<tr><th>{a}</th><td>{b}</td><th>{c}</th><td>{d}</td></tr>" for a, b, c, d in rows]
    cells.append(f'<tr><th>hub</th><td colspan="3"><a href="{BASE}/to/{letter["hub"]}/">{esc(hub_name)}</a></td></tr>')
    return '<table class="docket">\n' + "\n".join(cells) + "\n</table>"


def session(letter: dict) -> str:
    """SCP-5789's "connect via remote session": the same letter again, as a
    terminal would print it. Plain text in a <pre>, so without JS it simply
    reads; src/letters.js types it out when opened."""
    head = (
        "connecting to the chasm…\n"
        f"LETTER {label(letter)}  TO {esc(letter['addressee'])}  STATUS {esc(letter['status'])}\n\n"
    )
    text = esc(pandoc(letter["body"], to="plain").rstrip())
    return (
        '<details class="session">\n<summary>click here to connect via remote session.</summary>\n'
        f'<pre class="session-screen" data-session>{bars(head + text)}</pre>\n'
        "</details>"
    )


def letter_page(letter: dict, hub_name: str, prev: dict | None, nxt: dict | None,
                by_slug: dict[str, dict]) -> str:
    parts = [
        masthead(),
        crumbs(f'<a href="{BASE}/to/{letter["hub"]}/">{esc(hub_name)}</a>', label(letter)),
        f'<article class="letter" data-letter="a{esc(letter["slug"], quote=True)}">',
        docket(letter, hub_name),
    ]
    if letter["note"]:
        parts.append(f'<p class="letter-note">{bars(esc(letter["note"]))}</p>')
    parts.append(f'<div class="letter-body">\n{bars(pandoc(letter["body"]))}</div>')
    if letter["signoff"]:
        parts.append(f'<p class="letter-signoff">{bars(esc(letter["signoff"]))}</p>')
    if letter["voice"]:
        src = esc(letter["voice"], quote=True)
        parts.append(
            '<details class="enclosure"><summary>voice-note</summary>'
            f'<audio controls preload="none" src="{src}"></audio></details>'
        )
    parts.append("</article>")

    if not letter["hidden"]:
        left = f'<a href="{href(prev)}" rel="prev">« {label(prev)}</a>' if prev else "«"
        right = f'<a href="{href(nxt)}" rel="next">{label(nxt)} »</a>' if nxt else "»"
        parts.append(f'<p class="walk">{left} | {label(letter)} | {right}</p>')

    if letter["see_also"]:
        items = []
        for ref in letter["see_also"]:
            target = by_slug.get(ref)
            if target:
                items.append(f'<a href="{href(target)}">{label(target)}</a>')
            else:
                items.append(f'<a class="unwritten" href="{unwritten(ref)}">№ {esc(ref)}</a>')
        parts.append(f'<p class="see-also">see also: {" · ".join(items)}</p>')

    parts.append(session(letter))
    # Replies arrive with the Worker (P1); the slot is here so it has a place.
    parts.append(f'<section class="replies" id="replies" data-target="a{esc(letter["slug"], quote=True)}" hidden></section>')
    parts.append(ways())
    return "\n".join(parts)


def letters_table(rows: list[dict], hubs_by_slug: dict[str, dict], with_hub: bool = True) -> str:
    if not rows:
        return '<p class="quiet">nothing here yet.</p>'
    head = "<tr><th>letter</th><th>to</th>" + ("<th>hub</th>" if with_hub else "") + \
           "<th>status</th><th>postmark</th></tr>"
    body = []
    for l in rows:
        hub = hubs_by_slug[l["hub"]]
        hub_cell = f'<td><a href="{BASE}/to/{l["hub"]}/">{esc(hub["name"])}</a></td>' if with_hub else ""
        body.append(
            f'<tr><td><a href="{href(l)}">{label(l)}</a></td>'
            f'<td>{bars(esc(l["addressee"]))}</td>{hub_cell}'
            f'<td>{esc(l["status"])}</td><td>{esc(l["postmark"]) or "—"}</td></tr>'
        )
    return (f'<div class="board-wrap"><table class="board">\n<thead>{head}</thead>\n<tbody>\n'
            + "\n".join(body) + "\n</tbody>\n</table></div>")


def index_page(listed: list[dict], hubs: list[dict], hubs_by_slug: dict[str, dict]) -> str:
    rows = []
    for h in hubs:
        mine = [l for l in listed if l["hub"] == h["slug"]]
        last = max((l["postmark"] for l in mine), default="")
        rows.append(
            f'<tr><td><a href="{BASE}/to/{h["slug"]}/">{esc(h["name"])}</a></td>'
            f'<td class="num">{len(mine)}</td>'
            f'<td class="num" data-replies="{h["slug"]}">—</td>'
            f'<td>{esc(last) or "—"}</td></tr>'
        )
    hubs_table = (
        '<div class="board-wrap"><table class="board hubs">\n<thead><tr><th>hub</th><th class="num">letters</th><th class="num">replies</th>'
        '<th>last postmark</th></tr></thead>\n<tbody data-hubs>\n' + "\n".join(rows) + "\n</tbody>\n</table></div>"
    )
    recent = sorted(listed, key=lambda l: (l["postmark"], l["slug"]), reverse=True)[:20]
    return "\n".join([
        masthead("open letters, shouted into the chasm."),
        '<div class="deprecated"><b>this section is no longer maintained.</b> '
        "pages may be incomplete, out of date, or missing. some links lead nowhere. "
        f'the archive was meant to move to <a class="unwritten" href="{missing("the new archive")}">the new archive</a>.</div>',
        "<h2>hubs</h2>",
        hubs_table,
        '<h2 id="recent">recent changes</h2>',
        f'<div data-recent>{letters_table(recent, hubs_by_slug)}</div>',
    ])


def hub_page(hub: dict, mine: list[dict], hubs_by_slug: dict[str, dict]) -> str:
    stub = "" if mine else (
        '<p class="stub">this hub is a stub. you can help by '
        f'<a href="{BASE}/doesnt-exist-yet/?hub={hub["slug"]}">writing a letter</a>.</p>'
    )
    return "\n".join([
        masthead(),
        crumbs(esc(hub["name"])),
        f'<h2>{esc(hub["name"])}</h2>',
        stub,
        f'<div data-hub="{hub["slug"]}">{letters_table(mine, hubs_by_slug, with_hub=False) if mine else ""}</div>',
        ways(),
    ])


def register_page(listed: list[dict], hubs: list[dict]) -> str:
    """The divine-entities list's shape: a note, then one fold per hub, each a
    dense two-column table of who was addressed and the letters to them."""
    folds = []
    for h in hubs:
        mine = [l for l in listed if l["hub"] == h["slug"]]
        by_addressee: dict[str, list[dict]] = {}
        for l in mine:
            by_addressee.setdefault(l["addressee"], []).append(l)
        if by_addressee:
            rows = "\n".join(
                f'<tr><td>{bars(esc(name))}</td><td>'
                + ", ".join(f'<a href="{href(l)}">{label(l)}</a>' for l in ls)
                + "</td></tr>"
                for name, ls in sorted(by_addressee.items())
            )
            table = f'<div class="board-wrap"><table class="board register-table">\n<thead><tr><th>addressed to</th><th>letters</th></tr></thead>\n<tbody>\n{rows}\n</tbody>\n</table></div>'
        else:
            table = '<p class="quiet">no one yet.</p>'
        folds.append(
            f'<p class="register-hub">{esc(h["name"])} <span class="quiet">({len(by_addressee)})</span></p>\n'
            + fold("show block", "hide block", table, "register-fold", f' data-hub="{h["slug"]}"')
        )
    return "\n".join([
        masthead(),
        crumbs("the register"),
        "<h2>the register</h2>",
        '<p class="register-note">everyone a letter here was ever written to, folded by hub. '
        "most of the names are gone; the outline stays.</p>",
        *folds,
        ways(),
    ])


def random_page(listed: list[dict], hubs_by_slug: dict[str, dict]) -> str:
    return "\n".join([
        masthead(),
        crumbs("a random letter"),
        '<p class="quiet" data-random>dropping a letter into the chasm…</p>',
        "<noscript>",
        "<p>pick one yourself:</p>",
        letters_table(listed, hubs_by_slug),
        "</noscript>",
        ways(),
    ])


def dead_letter_page(listed: list[dict], hubs_by_slug: dict[str, dict]) -> str:
    dead = [l for l in listed if l["status"] in DEAD]
    return "\n".join([
        masthead(),
        crumbs("dead letter office"),
        "<h2>dead letter office</h2>",
        '<p class="quiet">address unknown, or returned to sender.</p>',
        f"<div data-dead>{letters_table(dead, hubs_by_slug)}</div>",
        ways(),
    ])


def guidelines_page(text: str) -> str:
    rendered = pandoc(text).strip()
    return "\n".join([
        masthead(),
        crumbs("guidelines"),
        "<h2>guidelines</h2>",
        f'<div class="guidelines">{rendered}</div>' if rendered else "",
        ways(),
    ])


def doesnt_exist_page(guidelines: str, hubs: list[dict]) -> str:
    """This Page Doesn't Exist Yet's trick: the place you write a letter is
    the page you land on when you follow a link to one nobody has written."""
    rendered = pandoc(guidelines).strip()
    hub_options = "\n".join(f'<option value="{h["slug"]}">{esc(h["name"])}</option>' for h in hubs)
    status_options = "\n".join(f"<option>{esc(s)}</option>" for s in STATUSES)
    return "\n".join([
        masthead(),
        '<div class="missing">',
        '<h2 data-missing-title>this letter doesn\'t exist yet.</h2>',
        "<p>before you write it:</p>",
        f'<div class="guidelines">{rendered}</div>' if rendered else
        f'<p class="quiet">(the <a href="{BASE}/guidelines/">guidelines</a> are still being written.)</p>',
        "</div>",
        '<details class="compose">',
        "<summary>if you still wish to write it, click here.</summary>",
        '<form class="compose-form" method="post" action="' + BASE + '/api/letters">',
        '<fieldset disabled data-compose>',
        '<label>addressed to <input name="addressee" size="26" autocomplete="off" placeholder="-their name-"></label>',
        f'<label>hub <select name="hub">{hub_options}</select></label>',
        f'<label>status <select name="status">{status_options}</select></label>',
        '<label>distance <input name="distance" size="18" autocomplete="off"></label>',
        '<label>the letter <textarea name="body" cols="58" rows="9"></textarea></label>',
        '<label>name <input name="name" size="20" autocomplete="off" placeholder="anonymous"></label>',
        '<p class="form-help">wrap -anything- in hyphens and it is gone for good. name#secret gives a tripcode.</p>',
        "<button type=\"submit\">shout it</button>",
        "</fieldset>",
        '<p class="quiet" data-compose-note>the chasm isn\'t open to letters yet.</p>',
        "</form>",
        "</details>",
        ways(),
    ])


# --------------------------------------------------------------------- main

def main() -> None:
    hubs = load_hubs()
    hubs_by_slug = {h["slug"]: h for h in hubs}
    letters = load_letters(set(hubs_by_slug))
    by_slug = {l["slug"]: l for l in letters}
    listed = [l for l in letters if not l["hidden"]]
    guidelines = (SRC / "_guidelines.md").read_text(encoding="utf-8") if (SRC / "_guidelines.md").exists() else ""

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()

    title = SECTION
    write("index.html", page(title, index_page(listed, hubs, hubs_by_slug), summary="open letters, shouted into the chasm."))

    for h in hubs:
        mine = sorted((l for l in listed if l["hub"] == h["slug"]), key=lambda l: l["slug"])
        write(f"to/{h['slug']}/index.html", page(f"{h['name']} – {title}", hub_page(h, mine, hubs_by_slug)))
        for i, l in enumerate(mine):
            prev = mine[i - 1] if i > 0 else None
            nxt = mine[i + 1] if i + 1 < len(mine) else None
            write(f"{l['slug']}/index.html",
                  page(f"№ {l['no']} – {title}", letter_page(l, h["name"], prev, nxt, by_slug), private=True))

    for l in letters:
        if l["hidden"]:
            write(f"{l['slug']}/index.html",
                  page(title, letter_page(l, hubs_by_slug[l["hub"]]["name"], None, None, by_slug), private=True))

    write("register/index.html", page(f"the register – {title}", register_page(listed, hubs)))
    write("random/index.html", page(f"a random letter – {title}", random_page(listed, hubs_by_slug)))
    write("deadletteroffice/index.html", page(f"dead letter office – {title}", dead_letter_page(listed, hubs_by_slug)))
    write("guidelines/index.html", page(f"guidelines – {title}", guidelines_page(guidelines)))
    write("doesnt-exist-yet/index.html", page(f"doesn't exist yet – {title}", doesnt_exist_page(guidelines, hubs)))

    write("letters.json", json.dumps([
        {"no": l["no"], "href": href(l), "addressee": l["addressee"], "hub": l["hub"],
         "status": l["status"], "postmark": l["postmark"]}
        for l in listed
    ], ensure_ascii=False, indent=1) + "\n")
    write("hubs.json", json.dumps(hubs, ensure_ascii=False, indent=1) + "\n")

    hidden = len(letters) - len(listed)
    print(f"letters: {len(listed)} listed{f', {hidden} hidden' if hidden else ''}, {len(hubs)} hubs")


if __name__ == "__main__":
    main()
