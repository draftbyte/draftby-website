#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent) per DraftByte's AI policy; self-reported, pending human review.
"""DraftByte project-showcase static site generator (Python stdlib only).

Usage:
  python3 generate.py --snapshot data/snapshot.json --out docs   # offline mode
  python3 generate.py --fetch --out docs                          # live GitHub API

Reads site.yml, merges GitHub API data (committed snapshot or live fetch),
and writes index.html, about.html, contact.html, style.css and
projects/<slug>.html into --out (default: docs/, which GitHub Pages serves).

site.yml is parsed by a deliberately narrow reader (see parse_site_yaml): the
file is human-edited with a fixed shape, so a full YAML parser is unnecessary.
"""

import argparse
import html
import json
import os
import re
import shutil
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = SITE_DIR / "templates"
DEFAULT_OUT = SITE_DIR / "docs"
GITHUB_API = "https://api.github.com"
TIMEOUT_S = 30
USER_AGENT = "draftbyte-showcase-generator/1.0"

CATEGORIES = ("CLI Tools", "Web Templates", "Utilities")
NAV = (("", "Home"), ("projects", "Projects"), ("about", "About"), ("contact", "Contact"))

STATUS_CLASSES = {
    "released": "status-released",
    "beta": "status-beta",
    "draft": "status-draft",
    "wip": "status-draft",
    "planned": "status-planned",
}

ICONS = {
    "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
    "layout": ('<rect x="3" y="4" width="18" height="16" rx="2"/>'
               '<line x1="3" y1="10" x2="21" y2="10"/><line x1="10" y1="10" x2="10" y2="20"/>'),
    "wrench": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.5-2.5 2.6-2.6z"/>',
    "db": ('<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
           '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>'),
}
CATEGORY_ICONS = {"CLI Tools": "terminal", "Web Templates": "layout", "Utilities": "wrench"}

# Inline SVG favicon: dark rounded square, light "D" glyph. Data URI, no extra file.
FAVICON_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
               "<rect width='32' height='32' rx='7' fill='#1a1c1e'/>"
               "<path d='M10 8h6.5a8 8 0 0 1 0 16H10z' fill='none' stroke='#faf9f7' stroke-width='2.6'/>"
               "</svg>")
FAVICON = "data:image/svg+xml," + FAVICON_SVG.replace("#", "%23").replace("<", "%3C").replace(">", "%3E").replace("'", "%27")


# ---------------------------------------------------------------------------
# Minimal YAML reader for the fixed site.yml shape.
# Supports: 2-space indentation, scalars, lists ("- item" and "- key: value"),
# inline comments, quoted strings, and | / > block scalars.
# ---------------------------------------------------------------------------
def _strip_comment(line):
    out, in_s = [], None
    for ch in line:
        if in_s:
            out.append(ch)
            if ch == in_s:
                in_s = None
        elif ch in "\"'":
            in_s = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _parse_scalar(v):
    v = v.strip()
    if not v:
        return ""
    if v[0] == v[-1] and len(v) >= 2 and v[0] in "\"'":
        return v[1:-1]
    return v


def _parse_value(v):
    """Scalars plus one extension: inline lists like [A, B, C] (used by categories)."""
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        return [_parse_scalar(item) for item in inner.split(",")] if inner else []
    return _parse_scalar(v)


def _finish_block(block, style):
    key, holder, _block_style, lines = block
    nonempty = [ln for ln in lines if ln.strip()]
    min_ind = min((len(ln) - len(ln.lstrip(" ")) for ln in nonempty), default=0)
    dedented = [ln[min_ind:] if ln.strip() else "" for ln in lines]
    text_val = "\n".join(dedented).strip("\n")
    if style == ">":
        text_val = re.sub(r"\n(?=\S)", " ", text_val)
    holder[key] = text_val


def parse_site_yaml(text):
    """Parse site.yml into {"site": {...}, "categories": [...], "projects": [...]}."""
    root = {}
    stack = [(-1, root)]
    current_item = None
    block = None  # [key, holder, style, lines]
    block_indent = -1

    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        content = line.strip()

        if block is not None:
            if indent > block_indent:
                block[3].append(raw)
                continue
            _finish_block(block, block[2])
            block = None

        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if content.startswith("- "):
            rest = content[2:].strip()
            if isinstance(parent, list):
                if ":" in rest and not rest.startswith(('"', "'")):
                    item = {}
                    parent.append(item)
                    current_item = item
                    k, _, v = rest.partition(":")
                    item[_parse_scalar(k)] = _parse_scalar(v)
                    stack.append((indent + 1, item))
                else:
                    parent.append(_parse_scalar(rest))
                    current_item = None
            continue

        if ":" in content:
            k, _, v = content.partition(":")
            k = _parse_scalar(k)
            v = v.strip()
            if v in ("|", ">", "|-", ">-", "|+", ">+"):
                holder = parent if isinstance(parent, dict) else current_item
                block = [k, holder, v[0], []]
                block_indent = indent
                continue
            if v == "":
                child = [] if k in ("projects", "notes", "categories", "lab") else {}
                if isinstance(parent, dict):
                    parent[k] = child
                elif current_item is not None:
                    current_item[k] = child
                stack.append((indent, child))
            else:
                if isinstance(parent, dict):
                    parent[k] = _parse_value(v)
                elif current_item is not None:
                    current_item[k] = _parse_value(v)

    if block is not None:
        _finish_block(block, block[2])
    if isinstance(root.get("projects"), dict):
        root["projects"] = list(root["projects"].values())
    return root


# ---------------------------------------------------------------------------
# GitHub API fetch (--fetch only; offline-safe pure functions are unit-tested)
# ---------------------------------------------------------------------------
def github_request(path, token=None, accept="application/vnd.github+json"):
    url = path if path.startswith("http") else GITHUB_API + path
    req = urllib.request.Request(url, headers={
        "Accept": accept,
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    token = token or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer %s" % token)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_repo_payload(repo_json, releases_json):
    """Extract snapshot fields from GitHub API payloads. Pure function."""
    releases = releases_json or []
    latest = None
    for rel in releases:
        if not rel.get("draft"):
            latest = rel
            break
    return {
        "description": (repo_json.get("description") or "").strip(),
        "topics": list(repo_json.get("topics") or []),
        "stars": int(repo_json.get("stargazers_count") or 0),
        "pushed_at": repo_json.get("pushed_at") or "",
        "latest_release": {
            "tag": (latest.get("tag_name") or "") if latest else "",
            "date": (latest.get("published_at") or "")[:10] if latest else "",
            "url": (latest.get("html_url") or "") if latest else "",
        },
    }


def fetch_snapshot(repo_slugs, token=None):
    snapshot = {}
    for slug in repo_slugs:
        owner, name = slug.split("/", 1)
        repo_json = github_request("/repos/%s/%s" % (owner, name), token)
        releases_json = github_request("/repos/%s/%s/releases" % (owner, name), token)
        snapshot[slug] = parse_repo_payload(repo_json, releases_json)
    return snapshot


def fetch_readme(repo, token=None):
    """Fetch the raw README of a repository. Returns text or None on any failure."""
    try:
        url = "%s/repos/%s/readme" % (GITHUB_API, repo)
        req = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github.raw",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
        })
        token = token or os.environ.get("GITHUB_TOKEN")
        if token:
            req.add_header("Authorization", "Bearer %s" % token)
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return resp.read().decode("utf-8").strip()
    except Exception:
        return None


def extract_readme_intro(text):
    """First section of a README: skip leading H1 lines, stop at the first
    '## ' heading after body content starts. Returns "" when there is no body."""
    lines = (text or "").splitlines()
    out, body_started = [], False
    for ln in lines:
        if ln.startswith("## ") or ln.startswith("##\t"):
            if body_started:
                break
            continue
        if ln.startswith("# "):
            continue  # skip title lines
        out.append(ln)
        if ln.strip():
            body_started = True
    # trim trailing blank lines
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out).strip()


README_MAX_CHARS = 2200


def readme_intro_html(text):
    """Minimal, escaped markdown rendering of a README intro:
    fenced code blocks -> pre.cmd, blank-line separated chunks -> <p>,
    `inline code` -> <code>, **bold** -> <b>. Everything else stays literal."""
    parts = []
    chunks = (text or "").split("```")
    for i, chunk in enumerate(chunks):
        if i % 2 == 1:  # fenced block; first line may be a language tag
            first = chunk.split("\n", 1)
            body = first[1] if len(first) == 2 else chunk
            parts.append('<pre class="cmd"><code>%s</code></pre>' % esc(body.strip("\n")))
            continue
        for para in re.split(r"\n\s*\n", chunk):
            para = para.strip()
            if not para:
                continue
            para = esc(para)
            para = re.sub(r"`([^`]+)`", r"<code>\1</code>", para)
            para = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", para)
            parts.append("<p>%s</p>" % para)
    html_out = "\n".join(parts)
    if len(html_out) > README_MAX_CHARS:
        html_out = html_out[:README_MAX_CHARS].rsplit("<", 1)[0] + "<p>&hellip;</p>"
    return html_out


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------
def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def icon_svg(name):
    body = ICONS.get(name or "", ICONS["wrench"])
    return ('<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
            'aria-hidden="true">%s</svg>' % body)


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")


def load_template(name):
    return (TEMPLATES_DIR / name).read_text(encoding="utf-8")


def base_page(site, title, body, root="", active_nav=None, meta_description=None, canonical=None):
    nav = []
    for slug, label in NAV:
        href = root + ((slug + ".html") if slug else "index.html")
        cur = ' aria-current="page"' if slug == active_nav else ""
        nav.append('<a href="%s"%s>%s</a>' % (href, cur, esc(label)))
    site_url = (site.get("site") or {}).get("url", "").rstrip("/")
    if canonical is None:
        canonical = (root + (active_nav or "index") + ".html") if site_url else ""
    canonical = (site_url + "/" + canonical.lstrip("/")) if site_url else ""
    desc = meta_description or (site.get("site") or {}).get("description", "")
    colophon = "Generated by generate.py — the site is a view of the repositories, not a second copy of the truth."
    # progressive enhancement runs on every page (overlay nav needs it)
    body = body + '<script>%s</script>' % load_template("enhance.js")
    return load_template("base.html") % {
        "title": esc(title),
        "body": body,
        "nav": "\n      ".join(nav),
        "root": root,
        "year": date.today().year,
        "meta_description": esc(" ".join(desc.split())),
        "canonical": esc(canonical),
        "colophon": esc(colophon),
        "favicon": esc(FAVICON),
    }


def relative_date(iso):
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    days = (datetime.now(timezone.utc) - dt).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 30:
        return "%d days ago" % days
    months = days // 30
    if months < 12:
        return "%d month%s ago" % (months, "" if months == 1 else "s")
    return "%d year%s ago" % (days // 365, "" if days // 365 == 1 else "s")


STAMP_CLASSES = {
    "released": ("SHIPPED", "stamp-shipped"),
    "beta": ("WIP", "stamp-wip"),
    "draft": ("WIP", "stamp-wip"),
    "wip": ("WIP", "stamp-wip"),
    "planned": ("PLANNED", "stamp-planned"),
}


def card_html(p, snap, root="", row_no=None):
    """One numbered ledger row (the v3 signature): big entry number, mono
    slug line, description, and a rotated rubber-stamp status mark."""
    snap = snap or {}
    cat = p.get("category", "Utilities")
    desc = " ".join((snap.get("description") or p.get("description") or "").split())
    stars = int(snap.get("stars") or 0)
    status = (p.get("status") or "draft").lower()
    stamp_text, stamp_cls = STAMP_CLASSES.get(status, ("WIP", "stamp-wip"))
    pushed = relative_date(snap.get("pushed_at", ""))
    href = root + "projects/%s.html" % esc(p["slug"])
    meta_bits = []
    if pushed:
        meta_bits.append('<span class="caption">UPDATED %s</span>' % esc(pushed).upper())
    if stars:
        meta_bits.append('<span class="caption">%d STAR%s</span>' % (stars, "" if stars == 1 else "S"))
    meta_bits.append('<span class="caption">%s</span>' % esc(cat).upper())
    no = ("%02d" % row_no) if row_no else "&mdash;"
    return (
        '<article class="card reveal ledger-row" data-category="%s">'
        '<a class="card-link" href="%s">'
        '<span class="row-no" aria-hidden="true">%s</span>'
        '<span class="row-body">'
        '<span class="row-name">%s</span>'
        '<span class="row-repo">%s</span>'
        '<span class="card-desc">%s</span>'
        '<span class="card-meta">%s</span>'
        "</span>"
        '<span class="stamp %s" aria-hidden="true">%s</span>'
        "</a></article>"
    ) % (
        esc(cat), href, no,
        esc(p.get("name") or p["slug"]), esc(p["repo"]),
        esc(desc), "".join(meta_bits),
        stamp_cls, stamp_text,
    )


def code_block(text, copyable=False):
    copy_attr = ' data-copy="%s"' % esc(text) if copyable else ""
    btn = '<button class="copy-btn" type="button" aria-label="Copy to clipboard">Copy</button>' if copyable else ""
    return '<pre class="cmd"%s><code>%s</code>%s</pre>' % (copy_attr, esc(text), btn)


def project_page(p, snap, site, readmes=None):
    slug = p["slug"]
    repo = p["repo"]
    snap = snap or {}
    cat = p.get("category", "Utilities")
    status = (p.get("status") or "draft").lower()
    status_cls = STATUS_CLASSES.get(status, "status-draft")
    rel = snap.get("latest_release") or {}
    topics = snap.get("topics") or []
    desc = " ".join((snap.get("description") or p.get("description") or "").split())

    chips = ""
    if topics:
        chips = '<div class="chips">%s</div>' % "".join(
            '<span class="chip">%s</span>' % esc(t) for t in topics)

    head = (
        '<div class="proj-head container">'
        '<p><a class="back-link" href="../index.html">&larr; All projects</a></p>'
        '<h1>%s</h1>'
        '<p class="proj-sub">'
        '<span class="badge %s">%s</span>'
        '<span class="chip">%s</span>'
        '<a href="https://github.com/%s"><code>%s</code></a>'
        "</p>"
        "%s"
        "</div>"
    ) % (esc(p.get("name") or slug), status_cls, esc(status), esc(cat),
         esc(repo), esc(repo), chips)

    sections = ['<div class="proj-body container prose">']
    if desc:
        sections.append('<p class="lead">%s</p>' % esc(desc))
    readme = extract_readme_intro((readmes or {}).get(repo, ""))
    if readme:
        sections.append(
            '<section class="proj-section"><h2>Quickstart</h2>'
            '<p class="caption">From the repository README, cached at build time.</p>'
            "%s</section>" % readme_intro_html(readme))
    if p.get("notes"):
        notes = p["notes"] if isinstance(p["notes"], list) else [p["notes"]]
        sections.append('<section class="proj-section"><h2>Notes</h2><ul>%s</ul></section>'
                        % "".join("<li>%s</li>" % esc(n) for n in notes))
    if p.get("install"):
        sections.append('<section class="proj-section"><h2>Install</h2>%s</section>'
                        % code_block(p["install"], copyable=True))
    if p.get("demo"):
        sections.append('<section class="proj-section"><h2>Example output</h2>%s</section>'
                        % code_block(p["demo"]))
    if rel.get("tag"):
        rel_url = rel.get("url") or ("https://github.com/%s/releases" % repo)
        sections.append(
            '<section class="proj-section"><h2>Changelog</h2>'
            '<div class="release-row"><span class="badge status-released">%s</span>'
            "<span>%s &middot; "
            '<a href="%s">release notes on GitHub</a></span></div>'
            "</section>"
            % (esc(rel["tag"]), esc(rel.get("date", "")), esc(rel_url)))
    sections.append(
        '<p><a class="btn" href="https://github.com/%s">View on GitHub</a>'
        ' <a class="btn-ghost" href="https://github.com/%s/issues">Issues</a></p>' % (esc(repo), esc(repo)))
    sections.append("</div>")

    meta = desc or ("Documentation for %s, part of DraftByte." % slug)
    return base_page(site, "%s" % (p.get("name") or slug), "\n".join(sections),
                     root="../", meta_description=meta, canonical="projects/%s.html" % slug)


def hero_widget_html(projects, snapshot):
    """Command-center hero panel. Renders static build-time values inline
    (the no-JS / fetch-failure state); enhance.js replaces them with live
    data from the command-center state.json when reachable."""
    snapshot = snapshot or {}
    repo_count = len(snapshot) or len(projects)
    latest_tag, latest_date = "", ""
    for data in snapshot.values():
        rel = (data or {}).get("latest_release") or {}
        if rel.get("tag") and rel.get("date", "") > latest_date:
            latest_tag, latest_date = rel["tag"], rel["date"]
    return (
        '<aside class="live-widget" data-src="https://draftbyte.github.io/command-center/data/state.json" '
        'aria-label="Live command center status">'
        '<div class="lw-head"><span class="lw-dot" aria-hidden="true"></span>'
        '<span class="lw-title">LEDGER://LIVE-FEED</span>'
        '<span class="lw-age" data-lw="age">BUILD-TIME</span></div>'
        '<dl class="lw-grid">'
        '<div class="lw-cell"><dt>$ repos --count</dt><dd data-lw="repos">%d</dd></div>'
        '<div class="lw-cell"><dt>$ latest --release</dt><dd data-lw="release">%s</dd></div>'
        '<div class="lw-cell"><dt>$ state --synced</dt><dd data-lw="sync">%s<span class="lw-cursor" aria-hidden="true">_</span></dd></div>'
        "</dl>"
        '<p class="lw-note" data-lw="note">Static snapshot from the build. '
        "JS upgrades this feed live; without network it stays honest.</p>"
        "</aside>"
    ) % (repo_count, esc(latest_tag) or "&mdash;", date.today().isoformat())


def lab_html(lab, section_no="02"):
    """The Lab: honest experiments / WIP, rendered as open ledger entries
    (dashed rules, no stamps of completion)."""
    if not lab:
        return ""
    cards = []
    for i, item in enumerate(lab, 1):
        status = (item.get("status") or "exploring").lower()
        card = (
            '<article class="lab-card reveal">'
            '<span class="row-no" aria-hidden="true">L%d</span>'
            '<div class="row-body">'
            '<div class="lab-head"><h3>%s</h3>'
            '<span class="badge %s">%s</span></div>'
            '<p class="lab-blurb">%s</p>'
            "</div>"
            "</article>"
        ) % (i, esc(item.get("name") or "unnamed experiment"),
             "status-beta" if status in ("exploring", "wip") else "status-planned",
             esc(status), esc(item.get("blurb") or ""))
        cards.append(card)
    return (
        '<section class="section" id="lab" data-num="02">'
        '<div class="section-head">'
        '<span class="no">%s</span>'
        "<h2>The Lab</h2>"
        '<p class="section-sub">Experiments and work-in-progress. Listed here on '
        "purpose: these are NOT shipped tools and are not presented as one.</p>"
        "</div>"
        '<div class="lab-list">%s</div>'
        "</section>"
    ) % (section_no, "".join(cards))


def section_index_html():
    """Sticky left section index (desktop only). Anchors for in-page sections;
    About leaves the page, so it renders as an exit entry."""
    return (
        '<nav class="section-index" aria-label="Page sections">'
        '<p class="si-head">SECTIONS</p>'
        '<a href="#toolbox" data-si="toolbox"><span>01</span>TOOLBOX</a>'
        '<a href="#lab" data-si="lab"><span>02</span>THE LAB</a>'
        '<a href="about.html"><span>03</span>ABOUT</a>'
        "</nav>"
    )


def ticker_html(projects, snapshot):
    """Ink ticker strip of real build-time stats (replaces the decorative
    v2 marquee). Data also appears in hero-stats for no-JS readers."""
    snapshot = snapshot or {}
    n = len(projects)
    releases = sum(1 for d in snapshot.values()
                   if (d or {}).get("latest_release", {}).get("tag"))
    stars = sum(int((d or {}).get("stars") or 0) for d in snapshot.values())
    items = [
        "%d ENTRIES SHIPPED" % n,
        "%d TAGGED RELEASES" % releases,
        "$0 BUILD COST",
        "0 TRACKERS",
        "%d STARS ON THE LEDGER" % stars,
        "OFFLINE-FIRST",
    ]
    seq = "".join("<span>%s</span><span class=\"g\">◆</span>" % esc(t) for t in items)
    return (
        '<div class="ticker-band" aria-hidden="true">'
        '<div class="ticker-track">%s%s</div>'
        "</div>"
    ) % (seq, seq)


def index_html(projects, snapshot, site, categories=CATEGORIES, readmes=None):
    """Home page: hero line + filter bar (all categories, incl. zero-count) + card grid."""
    snapshot = snapshot or {}
    counts = {c: sum(1 for p in projects if p.get("category", "Utilities") == c) for c in categories}

    btns = ['<button class="filter-btn" type="button" data-cat="all" aria-pressed="true">All'
            '<span class="filter-count">%d</span></button>' % len(projects)]
    for c in categories:
        btns.append('<button class="filter-btn" type="button" data-cat="%s" aria-pressed="false">%s'
                    '<span class="filter-count">%d</span></button>' % (esc(c), esc(c), counts[c]))

    cards = [card_html(p, snapshot.get(p["repo"], snapshot.get(p["slug"])), row_no=i)
             for i, p in enumerate(projects, 1)]
    if not cards:
        cards = ['<p class="muted">No entries yet — the first one is being inked in.</p>']

    tagline = (site.get("site") or {}).get("tagline", "")
    n = len(projects)
    stats = (
        '<div class="hero-stats">'
        '<div class="stat-chip"><b>%d</b><span>ENTRIES SHIPPED</span></div>'
        '<div class="stat-chip"><b>$0</b><span>BUILD COST</span></div>'
        '<div class="stat-chip"><b>0</b><span>TRACKERS · NO ANALYTICS</span></div>'
        '<div class="stat-chip"><b>100%%</b><span>OFFLINE-FIRST TOOLS</span></div>'
        "</div>"
    ) % n
    body = (
        '<section class="hero container">'
        '<div class="hero-grid">'
        '<div class="hero-copy">'
        '<p class="ledger-eyebrow">ENTRY Nº 001 &middot; EST. 2026 &middot; THE WORKSHOP LEDGER</p>'
        '<h1 class="display">Small tools,<br>'
        '<span class="hl">honestly</span> <span class="hl2">built.</span></h1>'
        '<p class="lead">%s Each project ships with a provenance record: what the AI '
        "drafted, what a human verified, and what remains unverified.</p>"
        "%s"
        "</div>"
        "%s"
        "</div>"
        "</section>"
        "%s"
        '<div class="container ledger-layout">'
        "%s"
        '<div class="ledger-content">'
        '<section class="section" id="toolbox" data-num="01">'
        '<div class="section-head">'
        '<span class="no">01</span>'
        "<h2>The Toolbox</h2>"
        '<p class="section-sub">Every entry is a view of its repository — filter by category, click a row for the full story.</p>'
        "</div>"
        '<div class="filter-bar" role="group" aria-label="Filter projects by category">%s</div>'
        '<div class="ledger-list">%s</div>'
        "</section>"
        "%s"
        "</div>"
        "</div>"
    ) % (esc(tagline) + " " if tagline else "", stats,
         hero_widget_html(projects, snapshot),
         ticker_html(projects, snapshot),
         section_index_html(),
         "".join(btns), "".join(cards),
         lab_html(site.get("lab") or []))
    return base_page(site, "Projects", body, active_nav="")


DEMO_VERDICT_CLASSES = {"cmd", "ok", "warn", "err", "muted"}


def demo_term_html(demo, date_str):
    """One recorded-session terminal block.

    The <pre> ships with the full static transcript (no-JS / reduced-motion
    state); enhance.js replaces it with the typed replay on scroll-into-view.
    Nothing here is live: the session really happened, and the page says so.
    """
    lines = []
    for step in demo["script"]:
        text = esc(step["text"])
        cls = step.get("cls")
        if cls:
            lines.append('<span class="t-%s">%s</span>' % (cls, text))
        else:
            lines.append(text)
    static = "\n".join(lines)
    return (
        '<div class="demo-block reveal" id="demo-%s">'
        '<div class="demo-badge mono">RECORDED SESSION &mdash; %s %s</div>'
        '<p class="caption">Recorded %s by actually running the command on a small '
        "sample (see scripts/build_demos.py). This is a typed replay of that session "
        "&mdash; nothing executes in your browser.</p>"
        '<div class="term" data-demo="%s" role="img" '
        'aria-label="Recorded terminal session: %s">'
        '<pre class="term-out"><code>%s</code></pre>'
        '<span class="term-cursor" aria-hidden="true"></span>'
        '<button class="term-replay" type="button" hidden>Replay</button>'
        "</div></div>"
    ) % (demo["tool"], esc(demo["tool"]), esc(demo["version"]), esc(date_str),
         esc(demo["tool"]), esc(demo["tool"]), static)


def projects_all_html(projects, snapshot, site, demos=None, categories=CATEGORIES):
    """All-projects index: compact table (one row per project) + terminal demos.

    Deliberately a different presentation from the home ledger: an index with
    category filters and one-line explanations, designed for lookup, not show.
    """
    demos = demos or {}
    sessions_map = demos.get("sessions") if isinstance(demos.get("sessions"), dict) else demos
    snapshot = snapshot or {}
    counts = {c: sum(1 for p in projects if p.get("category", "Utilities") == c) for c in categories}

    btns = ['<button class="filter-btn" type="button" data-cat="all" aria-pressed="true">All'
            '<span class="filter-count">%d</span></button>' % len(projects)]
    for c in categories:
        btns.append('<button class="filter-btn" type="button" data-cat="%s" aria-pressed="false">%s'
                    '<span class="filter-count">%d</span></button>' % (esc(c), esc(c), counts[c]))

    rows = []
    for i, p in enumerate(projects, 1):
        snap = snapshot.get(p["repo"]) or {}
        status = (p.get("status") or "draft").lower()
        stamp = "SHIPPED" if status == "released" else "WIP"
        desc = " ".join((p.get("description") or "").split())
        rel = snap.get("latest_release") or {}
        rel_note = (" &middot; %s" % esc(rel["tag"])) if rel.get("tag") else ""
        demo_link = ""
        if p.get("demo_key") and p["demo_key"] in sessions_map:
            demo_link = '<a href="#demo-%s" class="row-link">Run demo &darr;</a>' % esc(p["demo_key"])
        rows.append(
            '<div class="index-row" data-category="%s">'
            '<span class="row-no mono" aria-hidden="true">%02d</span>'
            '<span class="row-name"><a href="projects/%s.html">%s</a>'
            '<code class="row-repo">%s</code></span>'
            '<span class="row-desc">%s</span>'
            '<span class="row-cat mono">%s</span>'
            '<span class="row-stamp">%s</span>'
            '<span class="row-links">%s <a href="https://github.com/%s" class="row-link">GitHub &uarr;</a>%s</span>'
            "</div>"
        % (esc(p.get("category", "Utilities")), i, esc(p["slug"]),
             esc(p.get("name") or p["slug"]), esc(p["repo"]), esc(desc),
             esc(p.get("category", "Utilities")), esc(stamp), demo_link,
             esc(p["repo"]), rel_note))

    demos_body = ""
    if demos:
        blocks = []
        for p in projects:
            key = p.get("demo_key")
            if key and key in sessions_map:
                blocks.append(demo_term_html(sessions_map[key], demos.get("recorded_at", "")))
        demos_body = (
            '<section class="section container" id="demos">'
            '<div class="section-head">'
            '<span class="no">02</span>'
            "<h2>Terminal demos</h2>"
            '<p class="section-sub">Real sessions, recorded by running each tool locally. '
            "The page replays the transcript &mdash; the tools never run in your browser.</p>"
            "</div>"
            "%s"
            "</section>"
        ) % "".join(blocks)

    body = (
        '<div class="page-body container">'
        '<h1 class="page-title">All Projects</h1>'
        '<p class="lead">The complete index of the workshop: every tool and the '
        "command center, one line each. For the long story, open a project page.</p>"
        '<div class="filter-bar" role="group" aria-label="Filter projects by category">%s</div>'
        '<div class="index-table" role="list">%s</div>'
        "</div>"
        "%s"
        '<script type="application/json" id="demos-data">%s</script>'
    ) % ("".join(btns), "".join(rows), demos_body,
         json.dumps(demos, sort_keys=True).replace("<", "\\u003c"))
    return base_page(site, "All Projects", body, active_nav="projects",
                     meta_description="Every DraftByte project in one index: "
                     "one-line explanations, status, links and recorded terminal demos.")


def about_html(site):
    body = (
        '<div class="page-body container prose">'
        '<h1 class="page-title">About DraftByte</h1>'
        '<div class="hero-top">'
        '<span class="sticker sticker-lime tilt-l">OFFLINE-FIRST</span>'
        '<span class="sticker sticker-tangerine tilt-r">DEPENDENCY-LIGHT</span>'
        '<span class="sticker tilt-l">PROVENANCE ON EVERY TOOL</span>'
        "</div>"
        '<p class="lead">DraftByte is a small workshop for offline, dependency-light '
        "tools — built as AI-assisted drafts that a human reviews and verifies "
        "before release.</p>"
        "<p>It is for people running software on constrained machines — Termux "
        "sessions, minimal containers, CI jobs — who want small tools and an honest "
        "account of how those tools were made.</p>"
        "<h2>How the projects are made</h2>"
        "<ul>"
        "<li>Every tool ships with a provenance record: what the AI drafted, what "
        "a human checked, and what remains unverified.</li>"
        "<li><code>dbcheck</code> validates those records — structure, evidence "
        "hashes and commit binding. It is a checker, not a certification.</li>"
        "<li>Claims about what has been verified are self-reported and limited to "
        "what the files in a repository actually show.</li>"
        "</ul>"
        "<h2>Why the site is generated</h2>"
        "<p>This site is a view of the repositories, not a second copy of the truth. "
        "Project data comes from the GitHub API on a schedule, so new releases "
        "appear here without anyone editing HTML by hand. A stale website is worse "
        "than no website; a generated one cannot go stale.</p>"
        '<p>See <a href="https://github.com/draftbyte/draftbyte">the main repository</a> '
        "for the AI policy, contribution guidelines and the provenance schema.</p>"
        "</div>"
    )
    return base_page(site, "About", body, active_nav="about")


def contact_html(site):
    body = (
        '<div class="page-body container prose">'
        '<h1 class="page-title">Contact</h1>'
        '<div class="hero-top">'
        '<span class="sticker sticker-violet tilt-l">GITHUB FIRST</span>'
        '<span class="sticker sticker-pink tilt-r">NO TRACKING · NO FORMS</span>'
        "</div>"
        '<p class="lead">The fastest way to reach the project is through GitHub. '
        "There is no contact form, no email address, no analytics and no tracking "
        "on this site — it is plain static HTML.</p>"
        '<ul class="contact-list">'
        '<li><span class="contact-label">Bugs &amp; ideas</span><span>'
        '<a href="https://github.com/draftbyte/draftbyte/issues">Open an issue</a> '
        "on the main repository — a short reproduction is worth a thousand words."
        "</span></li>"
        '<li><span class="contact-label">Proposing a tool</span><span>Read '
        '<a href="https://github.com/draftbyte/draftbyte/blob/main/CONTRIBUTING.md">'
        "CONTRIBUTING.md</a> first, then open a discussion.</span></li>"
        '<li><span class="contact-label">Security</span><span>Follow '
        '<a href="https://github.com/draftbyte/draftbyte/blob/main/SECURITY.md">'
        "SECURITY.md</a> — please do not open public issues for vulnerabilities."
        "</span></li>"
        "</ul>"
        "</div>"
    )
    return base_page(site, "Contact", body, active_nav="contact")


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def build(site, snapshot, out_dir, readmes=None):
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    (out / "projects").mkdir(parents=True)

    categories = site.get("categories") or list(CATEGORIES)
    projects = []
    for p in site.get("projects", []):
        proj = dict(p)
        proj["slug"] = proj.get("slug") or slugify(proj.get("name") or proj["repo"].split("/")[-1])
        if proj["slug"] in {q["slug"] for q in projects}:
            raise SystemExit("error: duplicate project slug %r" % proj["slug"])
        if proj.get("category", "Utilities") not in categories:
            raise SystemExit("error: project %r has unknown category %r (not in site.yml categories)"
                             % (proj["slug"], proj.get("category")))
        projects.append(proj)

    snapshot = snapshot or {}
    for p in projects:
        data = snapshot.get(p["repo"]) or snapshot.get(p["slug"]) or {}
        (out / "projects" / ("%s.html" % p["slug"])).write_text(
            project_page(p, data, site, readmes), encoding="utf-8")

    (out / "index.html").write_text(index_html(projects, snapshot, site, categories, readmes), encoding="utf-8")
    (out / "projects.html").write_text(
        projects_all_html(projects, snapshot, site, load_demos(), categories),
        encoding="utf-8")
    (out / "about.html").write_text(about_html(site), encoding="utf-8")
    (out / "contact.html").write_text(contact_html(site), encoding="utf-8")
    (out / "tokens.css").write_text(load_template("tokens.css"), encoding="utf-8")
    (out / "style.css").write_text(load_template("style.css"), encoding="utf-8")
    demos_src = SITE_DIR / "data" / "demos.json"
    if demos_src.exists():
        (out / "data").mkdir(exist_ok=True)
        (out / "data" / "demos.json").write_text(
            demos_src.read_text(encoding="utf-8"), encoding="utf-8")
    if readmes is not None:
        cache_dir = out / "cache"
        cache_dir.mkdir(exist_ok=True)
        (cache_dir / "readmes.json").write_text(
            json.dumps(readmes, indent=2, sort_keys=True), encoding="utf-8")
    return sorted(str(f.relative_to(out)) for f in out.rglob("*") if f.is_file())


def load_demos():
    """Load the recorded-demo transcript file (data/demos.json, built by
    scripts/build_demos.py). Returns {} when it does not exist — the projects
    page then ships without demo blocks instead of inventing them."""
    path = SITE_DIR / "data" / "demos.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_snapshot(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description="DraftByte showcase site generator")
    ap.add_argument("--site", default=str(SITE_DIR / "site.yml"))
    ap.add_argument("--snapshot", help="path to a JSON snapshot (offline mode)")
    ap.add_argument("--fetch", action="store_true",
                    help="fetch fresh data from the GitHub API (GITHUB_TOKEN honored)")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args(argv)

    site = parse_site_yaml(Path(args.site).read_text(encoding="utf-8"))
    slugs = [p["repo"] for p in site.get("projects", []) if p.get("repo")]

    # README quickstart cache: lives in <out>/cache/readmes.json (committed with
    # docs/), so offline builds reuse the last fetched copy; --fetch refreshes it.
    # Any fetch failure keeps the old cache entry — the site never breaks.
    cache_path = Path(args.out) / "cache" / "readmes.json"
    readmes = {}
    if cache_path.exists():
        try:
            readmes = json.loads(cache_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            readmes = {}

    if args.fetch and args.snapshot:
        ap.error("--fetch and --snapshot are mutually exclusive")
    if args.fetch:
        snapshot = fetch_snapshot(slugs)
        for slug in slugs:
            text = fetch_readme(slug)
            if text:
                readmes[slug] = text
            else:
                readmes.pop(slug, None)
                print("warning: no README fetched for %s (cached copy cleared)" % slug)
    else:
        snapshot = load_snapshot(args.snapshot or str(SITE_DIR / "data" / "snapshot.json"))
        # offline hygiene: only keep slugs referenced by site.yml
        snapshot = {k: v for k, v in snapshot.items() if k in slugs or k in
                    {p.get("slug") for p in site.get("projects", [])}}

    files = build(site, snapshot, args.out, readmes)
    print("wrote %d files to %s" % (len(files), args.out))
    for f in files:
        print("  " + f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
